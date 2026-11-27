"""Background YOLO inference and lower-controller communication worker."""

import threading
import time
from typing import Optional

import cv2
from PyQt5 import QtCore, QtGui

from .controller import SortingController, SystemState
from .detectors import Detection, YoloDetector
from .frame_sources import BridgeConnectionError, FrameSource, create_frame_source
from .protocol import Command, WASTE_NAMES, WasteType
from .transport import SerialTransport, TcpTransport


BOX_COLORS = {
    WasteType.RECYCLABLE: (255, 150, 30),
    WasteType.KITCHEN: (60, 190, 70),
    WasteType.HAZARDOUS: (40, 40, 230),
    WasteType.OTHER: (160, 160, 160),
}
DRAW_WASTE_NAMES = {
    WasteType.RECYCLABLE: "recyclable",
    WasteType.KITCHEN: "kitchen",
    WasteType.HAZARDOUS: "hazardous",
    WasteType.OTHER: "other",
}


class SortingWorker(QtCore.QThread):
    frame_ready = QtCore.pyqtSignal(QtGui.QImage)
    state_changed = QtCore.pyqtSignal(str)
    counts_changed = QtCore.pyqtSignal(object)
    bins_changed = QtCore.pyqtSignal(object)
    detection_changed = QtCore.pyqtSignal(object)
    model_changed = QtCore.pyqtSignal(str)
    source_changed = QtCore.pyqtSignal(str)
    source_finished = QtCore.pyqtSignal()
    log_message = QtCore.pyqtSignal(str)
    connection_changed = QtCore.pyqtSignal(bool)
    fps_changed = QtCore.pyqtSignal(float)
    progress_changed = QtCore.pyqtSignal(int, int)
    source_details_changed = QtCore.pyqtSignal(str, str)
    camera_status_changed = QtCore.pyqtSignal(str)
    processing_changed = QtCore.pyqtSignal(bool)
    preview_error = QtCore.pyqtSignal(str)

    def __init__(
        self,
        sim_host: str,
        sim_port: int,
        source_kind: str = "video",
        source_value: str = "assets/assessment_demo.mp4",
        weights: str = "Predict/best.pt",
        confidence: float = 0.50,
        transport_kind: str = "tcp",
        serial_port: str = "/dev/ttyUSB0",
        baudrate: int = 9600,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.sim_host = sim_host
        self.sim_port = sim_port
        self.source_kind = source_kind
        self.source_value = source_value
        self.weights = weights
        self.confidence = confidence
        self.transport_kind = transport_kind
        self.serial_port = serial_port
        self.baudrate = baudrate
        self._stop_event = threading.Event()
        self._running_event = threading.Event()
        self._settings_lock = threading.Lock()
        self._reset_requested = False
        self._restart_requested = False
        self._source_change = None
        self._seek_requested = None
        self._controller = None  # type: Optional[SortingController]
        self._source = None  # type: Optional[FrameSource]
        self._detector = None  # type: Optional[YoloDetector]
        self._at_video_end = False
        self._camera_status = "摄像头关闭"
        self._camera_reconnecting = False

    def prepare_model(self) -> None:
        """在工作线程加载模型，避免阻塞界面。"""
        if self._detector is not None:
            return
        self.model_changed.emit("正在加载 {} …".format(self.weights))
        self._detector = YoloDetector(
            weights=self.weights,
            confidence=self.confidence,
        )
        self.model_changed.emit("已加载 · {}".format(self._detector.device))

    def start_processing(self) -> None:
        with self._settings_lock:
            if self._at_video_end:
                self._restart_requested = True
        self._running_event.set()
        self.processing_changed.emit(True)

    def pause_processing(self) -> None:
        self._running_event.clear()
        self.processing_changed.emit(False)
        self.detection_changed.emit(None)
        self.state_changed.emit("已暂停")

    def _set_camera_status(self, value: str) -> None:
        if value != self._camera_status:
            self._camera_status = value
            self.camera_status_changed.emit(value)

    def _publish_source(self) -> None:
        if self._source is None:
            return
        self.source_changed.emit(self._source.display_name)
        self.source_details_changed.emit(self._source.kind, self._source.display_name)
        if self._source.kind == "camera":
            self._set_camera_status("{}已打开".format(self._source.display_name))
        else:
            self._set_camera_status("摄像头关闭")

    def request_seek(self, frame_index: int) -> None:
        with self._settings_lock:
            self._seek_requested = frame_index

    def request_restart(self) -> None:
        with self._settings_lock:
            self._restart_requested = True

    def _emit_progress(self) -> None:
        source = self._source
        if source is not None and source.kind == "video":
            self.progress_changed.emit(source.current_frame, source.frame_count)
        else:
            self.progress_changed.emit(0, 0)

    def request_reset(self) -> None:
        with self._settings_lock:
            self._reset_requested = True

    def request_source(self, kind: str, value: str = "") -> None:
        with self._settings_lock:
            self._source_change = (kind, value)

    def stop(self) -> None:
        self._stop_event.set()

    def _event(self, name: str, data: dict) -> None:
        if name == "state":
            self.state_changed.emit(data["value"])
        elif name == "counts":
            self.counts_changed.emit(data["values"])
        elif name == "bins":
            self.bins_changed.emit(data["values"])
        elif name == "log":
            self.log_message.emit(data["message"])
        elif name in ("tx", "rx"):
            self.log_message.emit(self._format_packet_log(name, data))

    @staticmethod
    def _format_packet_log(direction: str, data: dict) -> str:
        """报文事件来自真实发送/接收；接收通知与计数确认分开显示。"""
        command = Command[data["command"]]
        payload = bytes.fromhex(data.get("payload", ""))
        parts = [direction.upper(), command.name]
        if data.get("retry"):
            parts.append("RETRY")
        if command == Command.WASTE_RESULT and len(payload) == 2:
            parts.append("SEQ=0x{:02X}".format(payload[0]))
            waste_name = WASTE_NAMES.get(payload[1], "未知类别")
            parts.extend((waste_name, "发送分类指令" if direction == "tx" else "收到分类指令"))
        elif command == Command.ACK and len(payload) == 2:
            try:
                original = Command(payload[0]).name
            except ValueError:
                original = "0x{:02X}".format(payload[0])
            parts.extend(("SEQ=0x{:02X}".format(payload[1]), "FOR=" + original, "下位机确认收到"))
        elif command == Command.ACTION_DONE and len(payload) == 1:
            parts.extend(("SEQ=0x{:02X}".format(payload[0]), "下位机动作完成通知"))
        elif command == Command.BIN_FULL and len(payload) == 1:
            parts.extend((WASTE_NAMES.get(payload[0], "未知类别"), "满载通知"))
        elif command == Command.START_COMPRESS and len(payload) == 1:
            parts.extend(("SEQ=0x{:02X}".format(payload[0]), "发送压缩指令"))
        elif command == Command.ERROR:
            parts.append(payload.decode("utf-8", errors="replace"))
        elif command != Command.HEARTBEAT:
            parts.append("INVALID_PAYLOAD")
        return " | ".join(parts) + "\n    RAW " + data["packet"]

    def _apply_requests(self) -> None:
        with self._settings_lock:
            reset_requested = self._reset_requested
            self._reset_requested = False
            restart_requested = self._restart_requested
            self._restart_requested = False
            source_change = self._source_change
            self._source_change = None
            seek_requested = self._seek_requested
            self._seek_requested = None

        if reset_requested and self._controller is not None:
            if self._controller.state in (SystemState.WAIT_ACK, SystemState.EXECUTING, SystemState.COMPRESSING):
                self.log_message.emit("动作进行中，暂不能重置统计")
            else:
                self._controller.reset()
        if source_change is not None:
            try:
                if (self._source is not None and self._source.kind == "camera"
                        and source_change == (self.source_kind, self.source_value)):
                    new_source = self._source
                else:
                    new_source = create_frame_source(*source_change)
            except Exception as exc:
                self.log_message.emit("切换图像源失败：{}".format(exc))
            else:
                old_source, self._source = self._source, new_source
                if old_source is not None and old_source is not new_source:
                    old_source.release()
                self._at_video_end = False
                self._camera_reconnecting = False
                self.source_kind, self.source_value = source_change
                if new_source.kind == "camera":
                    # 每次打开摄像头先进入纯预览，必须点击开始才能识别。
                    self.pause_processing()
                    self.state_changed.emit("摄像头预览中 · 未识别")
                self._controller.reset_detection()
                self._emit_progress()
                self._publish_source()
                self.detection_changed.emit(None)
                self.log_message.emit("图像源已切换：{}".format(new_source.display_name))
        if restart_requested and self._source is not None:
            if self._source.restart():
                self._at_video_end = False
                self._controller.reset_detection()
                self._emit_progress()
                self.log_message.emit("视频已从头开始")
            else:
                self.log_message.emit("当前输入无法重新播放")
        if seek_requested is not None and self._source is not None:
            if self._source.kind == "video" and self._source.seek_frame(seek_requested):
                self._at_video_end = False
                self._controller.reset_detection()
                self._emit_progress()
                self.log_message.emit("已跳转到第 {} 帧".format(seek_requested))
            else:
                self.log_message.emit("跳转失败：帧号超出范围或当前输入不是视频")

    @staticmethod
    def _to_qimage(frame) -> QtGui.QImage:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        height, width, channels = rgb.shape
        return QtGui.QImage(
            rgb.data, width, height, channels * width, QtGui.QImage.Format_RGB888
        ).copy()

    @staticmethod
    def _draw_detections(frame, detections) -> None:
        for detection in detections:
            x1, y1, x2, y2 = detection.box
            color = BOX_COLORS[detection.waste_type]
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 3)
            label = "{} / {} {:.0f}%".format(
                detection.class_name,
                DRAW_WASTE_NAMES[detection.waste_type],
                detection.confidence * 100,
            )
            cv2.putText(
                frame,
                label,
                (x1, max(26, y1 - 10)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.68,
                color,
                2,
                cv2.LINE_AA,
            )

    def run(self) -> None:
        if self.transport_kind == "serial":
            transport = SerialTransport(self.serial_port, self.baudrate)
            connection_name = "串口 {} @ {}".format(self.serial_port, self.baudrate)
        else:
            transport = TcpTransport(self.sim_host, self.sim_port)
            connection_name = "模拟下位机 {}:{}".format(self.sim_host, self.sim_port)

        self._controller = SortingController(transport, self._event)
        last_connect_attempt = 0.0
        frame_times = []
        previous_connection = False

        try:
            if self._detector is None:
                self.prepare_model()
            detector = self._detector
            self.model_changed.emit("已加载 · {}".format(detector.device))
            self.log_message.emit("YOLO 权重加载成功：{} ({})".format(self.weights, detector.device))

            self._source = create_frame_source(self.source_kind, self.source_value)
            self._publish_source()
            self._emit_progress()
            self.log_message.emit("图像源已打开：{}".format(self._source.display_name))

            while not self._stop_event.is_set():
                now = time.monotonic()
                if not transport.connected and now - last_connect_attempt >= 1.5:
                    last_connect_attempt = now
                    try:
                        transport.connect()
                        self.log_message.emit("{}连接成功".format(connection_name))
                    except Exception as exc:
                        self.log_message.emit("等待{}：{}".format(connection_name, exc))

                if transport.connected != previous_connection:
                    previous_connection = transport.connected
                    self.connection_changed.emit(previous_connection)

                self._apply_requests()
                self._controller.poll()

                if not self._running_event.is_set() and (self._source is None or self._source.kind != "camera"):
                    self.msleep(40)
                    continue

                try:
                    ok, frame = self._source.read() if self._source is not None else (False, None)
                except BridgeConnectionError as exc:
                    if not self._camera_reconnecting:
                        self._camera_reconnecting = True
                        self._controller.reset_detection()
                        self.detection_changed.emit(None)
                        self.log_message.emit("摄像头网络连接中断，正在自动重连：{}".format(exc))
                        self.preview_error.emit("摄像头连接中断，正在自动重连…")
                        self.state_changed.emit("摄像头自动重连中")
                        self._set_camera_status("摄像头重连中")
                    self._stop_event.wait(0.4)
                    continue
                except RuntimeError as exc:
                    self._running_event.clear()
                    self.source_finished.emit()
                    self.log_message.emit(str(exc))
                    if self._source is not None and self._source.kind == "camera":
                        self._source.release()
                        self._source = None
                        self._set_camera_status("摄像头关闭")
                        self.preview_error.emit("摄像头连接中断，请重新打开摄像头")
                        self.state_changed.emit("摄像头连接中断")
                    else:
                        self.state_changed.emit("视频解码失败，请重新导入")
                    continue
                self._emit_progress()
                if not ok or frame is None:
                    if self._source is not None and self._source.kind == "video":
                        self._at_video_end = True
                        self._running_event.clear()
                        self.detection_changed.emit(None)
                        self.source_finished.emit()
                        self.state_changed.emit("视频播放完成")
                        self.log_message.emit("视频播放完成，点击“开始”可从头播放")
                    else:
                        self._set_camera_status("{}读取失败".format(self._source.display_name))
                        self.log_message.emit("摄像头读取失败")
                        self.msleep(200)
                    continue

                started = time.monotonic()
                if self._source.kind == "camera":
                    if self._camera_reconnecting:
                        self._camera_reconnecting = False
                        self.log_message.emit("摄像头网络连接已恢复")
                        self.state_changed.emit(self._controller.state.value if self._running_event.is_set()
                                                else "摄像头预览中 · 未识别")
                    self._set_camera_status("{}已打开".format(self._source.display_name))
                self._process_frame(frame, detector, transport)

                completed = time.monotonic()
                frame_times.append(completed)
                frame_times = [stamp for stamp in frame_times if completed - stamp <= 1.0]
                self.fps_changed.emit(float(len(frame_times)))

                source_fps = self._source.source_fps if self._source is not None else 0.0
                target_delay = 1.0 / source_fps if source_fps > 1.0 else 0.03
                remaining = target_delay - (completed - started)
                if remaining > 0:
                    self.msleep(int(remaining * 1000))
        except Exception as exc:
            self.model_changed.emit("加载或运行失败")
            self.log_message.emit("工作线程异常：{}".format(exc))
            self.state_changed.emit("运行异常")
        finally:
            if self._source is not None:
                self._source.release()
            self._set_camera_status("摄像头关闭")
            transport.close()
            self.connection_changed.emit(False)

    def _process_frame(self, frame, detector, transport) -> None:
        """预览始终显示原始帧；只有显式启动识别后才推理和投放。"""
        if self._running_event.is_set() and not self._stop_event.is_set():
            detections = detector.detect(frame)
            best = detections[0] if detections else None
            self.detection_changed.emit(best)
            if transport.connected:
                self._controller.process_detection(best)
            self._draw_detections(frame, detections)
        self.frame_ready.emit(self._to_qimage(frame))
