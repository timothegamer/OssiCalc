from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse
import json

from ossicalc_backend import VALID, explain, get_videos


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        query = parse_qs(urlparse(self.path).query)
        platform = query.get("platform", [""])[0]
        handle = query.get("handle", [""])[0]

        if platform not in ("youtube", "tiktok", "instagram") or not VALID.fullmatch(handle):
            return self.send_json(400, {"error": "virheellinen alusta tai käyttäjänimi"})

        try:
            self.send_json(200, get_videos(platform, handle))
        except RuntimeError as exc:
            self.send_json(502, {"error": str(exc)})
        except Exception as exc:
            print("OssiCalc /api/videos error:", repr(exc))
            self.send_json(500, {"error": explain(exc)})

    def send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)
