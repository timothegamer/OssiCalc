"""OssiCalc-palvelin: tarjoaa sivun ja hakee videot automaattisesti.
Käynnistys: python server.py  →  avaa http://localhost:8000"""
import json, os, re, threading, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import yt_dlp

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

HERE = Path(__file__).parent
HEL = ZoneInfo("Europe/Helsinki")
CUTOFF = datetime(2026, 9, 16, tzinfo=HEL).timestamp()   # ennen tätä ei makseta
HOST, PORT = os.getenv("HOST", "127.0.0.1"), int(os.getenv("PORT", "8000"))
TTL = int(os.getenv("CACHE_MINUTES", "30")) * 60
MAXV = int(os.getenv("MAX_VIDEOS", "60"))
COOKIES = os.getenv("COOKIES_FILE") or None
IG_USER, IG_SESSION = os.getenv("IG_USERNAME"), os.getenv("IG_SESSIONID")
VALID = re.compile(r"[A-Za-z0-9._-]{1,60}")

# Vercelin funktioiden projektihakemisto (/var/task) on vain luku -tilassa.
# Käytä serverless-ympäristössä aina /tmp-kansiota; paikallisesti projektin cache.json-tiedostoa.
IS_SERVERLESS = bool(os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME") or os.getenv("NOW_REGION"))
META_FILE = Path("/tmp/ossicalc-cache.json") if IS_SERVERLESS else HERE / "cache.json"
try:
    META = json.loads(META_FILE.read_text("utf-8")) if META_FILE.exists() else {}
except (OSError, json.JSONDecodeError, TypeError):
    META = {}
memo, locks = {}, {}


def explain(e) -> str:
    t = str(e).lower()
    if any(x in t for x in ("404", "does not exist", "not found", "unavailable")):
        return "tiliä ei löytynyt – tarkista käyttäjänimi"
    if "429" in t or "too many requests" in t:
        return "alusta rajoitti pyyntöjä. Odota hetki ja yritä uudelleen"
    if any(x in t for x in ("login", "sign in", "cookie", "401", "403", "private")):
        return "alusta vaatii kirjautumisen tai esti haun. Tarkista eväste- tai istuntoasetukset"
    if any(x in t for x in ("timed out", "timeout", "read operation timed out")):
        return "yhteys aikakatkaistiin. Yritä uudelleen hetken kuluttua"
    if any(x in t for x in ("ssl", "certificate verify failed")):
        return "suojatun yhteyden muodostaminen epäonnistui. Yritä myöhemmin uudelleen"
    if "no module named" in t or "modulenotfounderror" in t:
        return "palvelimelta puuttuu tarvittava kirjasto. Tarkista requirements.txt ja tee uusi deploy"
    if any(x in t for x in ("502", "503", "500", "internal server error")):
        return "somealusta tai hakupalvelu ei vastannut oikein. Yritä myöhemmin uudelleen"
    return str(e).replace("ERROR:", "").strip()[:150] or "tuntematon virhe"


def out(platform, vid, ts, views, title, url, dur, thumbnail=None):
    return {"id": vid, "platform": platform, "date": datetime.fromtimestamp(ts, HEL).date().isoformat(),
            "views": views or 0, "title": title or "", "url": url, "duration": dur,
            "thumbnail": thumbnail or ""}


def fetch_yt(platform, handle):
    base = {"quiet": True, "no_warnings": True, "skip_download": True, "socket_timeout": 30}
    if COOKIES:
        base["cookiefile"] = COOKIES
    urls = ([f"https://www.youtube.com/@{handle}/videos", f"https://www.youtube.com/@{handle}/shorts"]
            if platform == "youtube" else [f"https://www.tiktok.com/@{handle}"])
    entries, errs, fol = [], [], None
    for u in urls:
        try:
            with yt_dlp.YoutubeDL({**base, "extract_flat": True, "playlistend": MAXV}) as y:
                info = y.extract_info(u, download=False)
            entries += [e for e in (info or {}).get("entries") or [] if e]
            if fol is None:
                fol = (info or {}).get("channel_follower_count")
        except Exception as e:  # noqa
            errs.append(e)
    if not entries:
        raise RuntimeError(explain(errs[0]) if errs else "tililtä ei löytynyt videoita")
    videos, todo = [], []
    for e in entries:
        vid = str(e.get("id") or "")
        if not vid:
            continue
        key = f"{platform}|{vid}"
        url = (f"https://www.youtube.com/watch?v={vid}" if platform == "youtube"
               else e.get("webpage_url") or e.get("url"))
        m = META.get(key)
        if m and m["ts"] < CUTOFF:
            continue
        if m and e.get("view_count") is not None:
            videos.append(out(platform, vid, m["ts"], e["view_count"], m["title"], m["url"], m["dur"], m.get("thumbnail")))
        else:
            todo.append((vid, url, key))

    def one(a):
        vid, url, key = a
        try:
            with yt_dlp.YoutubeDL({**base, "noplaylist": True}) as y:
                i = y.extract_info(url, download=False)
            ts = i.get("timestamp") or i.get("release_timestamp")
            if not ts and i.get("upload_date"):
                ts = int(datetime.strptime(i["upload_date"], "%Y%m%d").replace(tzinfo=HEL).timestamp())
            if not ts:
                return None
            META[key] = {"ts": ts, "title": i.get("title") or "", "dur": i.get("duration"),
                         "url": i.get("webpage_url") or url, "thumbnail": i.get("thumbnail") or ""}
            return out(platform, vid, ts, i.get("view_count"), META[key]["title"], META[key]["url"], META[key]["dur"], META[key]["thumbnail"])
        except Exception:  # noqa
            return None

    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(one, todo))
    warn = [f"{res.count(None)} videon tietoja ei saatu haettua"] if None in res else []
    videos += [r for r in res if r]
    try:
        META_FILE.write_text(json.dumps(META), "utf-8")
    except OSError:
        # Välimuisti on valinnainen; tiedonhaku jatkuu vaikka tallennus ei onnistu.
        pass
    return [v for v in videos if datetime.fromisoformat(v["date"]).replace(tzinfo=HEL).timestamp() >= CUTOFF], fol, warn


