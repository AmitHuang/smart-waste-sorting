"""Windows 本机摄像头桥接，按需打开设备；令牌仅通过本地共享文件传给容器。"""
import json
import os
from pathlib import Path
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs

import cv2

from .frame_sources import CameraFrameSource


class CameraSession:
    def __init__(self, index, client_id=""):
        self.index = index
        self.client_id = client_id
        self.id = secrets.token_urlsafe(24)
        self.condition = threading.Condition()
        self.stop = threading.Event()
        self.ready = threading.Event()
        self.jpeg = None
        self.sequence = -1
        self.error = None
        self.last_access = time.monotonic()
        self.fps = 20.0
        self.thread = threading.Thread(target=self._capture, daemon=True)
        self.thread.start()

    def _capture(self):
        source = None
        try:
            # 同一线程完成设备创建、读取与释放，兼容 Windows 驱动。
            source = CameraFrameSource(self.index)
            while not self.stop.is_set():
                started = time.monotonic()
                ok, frame = source.read()
                if not ok or frame is None:
                    raise RuntimeError("摄像头 {} 读取失败，请检查设备是否断开".format(self.index))
                height, width = frame.shape[:2]
                if width > 1280:
                    frame = cv2.resize(frame, (1280, int(height * 1280 / width)))
                ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
                if not ok:
                    raise RuntimeError("摄像头图像编码失败")
                with self.condition:
                    self.jpeg = encoded.tobytes()
                    self.sequence += 1
                    self.condition.notify_all()
                self.ready.set()
                self.stop.wait(max(0, 1.0 / self.fps - (time.monotonic() - started)))
        except Exception as exc:
            self.error = str(exc)
        finally:
            if source is not None:
                source.release()
            self.ready.set()
            with self.condition:
                self.condition.notify_all()

    def close(self):
        self.stop.set()
        self.thread.join(timeout=3)


class CameraBridgeServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, token):
        super().__init__(address, CameraBridgeHandler)
        self.token = token
        self.sessions = {}
        self.lock = threading.Lock()
        self.closing = threading.Event()
        threading.Thread(target=self._reap_idle, daemon=True).start()

    def _reap_idle(self):
        while not self.closing.wait(1):
            expired = []
            with self.lock:
                for key, session in list(self.sessions.items()):
                    if time.monotonic() - session.last_access > 15:
                        expired.append(self.sessions.pop(key))
            for session in expired:
                session.close()

    def server_close(self):
        self.closing.set()
        with self.lock:
            sessions, self.sessions = list(self.sessions.values()), {}
        for session in sessions:
            session.close()
        super().server_close()


class CameraBridgeHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *_args):
        pass

    def _respond(self, status, payload, content_type="application/json", headers=None):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if isinstance(payload, dict) else payload
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (headers or {}).items():
            self.send_header(key, str(value))
        self.end_headers()
        self.wfile.write(data)

    def _handle(self):
        route = urlsplit(self.path)
        if route.path == "/health" and self.command == "GET":
            self._respond(200, {"service": "waste-camera-bridge", "version": 2})
            return
        if not secrets.compare_digest(self.headers.get("Authorization", ""), "Bearer " + self.server.token):
            self._respond(403, {"error": "桥接授权失败，请重启摄像头桥接与容器"})
            return
        parts = route.path.strip("/").split("/")
        try:
            if parts == ["shutdown"] and self.command == "POST":
                self._respond(200, {"closed": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
            elif len(parts) == 2 and parts[0] == "open" and self.command == "POST":
                index = int(parts[1])
                if not 0 <= index <= 99:
                    raise ValueError("摄像头编号必须在 0～99 范围")
                with self.server.lock:
                    client_id = self.headers.get("X-Camera-Client", "")
                    existing = next((s for s in self.server.sessions.values() if s.index == index), None)
                    if existing and (not client_id or existing.client_id != client_id):
                        raise ValueError("摄像头已被另一个预览使用，请先关闭旧预览")
                    session = existing or CameraSession(index, client_id)
                    self.server.sessions[session.id] = session
                    session.last_access = time.monotonic()
                if not session.ready.wait(3) or session.error:
                    with self.server.lock:
                        self.server.sessions.pop(session.id, None)
                    session.close()
                    raise ValueError(session.error or "摄像头打开超时")
                self._respond(200, {"session": session.id, "fps": session.fps})
            elif len(parts) == 2 and parts[0] == "frame" and self.command == "GET":
                with self.server.lock:
                    session = self.server.sessions.get(parts[1])
                    if session:
                        session.last_access = time.monotonic()
                if session is None:
                    self._respond(409, {"error": "摄像头预览已关闭或过期", "code": "SESSION_EXPIRED"})
                    return
                after = int(parse_qs(route.query).get("after", ["-1"])[0])
                with session.condition:
                    session.condition.wait_for(lambda: session.sequence > after or session.error or session.stop.is_set(), timeout=2)
                    if session.error:
                        raise ValueError(session.error)
                    jpeg, sequence = session.jpeg, session.sequence
                if jpeg is None:
                    raise ValueError("摄像头尚未提供画面")
                self._respond(200, jpeg, "image/jpeg", {"X-Frame-Sequence": sequence})
            elif len(parts) == 2 and parts[0] == "close" and self.command == "POST":
                with self.server.lock:
                    session = self.server.sessions.pop(parts[1], None)
                if session:
                    session.close()
                self._respond(200, {"closed": True})
            else:
                self._respond(404, {"error": "未知摄像头接口"})
        except (ValueError, RuntimeError) as exc:
            self._respond(409, {"error": str(exc)})

    def do_GET(self):
        self._handle()

    def do_POST(self):
        self._handle()


def serve(root=None):
    root = Path(root or Path(__file__).resolve().parent.parent)
    directory = root / ".camera-bridge"
    directory.mkdir(exist_ok=True)
    token_path = directory / "token"
    if not token_path.exists():
        token_path.write_text(secrets.token_urlsafe(32), encoding="utf-8")
    token = token_path.read_text(encoding="utf-8").strip()
    port = int(os.environ.get("CAMERA_BRIDGE_PORT", "8765"))
    try:
        server = CameraBridgeServer(("0.0.0.0", port), token)
    except OSError:
        # 重复启动时只接受同类服务已运行，不打开第二份摄像头。
        from urllib.request import build_opener, ProxyHandler
        with build_opener(ProxyHandler({})).open("http://127.0.0.1:{}/health".format(port), timeout=2) as response:
            if json.loads(response.read()).get("service") != "waste-camera-bridge":
                raise RuntimeError("摄像头桥接端口被其他程序占用")
        return
    print("摄像头桥接已启动，端口 {}；仅在界面打开摄像头时读取设备".format(port), flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    serve()
