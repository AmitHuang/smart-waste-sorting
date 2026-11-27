"""与 UI 无关的分拣状态机。"""

import time
from enum import Enum
from typing import Callable, Dict, Optional

from .detectors import Detection
from .protocol import Command, Packet, WasteType, WASTE_NAMES
from .transport import Transport, TransportError


class SystemState(Enum):
    IDLE = "等待识别"
    WAIT_ACK = "等待下位机确认"
    EXECUTING = "下位机执行中"
    COOLDOWN = "等待物体离开"
    COMPRESSING = "压缩中"
    PAUSED = "已暂停"
    ERROR = "通信异常"


EventCallback = Callable[[str, dict], None]


class SortingController:
    def __init__(
        self,
        transport: Transport,
        event_callback: Optional[EventCallback] = None,
        stable_frames: int = 3,
        ack_timeout: float = 2.0,
        max_retries: int = 2,
        compress_after: int = 20,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.transport = transport
        self.event_callback = event_callback or (lambda _name, _data: None)
        self.stable_frames = stable_frames
        self.ack_timeout = ack_timeout
        self.max_retries = max_retries
        self.compress_after = compress_after
        self.clock = clock
        self.counts = {item: 0 for item in WasteType}
        self.bin_full = {item: False for item in WasteType}
        self.state = SystemState.IDLE
        self.pending = None  # type: Optional[WasteType]
        self._candidate = None  # type: Optional[WasteType]
        self._stable_count = 0
        self._missing_frames = 0
        self._last_packet = None  # type: Optional[Packet]
        self._deadline = 0.0
        self._retry_count = 0
        self._compress_sent = False
        self._sequence = 0
        self._active_sequence = None  # type: Optional[int]

    def _emit(self, name: str, **data) -> None:
        self.event_callback(name, data)

    def _set_state(self, state: SystemState) -> None:
        if state != self.state:
            self.state = state
            self._emit("state", value=state.value)

    def reset(self) -> None:
        self.counts = {item: 0 for item in WasteType}
        self.bin_full = {item: False for item in WasteType}
        self.pending = None
        self._candidate = None
        self._stable_count = 0
        self._missing_frames = 0
        self._last_packet = None
        self._retry_count = 0
        self._compress_sent = False
        self._active_sequence = None
        self._set_state(SystemState.IDLE)
        self._emit("counts", values=self.named_counts())
        self._emit("bins", values=self.named_bins())

    def named_counts(self) -> Dict[str, int]:
        return {WASTE_NAMES[key]: value for key, value in self.counts.items()}

    def named_bins(self) -> Dict[str, bool]:
        return {WASTE_NAMES[key]: value for key, value in self.bin_full.items()}

    def process_detection(self, detection: Optional[Detection]) -> None:
        """同一类别连续稳定；完成后必须连续空帧才能再次触发。"""
        if self.state == SystemState.COOLDOWN:
            self._missing_frames = self._missing_frames + 1 if detection is None else 0
            if self._missing_frames >= self.stable_frames:
                self.reset_detection()
                self._set_state(SystemState.IDLE)
            return
        if self.state != SystemState.IDLE:
            return
        if detection is None:
            self.reset_detection()
            return
        if detection.waste_type != self._candidate:
            self._candidate = detection.waste_type
            self._stable_count = 0
        self._stable_count += 1
        if self._stable_count >= self.stable_frames:
            self._send_classification(detection.waste_type)

    def reset_detection(self) -> None:
        """输入切换或跳转时清除视觉历史，保留未完成的机械动作。"""
        self._candidate = None
        self._stable_count = 0
        self._missing_frames = 0

    def _send_packet(self, packet: Packet, wait_for_reply: bool = True) -> None:
        try:
            self.transport.send(packet)
        except TransportError as exc:
            self._set_state(SystemState.ERROR)
            self._emit("log", message="发送失败：{}".format(exc))
            return
        self._emit("tx", packet=packet.encode().hex(" ").upper(),
                   command=packet.command.name, payload=packet.payload.hex(" "),
                   retry=not wait_for_reply)
        if wait_for_reply:
            self._last_packet = packet
            self._deadline = self.clock() + self.ack_timeout
            self._retry_count = 0

    def _send_classification(self, waste_type: WasteType) -> None:
        """满载时阻止投放；新动作递增序号。"""
        if self.bin_full[waste_type]:
            self._emit("log", message="{}已满载，禁止投放".format(WASTE_NAMES[waste_type]))
            self._set_state(SystemState.COOLDOWN)
            return
        self._sequence = (self._sequence + 1) & 0xFF
        self._active_sequence = self._sequence
        self.pending = waste_type
        self._set_state(SystemState.WAIT_ACK)
        self._send_packet(Packet(Command.WASTE_RESULT, bytes((self._sequence, waste_type))))

    def poll(self) -> None:
        """处理接收，并对确认和执行完成使用有界超时重试。"""
        try:
            packets = self.transport.poll()
        except TransportError as exc:
            self._set_state(SystemState.ERROR)
            self._emit("log", message="接收失败：{}".format(exc))
            return
        for packet in packets:
            self._emit("rx", packet=packet.encode().hex(" ").upper(),
                       command=packet.command.name, payload=packet.payload.hex(" "))
            self.handle_packet(packet)
        if self.state not in (SystemState.WAIT_ACK, SystemState.EXECUTING, SystemState.COMPRESSING):
            return
        if self._last_packet is not None and self.clock() >= self._deadline:
            if self._retry_count >= self.max_retries:
                self._set_state(SystemState.ERROR)
                self._emit("log", message="下位机响应超时，重试次数已用尽，请检查连接后重置")
                return
            self._retry_count += 1
            self._deadline = self.clock() + self.ack_timeout
            self._emit("log", message="超时重发，序号 {}，第 {} 次".format(
                self._active_sequence, self._retry_count))
            self._send_packet(self._last_packet, wait_for_reply=False)

    def handle_packet(self, packet: Packet) -> None:
        """只有当前动作的完成消息能计数；重复和过期消息不生效。"""
        if packet.command == Command.BIN_FULL:
            if len(packet.payload) == 1:
                try:
                    waste_type = WasteType(packet.payload[0])
                except ValueError:
                    return
                self.bin_full[waste_type] = True
                self._emit("bins", values=self.named_bins())
            return
        if packet.command == Command.ERROR:
            self._set_state(SystemState.ERROR)
            self._emit("log", message="下位机错误：" + packet.payload.decode("utf-8", errors="replace"))
            return
        if (self._last_packet is None or self._active_sequence is None
                or self.state not in (SystemState.WAIT_ACK, SystemState.EXECUTING, SystemState.COMPRESSING)):
            if packet.command in (Command.ACK, Command.ACTION_DONE):
                self._emit("log", message="IGNORED {} | 当前没有匹配的待处理动作，计数不变".format(packet.command.name))
            return
        if packet.command == Command.ACK:
            if packet.payload != bytes((self._last_packet.command, self._active_sequence)):
                self._emit("log", message="IGNORED ACK | 命令或序号不匹配，计数不变")
                return
            if self.state == SystemState.WAIT_ACK:
                self._deadline = self.clock() + self.ack_timeout
                self._set_state(SystemState.EXECUTING)
                self._emit("log", message="ACK accepted | SEQ=0x{:02X} | 等待动作完成，计数不变".format(self._active_sequence))
        elif packet.command == Command.ACTION_DONE:
            if packet.payload != bytes((self._active_sequence,)):
                self._emit("log", message="IGNORED ACTION_DONE | 序号或载荷不匹配，计数不变")
                return
            if self._last_packet.command == Command.WASTE_RESULT and self.pending is not None:
                self.counts[self.pending] += 1
                self._emit("log", message="ACTION_DONE accepted | SEQ=0x{:02X} | {} COUNT={} (+1)".format(
                    self._active_sequence, WASTE_NAMES[self.pending], self.counts[self.pending]))
                self._emit("counts", values=self.named_counts())
            elif self._last_packet.command == Command.START_COMPRESS:
                self._emit("log", message="ACTION_DONE accepted | SEQ=0x{:02X} | 压缩完成，不增加分类计数".format(self._active_sequence))
            self.pending = None
            self._last_packet = None
            self._active_sequence = None
            self.reset_detection()
            self._set_state(SystemState.COOLDOWN)
            self._maybe_compress()

    def _maybe_compress(self) -> None:
        """加分项：达到阈值后发送一次 START_COMPRESS。"""
        if (self.compress_after > 0 and not self._compress_sent
                and sum(self.counts.values()) >= self.compress_after):
            self._compress_sent = True
            self._sequence = (self._sequence + 1) & 0xFF
            self._active_sequence = self._sequence
            self._set_state(SystemState.COMPRESSING)
            self._send_packet(Packet(Command.START_COMPRESS, bytes((self._sequence,))))
