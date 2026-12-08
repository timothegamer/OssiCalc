"""OssiCalc-palvelin: tarjoaa sivun ja hakee videot automaattisesti.
Käynnistys: python server.py  →  avaa http://localhost:8000"""
import base64, json, os, re, threading, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse, quote, urlencode
from urllib.request import Request, urlopen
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
YT_API_KEY = os.getenv("YOUTUBE_API_KEY") or ""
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
CACHE_URL = (os.getenv("UPSTASH_REDIS_REST_URL") or os.getenv("KV_REST_API_URL") or "").rstrip("/")
CACHE_TOKEN = os.getenv("UPSTASH_REDIS_REST_TOKEN") or os.getenv("KV_REST_API_TOKEN") or ""
STALE_TTL = max(TTL * 24, 86400 * 7)


def _redis_command(*parts):
    if not (CACHE_URL and CACHE_TOKEN):
        return None
    path = "/".join(quote(str(x).lower() if i == 0 or str(x).upper() == "EX" else str(x), safe="") for i, x in enumerate(parts))
    req = Request(f"{CACHE_URL}/{path}", headers={"Authorization": f"Bearer {CACHE_TOKEN}"})
    with urlopen(req, timeout=4) as response:
        return json.loads(response.read().decode("utf-8")).get("result")


def _cache_key(platform, handle):
    return f"ossicalc:v2:{platform}:{handle.lower()}"


def _read_cache(platform, handle):
    key = _cache_key(platform, handle)
    try:
        raw = _redis_command("GET", key)
        if raw:
            data = json.loads(base64.b64decode(raw).decode("utf-8"))
            if isinstance(data, dict) and isinstance(data.get("videos"), list):
                return {**data, "_cache_source": "redis"}
    except Exception:
        pass
    local = META.get("account:" + key)
    if isinstance(local, dict) and isinstance(local.get("data"), dict) and time.time() - local.get("saved", 0) < STALE_TTL:
        return {**local["data"], "_cached_at": local.get("saved", 0)}
    return None


def _write_cache(platform, handle, data):
    key = _cache_key(platform, handle)
    saved = int(time.time())
    stored = {**data, "_cached_at": saved}
    META["account:" + key] = {"saved": saved, "data": stored}
    try:
        META_FILE.parent.mkdir(parents=True, exist_ok=True)
        META_FILE.write_text(json.dumps(META, ensure_ascii=False), "utf-8")
    except (OSError, TypeError):
        pass
    try:
        packed = base64.b64encode(json.dumps(stored, ensure_ascii=False).encode("utf-8")).decode("ascii")
        _redis_command("SET", key, packed, "EX", STALE_TTL)
    except Exception:
        pass


def explain(e) -> str:
    t = str(e).lower()
    if any(x in t for x in ("404", "does not exist", "not found", "unavailable")):
        return "tiliä ei löytynyt – tarkista käyttäjänimi"
    if "quotaexceeded" in t or "quota exceeded" in t:
        return "YouTuben API-kiintiö täyttyi. Odota kiintiön palautumista tai tarkista Google Cloudin käyttörajat"
    if "keyinvalid" in t or "api key not valid" in t or "youtube data api" in t and "key" in t:
        return "YouTube Data API -avain ei kelpaa. Tarkista YOUTUBE_API_KEY ja YouTube Data API v3 -käyttöönotto"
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


def _yt_api_request(endpoint, **params):
    params["key"] = YT_API_KEY
    url = "https://www.googleapis.com/youtube/v3/" + endpoint + "?" + urlencode(params)
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "OssiCalc/1.0"})
    try:
        with urlopen(request, timeout=12) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        detail = ""
        try:
            payload = json.loads(exc.read().decode("utf-8"))
            detail = payload.get("error", {}).get("message", "")
            reasons = payload.get("error", {}).get("errors", [])
            if reasons:
                detail += " " + " ".join(str(x.get("reason", "")) for x in reasons)
        except Exception:
            detail = str(exc)
        raise RuntimeError("YouTube Data API: " + (detail or str(exc))) from exc


