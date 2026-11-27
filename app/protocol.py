"""二进制封包与增量流式拆包，帧格式见 PROTOCOL.md。"""

from dataclasses import dataclass
from enum import IntEnum
from typing import List


HEADER = b"\xAA\x55"
MAX_BODY_LENGTH = 64


class Command(IntEnum):
    WASTE_RESULT = 0x01
    ACK = 0x02
    ACTION_DONE = 0x03
    BIN_FULL = 0x04
    START_COMPRESS = 0x05
    HEARTBEAT = 0x06
    ERROR = 0x7F


class WasteType(IntEnum):
    HAZARDOUS = 0x01
    OTHER = 0x02
    RECYCLABLE = 0x03
    KITCHEN = 0x04


WASTE_NAMES = {
    WasteType.RECYCLABLE: "可回收垃圾",
    WasteType.KITCHEN: "厨余垃圾",
    WasteType.HAZARDOUS: "有害垃圾",
    WasteType.OTHER: "其他垃圾",
}


@dataclass(frozen=True)
class Packet:
    command: Command
    payload: bytes = b""

    def encode(self) -> bytes:
        """按协议编码，长度包括命令但不包括帧头和校验和。"""
        payload = bytes(self.payload)
        length = len(payload) + 1
        if not 1 <= length <= MAX_BODY_LENGTH:
            raise ValueError("命令与载荷长度必须在 1～64 字节之间")
        body = bytes((length, int(self.command))) + payload
        return HEADER + body + bytes((sum(body) & 0xFF,))


class StreamParser:
    """把任意分片的 TCP/串口字节流增量解析为 Packet。"""

    def __init__(self) -> None:
        self._buffer = bytearray()
        self.error_count = 0

    def reset(self) -> None:
        self._buffer.clear()
        self.error_count = 0

    def feed(self, data: bytes) -> List[Packet]:
        """增量拆包；坏帧逐字节重新同步，保留未完成的帧。"""
        self._buffer.extend(data)
        packets = []
        while self._buffer:
            start = self._buffer.find(HEADER)
            if start < 0:
                self._buffer[:] = b"\xAA" if self._buffer[-1] == 0xAA else b""
                break
            del self._buffer[:start]
            if len(self._buffer) < 3:
                break
            length = self._buffer[2]
            if not 1 <= length <= MAX_BODY_LENGTH:
                self.error_count += 1
                del self._buffer[0]
                continue
            size = length + 4
            if len(self._buffer) < size:
                break
            if sum(self._buffer[2:size - 1]) & 0xFF != self._buffer[size - 1]:
                self.error_count += 1
                del self._buffer[0]
                continue
            try:
                command = Command(self._buffer[3])
            except ValueError:
                self.error_count += 1
            else:
                packets.append(Packet(command, bytes(self._buffer[4:size - 1])))
            del self._buffer[:size]
        return packets
