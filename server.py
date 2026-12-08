"""OssiCalc paikallinen palvelin. Käynnistys: python server.py"""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from ossicalc_backend import VALID, explain, get_videos

HERE = Path(__file__).parent
HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8000"))


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, content_type="application/json; charset=utf-8"):
        raw = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        request = urlparse(self.path)
        if request.path in ("/", "/index.html"):
            path = HERE / "index.html"
            self.send(200, path.read_bytes(), "text/html; charset=utf-8")
        elif request.path == "/api/ping":
            self.send(200, {"ok": True})
        elif request.path == "/api/videos":
            query = parse_qs(request.query)
            platform = query.get("platform", [""])[0]
            handle = query.get("handle", [""])[0]
            if platform not in ("youtube", "tiktok", "instagram") or not VALID.fullmatch(handle):
                self.send(400, {"error": "Virheellinen alusta tai käyttäjänimi."})
                return
            try:
                self.send(200, get_videos(platform, handle))
            except RuntimeError as exc:
                self.send(502, {"error": str(exc)})
            except Exception as exc:
                print("OssiCalc API error:", repr(exc))
                self.send(500, {"error": explain(exc)})
        else:
            self.send(404, {"error": "Sivua ei löydy."})

    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args))


if __name__ == "__main__":
    print(f"OssiCalc käynnissä: http://{HOST}:{PORT}")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
