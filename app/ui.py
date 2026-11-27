"""PyQt 视频控制、识别展示与下位机状态面板。"""

import datetime
from pathlib import Path
from typing import Dict

from PyQt5 import QtCore, QtGui, QtWidgets

from .detectors import Detection
from .protocol import WASTE_NAMES, WasteType
from .worker import SortingWorker


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, worker: SortingWorker, auto_start: bool = False) -> None:
        super().__init__()
        self.worker = worker
        self._processing = False
        self._last_image = None
        self.count_labels = {}  # type: Dict[str, QtWidgets.QLabel]
        self.bin_labels = {}  # type: Dict[str, QtWidgets.QLabel]
        self._build_ui()
        self.setWindowState(self.windowState() | QtCore.Qt.WindowMaximized)
        self._connect_signals()
        self._auto_start = auto_start
        QtCore.QTimer.singleShot(50, self._initialize_worker)

    @QtCore.pyqtSlot()
    def _initialize_worker(self) -> None:
        self.worker.start()
        if self._auto_start:
            QtCore.QTimer.singleShot(500, self.toggle_processing)

    @staticmethod
    def _label(text: str, role: str = "") -> QtWidgets.QLabel:
        label = QtWidgets.QLabel(text)
        if role:
            label.setProperty("role", role)
        return label

    @staticmethod
    def _tone(label, tone: str) -> None:
        label.setProperty("tone", tone)
        label.style().unpolish(label)
        label.style().polish(label)

    def _build_ui(self) -> None:
        from .theme import stylesheet

        self.setWindowTitle("智能垃圾分拣系统")
        self.resize(1360, 900)
        self.setMinimumSize(1000, 700)
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        root = QtWidgets.QVBoxLayout(central)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(10)

        header = QtWidgets.QHBoxLayout()
        header.setSpacing(14)
        mark = self._label("S")
        mark.setObjectName("brandMark")
        mark.setAlignment(QtCore.Qt.AlignCenter)
        mark.setFixedSize(48, 48)
        header.addWidget(mark)
        brand = QtWidgets.QVBoxLayout()
        brand.setSpacing(1)
        title = self._label("智能垃圾分拣工作台")
        title.setObjectName("titleLabel")
        brand.addWidget(title)
        brand.addWidget(self._label("SMART SORTING  /  视觉识别与分拣控制", "muted"))
        header.addLayout(brand)
        header.addStretch(1)
        header.addWidget(self._label("四类分类 · 实时监控", "badge"))
        root.addLayout(header)

        metrics = QtWidgets.QHBoxLayout()
        metrics.setSpacing(12)
        self.camera_status_label = self._label("摄像头关闭", "metric")
        self.state_label = self._label("等待启动", "metric")
        self.connection_label = self._label("未连接", "metric")
        self.fps_label = self._label("0", "metric")
        for heading, value in (("摄像头状态", self.camera_status_label),
                               ("系统状态", self.state_label),
                               ("下位机连接", self.connection_label),
                               ("画面帧率 / FPS", self.fps_label)):
            card = QtWidgets.QFrame()
            card.setProperty("role", "card")
            layout = QtWidgets.QVBoxLayout(card)
            layout.setContentsMargins(16, 10, 16, 11)
            layout.setSpacing(4)
            layout.addWidget(self._label(heading, "muted"))
            layout.addWidget(value)
            metrics.addWidget(card, 1)
        root.addLayout(metrics)

        source_strip = QtWidgets.QHBoxLayout()
        source_strip.setSpacing(10)
        source_strip.addWidget(self._label("当前输入", "eyebrow"))
        self.source_label = self._label("正在打开默认考核视频…", "muted")
        self.source_label.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self.source_label.setWordWrap(True)
        source_strip.addWidget(self.source_label, 1)
        source_strip.addWidget(self._label("YOLO 模型", "eyebrow"))
        self.model_label = self._label("等待加载…", "muted")
        source_strip.addWidget(self.model_label)
        root.addLayout(source_strip)

        splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        splitter.setChildrenCollapsible(False)
        self.vision_group = QtWidgets.QGroupBox("视频画面")
        self.vision_group.setObjectName("visionPanel")
        vision_layout = QtWidgets.QVBoxLayout(self.vision_group)
        vision_layout.setSpacing(10)
        self.camera_label = self._label("导入视频或打开摄像头，开始你的第一次分拣")
        self.camera_label.setObjectName("cameraViewport")
        self.camera_label.setAlignment(QtCore.Qt.AlignCenter)
        self.camera_label.setMinimumSize(320, 180)
        self.camera_label.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Ignored)
        vision_layout.addWidget(self.camera_label, 1)
        hint = self._label("摄像头打开即预览  ·  点击开始后进行检测与分拣")
        hint.setObjectName("viewportHint")
        vision_layout.addWidget(hint)
        splitter.addWidget(self.vision_group)

        information = QtWidgets.QWidget()
        information.setMinimumWidth(230)
        info_layout = QtWidgets.QVBoxLayout(information)
        info_layout.setContentsMargins(0, 0, 0, 0)
        info_layout.setSpacing(12)
        result_group = QtWidgets.QGroupBox("识别结果")
        result_group.setMinimumHeight(155)
        result_layout = QtWidgets.QGridLayout(result_group)
        result_layout.setVerticalSpacing(5)
        self.waste_label = self._label("等待识别")
        self.waste_label.setObjectName("detectedWaste")
        self.class_label = self._label("—", "muted")
        self.confidence_label = self._label("—")
        self.confidence_label.setObjectName("confidenceValue")
        self.confidence_label.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        result_layout.addWidget(self.waste_label, 0, 0, 1, 2)
        result_layout.addWidget(self.class_label, 1, 0, 1, 2)
        result_layout.addWidget(self.confidence_label, 2, 1)
        confidence_caption = self._label("置信度", "muted")
        result_layout.addWidget(confidence_caption, 2, 0)
        info_layout.addWidget(result_group)

        stats_group = QtWidgets.QGroupBox("分类统计")
        stats_group.setMinimumHeight(236)
        stats_layout = QtWidgets.QGridLayout(stats_group)
        stats_layout.setSpacing(8)
        for index, (waste_type, category) in enumerate((
            (WasteType.RECYCLABLE, "recyclable"), (WasteType.KITCHEN, "kitchen"),
            (WasteType.HAZARDOUS, "hazardous"), (WasteType.OTHER, "other"),
        )):
            name = WASTE_NAMES[waste_type]
            card = QtWidgets.QFrame()
            card.setObjectName("wasteCard")
            card.setProperty("category", category)
            layout = QtWidgets.QGridLayout(card)
            layout.setContentsMargins(12, 8, 12, 8)
            layout.setVerticalSpacing(2)
            layout.addWidget(self._label(name), 0, 0, 1, 2)
            count = self._label("0", "count")
            status = self._label("正常", "muted")
            status.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignBottom)
            layout.addWidget(count, 1, 0)
            layout.addWidget(status, 1, 1)
            self.count_labels[name] = count
            self.bin_labels[name] = status
            stats_layout.addWidget(card, index // 2, index % 2)
        stats_layout.addWidget(self._label("收到下位机动作完成确认后计数", "muted"), 2, 0, 1, 2)
        info_layout.addWidget(stats_group)

        communication_group = QtWidgets.QGroupBox("通信记录  /  TX · RX")
        communication_group.setMinimumHeight(190)
        communication_layout = QtWidgets.QVBoxLayout(communication_group)
        log_actions = QtWidgets.QHBoxLayout()
        log_actions.addStretch(1)
        self.clear_log_button = QtWidgets.QPushButton("清空日志")
        self.clear_log_button.setObjectName("clearLogButton")
        self.clear_log_button.setToolTip("清空当前界面中的日志记录")
        log_actions.addWidget(self.clear_log_button)
        communication_layout.addLayout(log_actions)
        self.log_browser = QtWidgets.QPlainTextEdit()
        self.log_browser.setReadOnly(True)
        self.log_browser.setMaximumBlockCount(1000)
        self.log_browser.setLineWrapMode(QtWidgets.QPlainTextEdit.WidgetWidth)
        self.log_browser.setMinimumHeight(125)
        communication_layout.addWidget(self.log_browser)
        details_scroll = QtWidgets.QScrollArea()
        details_scroll.setObjectName("detailScroll")
        details_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        details_scroll.setWidgetResizable(True)
        details_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        details_scroll.setMinimumWidth(245)
        details_scroll.setWidget(information)
        communication_group.setMinimumWidth(300)
        right_columns = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        right_columns.setChildrenCollapsible(False)
        right_columns.addWidget(details_scroll)
        right_columns.addWidget(communication_group)
        right_columns.setSizes([245, 325])
        right_columns.setStretchFactor(0, 0)
        right_columns.setStretchFactor(1, 1)
        splitter.addWidget(right_columns)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([800, 570])
        root.addWidget(splitter, 1)

        progress_layout = QtWidgets.QHBoxLayout()
        progress_layout.setSpacing(14)
        progress_layout.addWidget(self._label("播放进度", "muted"))
        self.progress_slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.progress_slider.setEnabled(False)
        self.progress_slider.setToolTip("拖动后松开可跳转到指定视频帧")
        self.progress_label = self._label("0 / 0 帧", "muted")
        self.progress_label.setMinimumWidth(105)
        self.restart_button = QtWidgets.QPushButton("从头播放")
        progress_layout.addWidget(self.progress_slider, 1)
        progress_layout.addWidget(self.progress_label)
        progress_layout.addWidget(self.restart_button)
        root.addLayout(progress_layout)

        controls = QtWidgets.QFrame()
        controls.setObjectName("controlBar")
        controls_layout = QtWidgets.QHBoxLayout(controls)
        controls_layout.setContentsMargins(14, 12, 14, 12)
        controls_layout.setSpacing(10)
        self.video_button = QtWidgets.QPushButton("导入视频")
        self.camera_button = QtWidgets.QPushButton("打开摄像头")
        self.start_button = QtWidgets.QPushButton("开始")
        self.start_button.setObjectName("primaryButton")
        self.start_button.setToolTip("开始播放视频或开始摄像头识别；摄像头预览不受暂停影响")
        self.reset_button = QtWidgets.QPushButton("重置统计")
        self.quit_button = QtWidgets.QPushButton("退出")
        self.quit_button.setObjectName("quietButton")
        controls_layout.addWidget(self.video_button)
        controls_layout.addWidget(self.camera_button)
        controls_layout.addStretch(1)
        controls_layout.addWidget(self.reset_button)
        controls_layout.addWidget(self.start_button)
        controls_layout.addWidget(self.quit_button)
        root.addWidget(controls)
        self.setStyleSheet(stylesheet())
        self._tone(self.connection_label, "muted")

    def _connect_signals(self) -> None:
        self.clear_log_button.clicked.connect(self.log_browser.clear)
        self.progress_slider.sliderReleased.connect(
            lambda: self.worker.request_seek(self.progress_slider.value()))
        self.restart_button.clicked.connect(self.restart_video)
        self.worker.progress_changed.connect(self.update_progress)
        self.worker.finished.connect(self.on_worker_finished)
        self.video_button.clicked.connect(self.import_video)
        self.camera_button.clicked.connect(self.open_camera)
        self.start_button.clicked.connect(self.toggle_processing)
        self.reset_button.clicked.connect(self.worker.request_reset)
        self.quit_button.clicked.connect(self.close)
        self.worker.frame_ready.connect(self.update_frame)
        self.worker.preview_error.connect(self.show_preview_error)
        self.worker.state_changed.connect(self.state_label.setText)
        self.worker.counts_changed.connect(self.update_counts)
        self.worker.bins_changed.connect(self.update_bins)
        self.worker.detection_changed.connect(self.update_detection)
        self.worker.model_changed.connect(self.model_label.setText)
        self.worker.source_changed.connect(self.source_label.setText)
        self.worker.source_details_changed.connect(self.update_source_details)
        self.worker.camera_status_changed.connect(self.camera_status_label.setText)
        self.worker.processing_changed.connect(self.update_processing_status)
        self.worker.source_finished.connect(self.on_source_finished)
        self.worker.log_message.connect(self.append_log)
        self.worker.connection_changed.connect(self.update_connection)
        self.worker.fps_changed.connect(lambda value: self.fps_label.setText("{:.0f}".format(value)))

    @QtCore.pyqtSlot()
    def import_video(self) -> None:
        """选择文件，后台线程负责打开与释放输入源。"""
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "导入视频", str(Path.cwd()),
            "视频文件 (*.mp4 *.avi *.mkv *.mov *.wmv);;所有文件 (*)")
        if path:
            self.worker.request_source("video", path)
            self.append_log("正在打开视频：{}".format(path))

    @QtCore.pyqtSlot()
    def open_camera(self) -> None:
        """允许选择摄像头编号，取消对话框不修改输入。"""
        index, accepted = QtWidgets.QInputDialog.getInt(
            self, "打开摄像头", "摄像头编号：", 0, 0, 99)
        if accepted:
            self.worker.request_source("camera", str(index))
            self.append_log("正在打开摄像头 {}".format(index))

    def update_source_details(self, kind: str, name: str) -> None:
        title = "{}的画面".format(name) if kind == "camera" else "视频画面 · {}".format(Path(name).name)
        self.vision_group.setTitle(title)
        self._last_image = None
        self.camera_label.clear()
        self.camera_label.setText("正在读取摄像头画面…" if kind == "camera" else "点击“开始”播放视频")

    def update_processing_status(self, enabled: bool) -> None:
        self._processing = enabled
        self.start_button.setText("暂停" if enabled else "开始")
        self.start_button.setToolTip("暂停视频/识别；摄像头保持预览" if enabled else "开始播放视频或开始摄像头识别")

    def restart_video(self) -> None:
        self.worker.request_restart()
        self._set_processing(True)

    def update_progress(self, current: int, total: int) -> None:
        self.progress_slider.setEnabled(total > 0)
        self.restart_button.setEnabled(total > 0)
        self.progress_slider.setRange(0, max(0, total - 1))
        if not self.progress_slider.isSliderDown():
            self.progress_slider.setValue(current)
        self.progress_label.setText("{} / {} 帧".format(current, total))

    def on_worker_finished(self) -> None:
        self._processing = False
        self.start_button.setEnabled(False)
        self.append_log("工作线程已退出；如需恢复请重新启动程序")

    def _set_processing(self, enabled: bool) -> None:
        self._processing = enabled
        if enabled:
            self.worker.start_processing()
            self.start_button.setText("暂停")
        else:
            self.worker.pause_processing()
            self.start_button.setText("开始")

    @QtCore.pyqtSlot()
    def toggle_processing(self) -> None:
        self._set_processing(not self._processing)
        self.append_log("已{}：{}".format("开始" if self._processing else "暂停", "播放视频/执行识别" if self._processing else "停止播放/识别，摄像头保持预览"))

    @QtCore.pyqtSlot()
    def on_source_finished(self) -> None:
        self._processing = False
        self.start_button.setText("开始")
        self.start_button.setToolTip("视频已结束，点击开始可从头播放")

    @QtCore.pyqtSlot(QtGui.QImage)
    def update_frame(self, image: QtGui.QImage) -> None:
        self._last_image = image
        self._render_frame()

    def _render_frame(self) -> None:
        if self._last_image is None:
            return
        pixmap = QtGui.QPixmap.fromImage(self._last_image)
        self.camera_label.setPixmap(
            pixmap.scaled(
                self.camera_label.size(),
                QtCore.Qt.KeepAspectRatio,
                QtCore.Qt.SmoothTransformation,
            )
        )

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        QtCore.QTimer.singleShot(0, self._render_frame)

    def show_preview_error(self, message: str) -> None:
        self._last_image = None
        self.camera_label.clear()
        self.camera_label.setText(message)

    @QtCore.pyqtSlot(object)
    def update_detection(self, detection: Detection) -> None:
        if detection is None:
            self.class_label.setText("—")
            self.waste_label.setText("—")
            self.confidence_label.setText("—")
            return
        self.class_label.setText(detection.class_name)
        self.waste_label.setText(WASTE_NAMES[detection.waste_type])
        self.confidence_label.setText("{:.1f}%".format(detection.confidence * 100))

    @QtCore.pyqtSlot(object)
    def update_counts(self, values: dict) -> None:
        for name, value in values.items():
            if name in self.count_labels:
                self.count_labels[name].setText(str(value))

    @QtCore.pyqtSlot(object)
    def update_bins(self, values: dict) -> None:
        for name, is_full in values.items():
            if name in self.bin_labels:
                label = self.bin_labels[name]
                label.setText("满载" if is_full else "正常")
                self._tone(label, "danger" if is_full else "success")

    @QtCore.pyqtSlot(str)
    def append_log(self, message: str) -> None:
        timestamp = datetime.datetime.now().strftime("%H:%M:%S")
        self.log_browser.appendPlainText("[{}] {}".format(timestamp, message))

    @QtCore.pyqtSlot(bool)
    def update_connection(self, connected: bool) -> None:
        self.connection_label.setText("已连接" if connected else "未连接")
        self._tone(self.connection_label, "success" if connected else "danger")

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        self.worker.stop()
        if not self.worker.wait(5000):
            self.append_log("工作线程未在规定时间内退出")
            event.ignore()
            QtCore.QTimer.singleShot(500, self.close)
            return
        event.accept()