def fetch_ig(handle):
    if not (IG_USER and IG_SESSION):
        raise RuntimeError("Instagram vaatii IG_USERNAME ja IG_SESSIONID (.env)")
    import instaloader
    L = instaloader.Instaloader(quiet=True, download_pictures=False, download_videos=False,
                                download_video_thumbnails=False, download_geotags=False, download_comments=False,
                                save_metadata=False, compress_json=False, max_connection_attempts=1)
    L.context._session.cookies.set("sessionid", IG_SESSION, domain=".instagram.com")
    L.context.username = IG_USER
    try:
        prof = instaloader.Profile.from_username(L.context, handle)
        videos, old = [], 0
        for p in prof.get_posts():
            if len(videos) >= MAXV or old >= 5:
                break
            ts = int(p.date_utc.replace(tzinfo=timezone.utc).timestamp())
            if ts < CUTOFF:
                old += 1
                continue
            if p.is_video:
                videos.append(out("instagram", p.shortcode, ts,
                                  getattr(p, "video_play_count", None) or p.video_view_count,
                                  (p.caption or "")[:100], f"https://www.instagram.com/reel/{p.shortcode}/",
                                  p.video_duration, getattr(p, "url_overview", None)))
        return videos, prof.followers, []
    except instaloader.exceptions.InstaloaderException as e:
        raise RuntimeError("Instagram: " + explain(e))


def get_videos(platform, handle):
    key = (platform, handle.lower())
    with locks.setdefault(key, threading.Lock()):
        hit = memo.get(key)
        if hit and time.time() - hit[0] < TTL:
            return hit[1]
        videos, fol, warn = fetch_ig(handle) if platform == "instagram" else fetch_yt(platform, handle)
        data = {"videos": videos, "followers": fol, "warnings": warn}
        memo[key] = (time.time(), data)
        return data


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, ctype="application/json; charset=utf-8"):
        b = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ("/", "/index.html"):
            self.send(200, (HERE / "ossicalc.html").read_bytes(), "text/html; charset=utf-8")
        elif u.path == "/api/ping":
            self.send(200, {"ok": True})
        elif u.path == "/api/videos":
            q = parse_qs(u.query)
            platform, handle = q.get("platform", [""])[0], q.get("handle", [""])[0]
            if platform not in ("youtube", "tiktok", "instagram") or not VALID.fullmatch(handle):
                return self.send(400, {"error": "virheellinen alusta tai käyttäjänimi"})
            try:
                self.send(200, get_videos(platform, handle))
            except RuntimeError as e:
                self.send(502, {"error": str(e)})
            except Exception as e:  # noqa
                self.send(500, {"error": explain(e)})
        else:
            self.send(404, {"error": "ei löydy"})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print(f"OssiCalc käynnissä: http://{HOST}:{PORT}")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
