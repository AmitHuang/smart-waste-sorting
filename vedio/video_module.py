"""供 YOLO 逐帧处理的视频文件模块。

原比赛代码使用 QMediaPlayer 直接播放视频，画面无法可靠地逐帧交给 YOLO。
本考核保留原 ``vedio`` 目录名，但统一使用 OpenCV 输出 BGR 帧。
"""

from pathlib import Path
from typing import Optional, Tuple

import cv2
import numpy as np


class VideoFileSource:
    """视频文件输入源。

    使用 OpenCV 逐帧读取、跳转、重新播放并提供进度元数据。
    """

    kind = "video"

    def __init__(self, path: str) -> None:
        self.path = Path(path)
        if not self.path.is_file():
            raise FileNotFoundError("视频文件不存在：{}".format(self.path))
        self.display_name = str(self.path)
        self.cap = cv2.VideoCapture(str(self.path))
        if not self.cap.isOpened():
            self.cap.release()
            raise RuntimeError("无法打开视频：{}".format(self.path))
        self.frame_count = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT))
        self.source_fps = float(self.cap.get(cv2.CAP_PROP_FPS))
        self.duration_seconds = (
            self.frame_count / self.source_fps if self.source_fps > 0 else 0.0
        )

    @property
    def current_frame(self) -> int:
        return int(self.cap.get(cv2.CAP_PROP_POS_FRAMES))

    def read(self) -> Tuple[bool, Optional[np.ndarray]]:
        """正常结尾返回 False，提前解码失败给出明确错误。"""
        if not self.cap.isOpened():
            return False, None
        position = self.current_frame
        if self.frame_count > 0 and position >= self.frame_count:
            return False, None
        ok, frame = self.cap.read()
        if ok and frame is not None and frame.size:
            return True, frame
        if self.frame_count > 0 and position < self.frame_count:
            raise RuntimeError("视频解码失败，帧 {}：{}".format(position, self.path))
        return False, None

    def seek_frame(self, frame_index: int) -> bool:
        """跳转到有效帧，拒绝负数、越界值和非整数。"""
        if (isinstance(frame_index, bool) or not isinstance(frame_index, (int, np.integer))
                or frame_index < 0 or frame_index >= self.frame_count
                or not self.cap.isOpened()):
            return False
        return bool(self.cap.set(cv2.CAP_PROP_POS_FRAMES, int(frame_index)))

    def restart(self) -> bool:
        """从第 0 帧重新播放。"""
        return self.seek_frame(0)

    def release(self) -> None:
        self.cap.release()
