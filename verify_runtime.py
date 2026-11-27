"""可选真实模型/TCP/Qt 后台线程闭环验证：python verify_runtime.py。"""
import os
import socket
import threading
import app.main  # Configure the Windows Qt plugin path before QApplication.

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PyQt5 import QtCore, QtWidgets
from app.ui import MainWindow
from app.worker import SortingWorker
from simulator.lower_simulator import LowerComputerSimulator


def main():
    server = socket.socket()
    server.bind(('127.0.0.1', 0))
    server.listen(1)
    port = server.getsockname()[1]
    simulator = LowerComputerSimulator(action_delay=0.05)

    def serve():
        client, address = server.accept()
        server.close()
        simulator._handle_client(client, address)

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    app = QtWidgets.QApplication([])
    worker = SortingWorker('127.0.0.1', port)
    window = MainWindow(worker, auto_start=True)
    window.show()
    frames = []
    counts = {}
    errors = []
    finished = []
    worker.frame_ready.connect(lambda image: frames.append(image.size()))
    worker.counts_changed.connect(lambda values: counts.update(values))
    worker.log_message.connect(lambda message: print(message, flush=True))
    worker.state_changed.connect(lambda state: errors.append(state) if state in ('运行异常', '通信异常') else None)

    def complete():
        finished.append(True)
        QtCore.QTimer.singleShot(400, app.quit)

    worker.source_finished.connect(complete)
    QtCore.QTimer.singleShot(90000, app.quit)
    app.exec_()
    worker.stop()
    if not worker.wait(15000):
        raise RuntimeError('工作线程未退出')
    window.close()
    thread.join(timeout=2)
    print('FRAMES:', len(frames), 'COUNTS:', counts, 'SIMULATOR:', simulator.sort_count)
    assert finished and not errors, (finished, errors)
    assert len(frames) == 396, len(frames)
    assert len(counts) == 4 and all(value >= 1 for value in counts.values()), counts
    assert sum(counts.values()) == simulator.sort_count
    assert not worker._source.cap.isOpened()
    print('PASS: 真实权重、完整视频、TCP 分片通信、Qt 后台线程、四类计数和资源释放')


if __name__ == '__main__':
    main()
