"""Local HTTP server launcher for 자격증 이론 뷰어 (port 8090, separate from CBT-Study 8000)."""
import functools
import http.server
import socket
import webbrowser
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP_DIR = ROOT / "app"
PORT = 8090


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def main():
    url = f"http://127.0.0.1:{PORT}/"
    if port_in_use(PORT):
        print(f"이미 실행 중입니다: {url}")
        webbrowser.open(url)
        return
    handler = functools.partial(QuietHandler, directory=str(APP_DIR))
    httpd = ThreadingHTTPServer(("127.0.0.1", PORT), handler)
    print(f"자격증 이론 뷰어 실행 중: {url} (종료: Ctrl+C)")
    webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