def _iso_duration_seconds(value):
    match = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", value or "")
    if not match:
        return None
    days, hours, minutes, seconds = (int(x or 0) for x in match.groups())
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def fetch_youtube_api(handle):
    """YouTube Data API: kanava + uploads-soittolista + videoiden tiedot erissä."""
    channel_data = _yt_api_request("channels", part="contentDetails,statistics", forHandle=handle)
    channels = channel_data.get("items") or []
    if not channels:
        raise RuntimeError("YouTube-kanavaa ei löytynyt tällä käyttäjänimellä")
    channel = channels[0]
    uploads = channel.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
    if not uploads:
        raise RuntimeError("YouTube-kanavan videosyötettä ei löytynyt")
    followers = int(channel.get("statistics", {}).get("subscriberCount", 0) or 0)

    playlist_items, token = [], None
    while len(playlist_items) < MAXV:
        args = {"part": "snippet,contentDetails", "playlistId": uploads,
                "maxResults": min(50, MAXV - len(playlist_items))}
        if token:
            args["pageToken"] = token
        page = _yt_api_request("playlistItems", **args)
        playlist_items.extend(page.get("items") or [])
        token = page.get("nextPageToken")
        if not token:
            break

    ids = [str(x.get("contentDetails", {}).get("videoId") or
               x.get("snippet", {}).get("resourceId", {}).get("videoId") or "") for x in playlist_items]
    ids = [x for x in ids if x]
    details = {}
    for offset in range(0, len(ids), 50):
        batch = ids[offset:offset + 50]
        if not batch:
            continue
        result = _yt_api_request("videos", part="snippet,statistics,contentDetails", id=",".join(batch))
        for item in result.get("items") or []:
            details[item.get("id", "")] = item

    videos = []
    for item in playlist_items:
        snippet = item.get("snippet") or {}
        vid = (item.get("contentDetails") or {}).get("videoId") or (snippet.get("resourceId") or {}).get("videoId")
        if not vid:
            continue
        detail = details.get(vid, {})
        meta = detail.get("snippet") or snippet
        published = (item.get("contentDetails") or {}).get("videoPublishedAt") or meta.get("publishedAt") or snippet.get("publishedAt")
        if not published:
            continue
        try:
            ts = datetime.fromisoformat(published.replace("Z", "+00:00")).timestamp()
        except (TypeError, ValueError):
            continue
        if ts < CUTOFF:
            continue
        stats = detail.get("statistics") or {}
        content = detail.get("contentDetails") or {}
        thumbs = meta.get("thumbnails") or snippet.get("thumbnails") or {}
        thumb = next((thumbs[k].get("url") for k in ("maxres", "standard", "high", "medium", "default")
                      if thumbs.get(k, {}).get("url")), f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg")
        title = meta.get("title") or snippet.get("title") or ""
        url = f"https://www.youtube.com/watch?v={vid}"
        duration = _iso_duration_seconds(content.get("duration"))
        views = int(stats.get("viewCount", 0) or 0)
        videos.append(out("youtube", vid, ts, views, title, url, duration, thumb))
        META[f"youtube|{vid}"] = {"ts": ts, "title": title, "dur": duration, "url": url,
                                   "thumbnail": thumb, "views": views}
    videos.sort(key=lambda v: (v["date"], v["views"]), reverse=True)
    return videos, followers, []


def fetch_yt(platform, handle):
    """Alkuperäinen OssiCalcin YouTube/TikTok-haku yt-dlp:llä."""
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
            thumb = m.get("thumbnail") or e.get("thumbnail") or (f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg" if platform == "youtube" else "")
            videos.append(out(platform, vid, m["ts"], e["view_count"], m["title"], m["url"], m["dur"], thumb))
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
            thumb = i.get("thumbnail") or (f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg" if platform == "youtube" else "")
            META[key] = {"ts": ts, "title": i.get("title") or "", "dur": i.get("duration"),
                         "url": i.get("webpage_url") or url, "thumbnail": thumb, "views": i.get("view_count") or 0}
            return out(platform, vid, ts, i.get("view_count"), META[key]["title"], META[key]["url"], META[key]["dur"], thumb)
        except Exception:  # noqa
            return None

    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(one, todo))
    warn = [f"{res.count(None)} videon tietoja ei saatu haettua"] if None in res else []
    videos += [r for r in res if r]
    META_FILE.write_text(json.dumps(META, ensure_ascii=False), "utf-8")
    return [v for v in videos if datetime.fromisoformat(v["date"]).replace(tzinfo=HEL).timestamp() >= CUTOFF], fol, warn


def fetch_yt_dlp(platform, handle):
    """Hae kanavan videot yhtenä playlist-pyyntönä; yksittäiset videot ovat varareitti."""
    base = {
        "quiet": True, "no_warnings": True, "skip_download": True,
        "socket_timeout": 18, "retries": 2, "extractor_retries": 2,
        "fragment_retries": 1, "ignoreerrors": True,
    }
    if COOKIES:
        base["cookiefile"] = COOKIES
    urls = ([f"https://www.youtube.com/@{handle}/videos", f"https://www.youtube.com/@{handle}/shorts"]
            if platform == "youtube" else [f"https://www.tiktok.com/@{handle}"])
    entries, errs, fol = [], [], None
    seen = set()
    for u in urls:
        try:
            # Älä käytä extract_flat: True: se jättää usein julkaisupäivän,
            # katselut ja pikkukuvan tyhjiksi ja pakottaa N erillistä pyyntöä.
            opts = {**base, "playlistend": MAXV, "extract_flat": False}
            with yt_dlp.YoutubeDL(opts) as y:
                info = y.extract_info(u, download=False)
            if not info:
                continue
            if fol is None:
                fol = info.get("channel_follower_count") or info.get("follower_count")
            for e in info.get("entries") or [info]:
                if not e:
                    continue
                vid = str(e.get("id") or "")
                if vid and vid not in seen:
                    seen.add(vid)
                    entries.append(e)
        except Exception as exc:
            errs.append(exc)
    if not entries:
        raise RuntimeError(explain(errs[0]) if errs else "Kanavalta ei löytynyt julkisia videoita")

    videos, missing = [], []
    for e in entries[:MAXV * (2 if platform == "youtube" else 1)]:
        vid = str(e.get("id") or "")
        if not vid:
            continue
        key = f"{platform}|{vid}"
        url = (f"https://www.youtube.com/watch?v={vid}" if platform == "youtube"
               else e.get("webpage_url") or e.get("url") or f"https://www.tiktok.com/@{handle}/video/{vid}")
        cached = META.get(key)
        ts = e.get("timestamp") or e.get("release_timestamp")
        upload_date = e.get("upload_date") or e.get("release_date")
        if not ts and upload_date:
            try:
                ts = int(datetime.strptime(upload_date, "%Y%m%d").replace(tzinfo=HEL).timestamp())
            except (TypeError, ValueError):
                pass
        if ts:
            title = e.get("title") or (cached or {}).get("title") or ""
            thumb = e.get("thumbnail") or (cached or {}).get("thumbnail") or ""
            if platform == "youtube" and not thumb:
                thumb = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
            dur = e.get("duration") if e.get("duration") is not None else (cached or {}).get("dur")
            META[key] = {"ts": ts, "title": title, "dur": dur, "url": e.get("webpage_url") or url, "thumbnail": thumb}
            if ts >= CUTOFF:
                videos.append(out(platform, vid, ts, e.get("view_count") or (cached or {}).get("views"), title,
                                  META[key]["url"], dur, thumb))
        elif cached and cached.get("ts"):
            # Jos YouTube jättää päivän tällä kertaa pois, käytä aiemmin tallennettua.
            if cached["ts"] >= CUTOFF:
                thumb = cached.get("thumbnail") or (f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg" if platform == "youtube" else "")
                videos.append(out(platform, vid, cached["ts"], e.get("view_count") or cached.get("views"),
                                  e.get("title") or cached.get("title"), url, e.get("duration") or cached.get("dur"), thumb))
        else:
            missing.append((vid, url, key))

    # Vain puuttuvat tiedot haetaan erikseen ja sarjallisesti; älä tee kymmeniä
    # samanaikaisia pyyntöjä, jotka laukaisevat YouTuben rajoitukset.
    failed = max(0, len(missing) - 8)
    for vid, url, key in missing[:8]:
        try:
            with yt_dlp.YoutubeDL({**base, "noplaylist": True}) as y:
                info = y.extract_info(url, download=False)
            if not info:
                failed += 1
                continue
            ts = info.get("timestamp") or info.get("release_timestamp")
            date = info.get("upload_date") or info.get("release_date")
            if not ts and date:
                ts = int(datetime.strptime(date, "%Y%m%d").replace(tzinfo=HEL).timestamp())
            if not ts:
                failed += 1
                continue
            thumb = info.get("thumbnail") or (f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg" if platform == "youtube" else "")
            META[key] = {"ts": ts, "title": info.get("title") or "", "dur": info.get("duration"),
                         "url": info.get("webpage_url") or url, "thumbnail": thumb, "views": info.get("view_count") or 0}
            if ts >= CUTOFF:
                videos.append(out(platform, vid, ts, info.get("view_count"), META[key]["title"], META[key]["url"], META[key]["dur"], thumb))
        except Exception:
            failed += 1
        time.sleep(0.35)

    # Vakioi pikkukuvat myös aiemmin tallennetuille videoille.
    for v in videos:
        if platform == "youtube" and not v["thumbnail"]:
            v["thumbnail"] = f"https://i.ytimg.com/vi/{v['id']}/hqdefault.jpg"
    try:
        META_FILE.parent.mkdir(parents=True, exist_ok=True)
        META_FILE.write_text(json.dumps(META, ensure_ascii=False), "utf-8")
    except (OSError, TypeError):
        pass
    warn = [f"{failed} videon lisätietoja puuttuu; muut videot ladattiin normaalisti"] if failed else []
    videos.sort(key=lambda v: (v["date"], v["views"]), reverse=True)
    return videos, fol, warn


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
            return {**hit[1], "cache": "memory"}
        stale = _read_cache(platform, handle)
        if stale and stale.get("_cached_at") and time.time() - stale["_cached_at"] < TTL:
            data = {k: v for k, v in stale.items() if k not in ("_cached_at", "_cache_source")}
            data["cache"] = stale.get("_cache_source", "local")
            memo[key] = (time.time(), data)
            return data
        try:
            videos, fol, warn = fetch_ig(handle) if platform == "instagram" else fetch_yt(platform, handle)
            data = {"videos": videos, "followers": fol, "warnings": warn, "cache": "fresh"}
            _write_cache(platform, handle, data)
            memo[key] = (time.time(), data)
            return data
        except Exception as exc:
            if stale and stale.get("videos"):
                data = {k: v for k, v in stale.items() if k not in ("_cached_at", "_cache_source")}
                data.update({"cache": "stale", "warnings": list(stale.get("warnings") or []) +
                        ["Päivitys epäonnistui; näytetään välimuistissa olevat videot. " + explain(exc)]})
                memo[key] = (time.time(), data)
                return data
            raise
