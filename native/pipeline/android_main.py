"""App Android (Oppo N3) tự tính như app Mac: Python nhúng trong APK (serious_python) chạy file này ở luồng nền.
Không có stdin/stdout như tiến trình Mac → mở cổng TCP 127.0.0.1:$KPI_PORT, mỗi dòng 1 JSON như local_engine.py.
Dòng đầu của mỗi kết nối phải là mã bí mật $KPI_SECRET (app khác trên máy không gọi được).
Yêu cầu chạy lần lượt (1 khoá) — App.py + pandas không chạy song song an toàn."""
import json
import os
import socketserver
import sys
import threading
import traceback

# Oppo/ColorOS ẩn log app → lỗi Python ghi ra file adb đọc được
try:
    _ld = os.environ.get('KPI_LOG_DIR')
    if _ld:
        os.makedirs(_ld, exist_ok=True)
        sys.stderr = open(os.path.join(_ld, 'py.log'), 'a', buffering=1, encoding='utf-8')
        print('--- python start', file=sys.stderr)
except Exception:  # noqa: BLE001
    pass

# serious_python chạy file này không có __file__ → app truyền thư mục qua KPI_APP_DIR
sys.path.insert(0, os.environ.get('KPI_APP_DIR') or os.path.dirname(os.path.abspath(globals().get('__file__', '.'))))
os.environ.setdefault('MPLBACKEND', 'Agg')

_lock = threading.Lock()
_SECRET = os.environ.get('KPI_SECRET', '')
_err = None
try:
    import local_engine  # noqa: E402  (nạp pandas, App.py helpers)
except Exception:  # noqa: BLE001
    _err = traceback.format_exc()[-800:]
try:
    import python_calamine  # noqa: F401,E402
    _XL = 'calamine'
except Exception:  # noqa: BLE001
    _XL = 'openpyxl'


class _H(socketserver.StreamRequestHandler):
    def handle(self):
        if self.rfile.readline().decode('utf-8').strip() != _SECRET:
            return
        self.wfile.write((json.dumps({'ready': _err is None, 'error': _err, 'xl': _XL}) + '\n').encode())
        self.wfile.flush()
        for raw in self.rfile:
            line = raw.decode('utf-8')
            if not line.strip():
                continue
            msg = json.loads(line)
            if _err is not None:
                res = {'id': msg.get('id'), 'error': 'Python lỗi khởi động: ' + _err}
            else:
                with _lock:
                    res = local_engine.handle(msg)
            self.wfile.write((json.dumps(res, ensure_ascii=False) + '\n').encode('utf-8'))
            self.wfile.flush()


class _S(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


_S(('127.0.0.1', int(os.environ.get('KPI_PORT', '47831'))), _H).serve_forever()
