"""Offline demo targets; standard library only. Run in a separate terminal."""

import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class DemoHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/ok":
            code = 200
        elif self.path == "/unavailable":
            code = 503
        elif self.path == "/slow":
            time.sleep(3)
            code = 200
        else:
            code = 404
        try:
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.end_headers()
        except (BrokenPipeError, ConnectionResetError):
            pass  # Expected when the monitor times out on /slow.


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 9000), DemoHandler) as server:
        print("Demo targets: http://127.0.0.1:9000/{ok,unavailable,slow}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
