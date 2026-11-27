"""统一创建视频文件和实时摄像头输入源。"""

from abc import ABC, abstractmethod
import json
import http.client
import socket
import secrets
import time
import os
from pathlib import Path
from typing import Optional, Tuple
from urllib.parse import urlsplit

import cv2
import numpy as np

from vedio.video_module import VideoFileSource


DEFAULT_VIDEO = "assets/assessment_demo.mp4"


class FrameSource(ABC):
    kind = "unknown"
    display_name = "未知图像源"

    @abstractmethod
    def read(self) -> Tuple[bool, Optional[np.ndarray]]:
        raise NotImplementedError

    @abstractmethod
    def restart(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def release(self) -> None:
        raise NotImplementedError


class CameraFrameSource(FrameSource):
    kind = "camera"

    def __init__(self, camera_index: int) -> None:
        self.source = camera_index
        self.display_name = "摄像头 {}".format(camera_index)
        self.cap = None
        self._first_frame = None
        backends = (cv2.CAP_DSHOW, cv2.CAP_MSMF, cv2.CAP_ANY) if os.name == "nt" else (cv2.CAP_ANY,)
        for backend in backends:
            cap = cv2.VideoCapture(camera_index, backend)
            if cap.isOpened():
                ok, frame = cap.read()
                if ok and frame is not None:
                    self.cap, self._first_frame = cap, frame
                    break
            cap.release()
        if self.cap is None:
            raise RuntimeError("摄像头 {} 无法读取，请检查设备编号、相机权限及是否被其他程序占用".format(camera_index))
        self.frame_count = 0
        self.source_fps = float(self.cap.get(cv2.CAP_PROP_FPS))

    def read(self) -> Tuple[bool, Optional[np.ndarray]]:
        if self._first_frame is not None:
            frame, self._first_frame = self._first_frame, None
            return True, frame
        return self.cap.read()

    def restart(self) -> bool:
        return False

    def release(self) -> None:
        self.cap.release()


class BridgeConnectionError(RuntimeError):
    """可恢复的摄像头桥接网络错误。"""


class BridgeSessionExpired(RuntimeError):
    """服务重启或闲置清理后，需要重新打开摄像头会话。"""


class IPv4CameraConnection(http.client.HTTPConnection):
    """仅影响摄像头桥接；不修改全局 DNS、代理或 Docker 网络设置。"""

    def connect(self):
        last_error = None
        for family, kind, proto, _, address in socket.getaddrinfo(
                self.host, self.port, socket.AF_INET, socket.SOCK_STREAM):
            sock = socket.socket(family, kind, proto)
            sock.settimeout(self.timeout)
            try:
                sock.connect(address)
            except OSError as exc:
                sock.close()
                last_error = exc
            else:
                self.sock = sock
                return
        raise last_error or OSError("摄像头桥接没有可用的 IPv4 地址")


class BridgeCameraSource(FrameSource):
    """使用 IPv4/连接复用/有界重试接收 Windows 摄像头，自动重建过期会话。"""

    kind = "camera"

    def __init__(self, camera_index: int) -> None:
        self.source = camera_index
        self.display_name = "摄像头 {}".format(camera_index)
        self.frame_count = 0
        self.source_fps = 20.0
        self._session = None
        self._sequence = -1
        self._connection = None
        self._closed = False
        self._was_open = False
        self._client_id = secrets.token_urlsafe(20)
        self._address = urlsplit(os.environ["CAMERA_BRIDGE_URL"].rstrip("/"))
        if self._address.scheme != "http" or not self._address.hostname:
            raise ValueError("摄像头桥接需要有效的本机 HTTP 地址")
        token_file = Path(os.environ.get("CAMERA_BRIDGE_TOKEN_FILE", "/run/camera-bridge/token"))
        try:
            self._token = token_file.read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise RuntimeError("Windows 摄像头桥接未启动，请先在电脑上双击“启动Docker.cmd”，再打开摄像头") from exc
        self._open_session()

    def _disconnect(self):
        connection, self._connection = self._connection, None
        if connection:
            connection.close()

    def _request(self, path: str, method: str = "GET"):
        # POST open 不盲目重发，防止旧服务创建未知的重复会话。
        attempts = 2 if method == "GET" else 1
        for attempt in range(attempts):
            try:
                if self._connection is None:
                    self._connection = IPv4CameraConnection(
                        self._address.hostname, self._address.port or 80, timeout=2.0)
                self._connection.request(method, (self._address.path.rstrip('/') + path),
                                         headers={"Authorization": "Bearer " + self._token,
                                                  "X-Camera-Client": self._client_id})
                response = self._connection.getresponse()
                body = response.read()
                headers = response.headers
                status = response.status
            except (OSError, http.client.HTTPException) as exc:
                self._disconnect()
                if attempt + 1 < attempts:
                    time.sleep(0.15)
                    continue
                raise BridgeConnectionError("摄像头桥接网络暂时不可达，正在重试：{}".format(exc)) from exc
            if status >= 400:
                try:
                    error = json.loads(body.decode("utf-8"))
                    detail = error["error"]
                except (ValueError, KeyError):
                    detail, error = "HTTP {}".format(status), {}
                if error.get("code") == "SESSION_EXPIRED" or "已关闭或过期" in detail:
                    raise BridgeSessionExpired(detail)
                if self._was_open and path.startswith('/open/') and "已被另一个预览使用" in detail:
                    raise BridgeConnectionError("等待旧摄像头会话释放，正在重连")
                raise RuntimeError("摄像头桥接：{}".format(detail))
            return body, headers

    def _open_session(self):
        info = json.loads(self._request("/open/{}".format(self.source), "POST")[0])
        self._session = info["session"]
        self.source_fps = float(info["fps"])
        self._sequence = -1
        self._was_open = True

    def read(self) -> Tuple[bool, Optional[np.ndarray]]:
        if self._closed:
            return False, None
        if self._session is None:
            self._open_session()
        try:
            data, headers = self._request("/frame/{}?after={}".format(self._session, self._sequence))
        except BridgeSessionExpired:
            self._session = None
            self._open_session()
            data, headers = self._request("/frame/{}?after=-1".format(self._session))
        self._sequence = int(headers.get("X-Frame-Sequence", "-1"))
        frame = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            raise RuntimeError("摄像头桥接图像解码失败")
        return True, frame

    def restart(self) -> bool:
        return False

    def release(self) -> None:
        self._closed = True
        session, self._session = self._session, None
        try:
            if session:
                self._request("/close/" + session, "POST")
        except RuntimeError:
            pass
        finally:
            self._disconnect()


def create_frame_source(kind: str, value: str = "") -> FrameSource:
    if kind == "video":
        return VideoFileSource(value or DEFAULT_VIDEO)
    if kind == "camera":
        try:
            camera_index = int(value or 0)
        except ValueError as exc:
            raise ValueError("摄像头编号必须是整数") from exc
        if camera_index < 0:
            raise ValueError("摄像头编号不能为负数")
        if os.environ.get("CAMERA_BRIDGE_URL"):
            return BridgeCameraSource(camera_index)
        return CameraFrameSource(camera_index)
    raise ValueError("未知图像源：{}；只允许 video 或 camera".format(kind))
