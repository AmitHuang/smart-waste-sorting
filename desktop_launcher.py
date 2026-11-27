"""Windows 打包入口：定位项目资源并自动启动本机模拟下位机。"""
import os
import socket
import sys
import threading
import traceback
from pathlib import Path


def main():
    root = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
    os.chdir(str(root))
    log_dir = root / 'logs'
    log_dir.mkdir(exist_ok=True)
    log_name = 'camera-bridge.log' if '--camera-bridge' in sys.argv else 'desktop.log'
    log = (log_dir / log_name).open('a', encoding='utf-8', buffering=1)
    sys.stdout = log
    sys.stderr = log
    self_test = '--self-test' in sys.argv
    try:
        if '--camera-bridge' in sys.argv:
            from app.camera_bridge import serve
            serve(root)
            return 0
        if self_test:
            os.environ['QT_QPA_PLATFORM'] = 'offscreen'
            import verify_runtime
            verify_runtime.main()
            (log_dir / 'self-test-result.txt').write_text('PASS\n', encoding='utf-8')
            return 0

        from simulator.lower_simulator import LowerComputerSimulator
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.bind(('127.0.0.1', 0))
        server.listen(4)
        port = server.getsockname()[1]
        simulator = LowerComputerSimulator()

        def serve():
            while True:
                try:
                    client, address = server.accept()
                except OSError:
                    return
                threading.Thread(target=simulator._handle_client, args=(client, address), daemon=True).start()

        threading.Thread(target=serve, name='desktop-lower-simulator', daemon=True).start()
        # 桌面快捷启动使用私有端口，不占用 Docker/手动调试的 9000 端口。
        sys.argv = [sys.argv[0], '--sim-host', '127.0.0.1', '--sim-port', str(port)]
        from app.main import main as run_app
        try:
            run_app()
        finally:
            server.close()
    except Exception:
        error = traceback.format_exc()
        log.write(error)
        if self_test:
            (log_dir / 'self-test-result.txt').write_text('FAIL\n' + error, encoding='utf-8')
        else:
            from PyQt5 import QtWidgets
            app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
            QtWidgets.QMessageBox.critical(None, '智能垃圾分拣系统启动失败',
                                          '请保留 exe 同目录的 _internal、Predict 和 assets 文件夹。\n详细错误：\n' + error)
        return 1
    return 0


if __name__ == '__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    sys.exit(main())
