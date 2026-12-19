"""OssiCalc Discord-sync: lukee kaksi kanavaa omalla Discord-tililläsi ja tarjoaa viestit OssiCalcille.

HUOM: käyttäjätilin automatisointi (self-bot) rikkoo Discordin käyttöehtoja ja voi johtaa tilin estoon.
Käytät tätä omalla vastuullasi. Skripti vain LUKEE viestejä, hakee harvoin (oletus 5 min) eikä lähetä mitään.

Käyttö:
  1. Aseta ympäristömuuttuja DISCORD_TOKEN (tai .env-tiedosto, jossa DISCORD_TOKEN=...). Älä jaa tai commitoi tokenia.
  2. python discord_sync.py
  3. Pidä skripti käynnissä. OssiCalc hakee viestit osoitteesta http://127.0.0.1:8765/discord.json
     ja tuo ne automaattisesti (Creditit-sivun Discord-seuranta, kun Discord-nimi on tallennettu).

Valinnaiset asetukset (ympäristömuuttujat):
  SUBMISSION_CHANNEL (oletus 1555138430957260870), CREDIT_CHANNEL (oletus 1549042752979861554),
  POLL_SECONDS (oletus 300, vähintään 60), HISTORY (kuinka monta vanhaa viestiä haetaan ensimmäisellä kerralla, oletus 3000),
  PORT (oletus 8765), ALLOW_ORIGIN (oletus *; aseta omaan OssiCalc-osoitteeseesi, esim. https://ossicalc.vercel.app)
"""
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

HERE = Path(__file__).parent
STATE = HERE / "discord_sync_data.json"  # älä commitoi GitHubiin
TOKEN = os.getenv("DISCORD_TOKEN", "").strip()
CHANNELS = [os.getenv("SUBMISSION_CHANNEL", "1555138430957260870"), os.getenv("CREDIT_CHANNEL", "1549042752979861554")]
POLL = max(60, int(os.getenv("POLL_SECONDS", "300")))
HISTORY = int(os.getenv("HISTORY", "3000"))
PORT = int(os.getenv("PORT", "8765"))
ORIGIN = os.getenv("ALLOW_ORIGIN", "*")
KEEP = 20000  # montako viestiä säilytetään enintään

lock = threading.Lock()
state = {"messages": {}, "newest": {}}


class AuthError(Exception):
    pass


def load():
    if STATE.exists():
        try:
            d = json.loads(STATE.read_text(encoding="utf-8"))
            state["messages"] = {m["id"]: m for m in d.get("messages", [])}
            state["newest"] = d.get("newest", {})
        except Exception as e:
            print("Tilatiedoston luku epäonnistui, aloitetaan alusta:", e)


def save():
    msgs = sorted(state["messages"].values(), key=lambda m: int(m["id"]))[-KEEP:]
    state["messages"] = {m["id"]: m for m in msgs}
    STATE.write_text(json.dumps({"messages": msgs, "newest": state["newest"]}, ensure_ascii=False), encoding="utf-8")


def api(path):
    req = urllib.request.Request("https://discord.com/api/v10" + path, headers={"Authorization": TOKEN, "User-Agent": "OssiCalc-sync/1.0"})
    for _ in range(5):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 429:
                wait = 5.0
                try:
                    wait = float(json.loads(e.read().decode("utf-8")).get("retry_after", 5))
                except Exception:
                    pass
                print(f"Rate limit, odotetaan {wait:.1f} s")
                time.sleep(wait + 0.5)
                continue
            if e.code == 401:
                raise AuthError("Discord hylkäsi tokenin (401). Tarkista DISCORD_TOKEN.")
            if e.code in (403, 404):
                raise AuthError(f"Ei pääsyä kanavaan (HTTP {e.code}): {path.split('/')[2]}")
            raise
    raise RuntimeError("Liikaa rate limit -yrityksiä")


def slim(m, chan):
    return {"id": m["id"], "channel_id": chan, "timestamp": m.get("timestamp", ""), "content": m.get("content", ""),
            "embeds": [{k: e.get(k) for k in ("title", "description", "fields", "footer", "author") if e.get(k)} for e in m.get("embeds", [])]}


def sync_channel(chan):
    new = 0
    newest = state["newest"].get(chan)
    if newest:  # jatketaan edellisestä kohdasta eteenpäin
        after = newest
        while True:
            batch = api(f"/channels/{chan}/messages?limit=100&after={after}")
            if not batch:
                break
            for m in batch:
                if m["id"] not in state["messages"]:
                    state["messages"][m["id"]] = slim(m, chan)
                    new += 1
            after = max(int(m["id"]) for m in batch)
            after = str(after)
            state["newest"][chan] = after
            time.sleep(1)
    else:  # ensimmäinen haku: kävellään taaksepäin HISTORY-viestin verran
        before, got = None, 0
        while got < HISTORY:
            batch = api(f"/channels/{chan}/messages?limit=100" + (f"&before={before}" if before else ""))
            if not batch:
                break
            for m in batch:
                state["messages"][m["id"]] = slim(m, chan)
                new += 1
            got += len(batch)
            before = str(min(int(m["id"]) for m in batch))
            cur = state["newest"].get(chan)
            top = str(max(int(m["id"]) for m in batch))
            if not cur or int(top) > int(cur):
                state["newest"][chan] = top
            time.sleep(1)
    return new


def poll_loop():
    while True:
        try:
            with lock:
                total = sum(sync_channel(c) for c in CHANNELS)
                save()
            print(time.strftime("%H:%M:%S"), f"synkattu, {total} uutta viestiä (yhteensä {len(state['messages'])})")
        except AuthError as e:
            print("VIRHE:", e)
            os._exit(1)
        except Exception as e:
            print("Synkkaus epäonnistui, yritetään myöhemmin:", repr(e))
        time.sleep(POLL)


class Handler(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", ORIGIN)
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Private-Network", "true")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        if self.path.split("?")[0] != "/discord.json":
            self.send_response(404)
            self._cors()
            self.end_headers()
            return
        with lock:
            body = json.dumps({"messages": sorted(state["messages"].values(), key=lambda m: int(m["id"]))}, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self._cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    if not TOKEN:
        sys.exit("DISCORD_TOKEN puuttuu. Aseta se ympäristömuuttujaan tai .env-tiedostoon.")
    load()
    threading.Thread(target=poll_loop, daemon=True).start()
    print(f"Discord-sync käynnissä: http://127.0.0.1:{PORT}/discord.json  (Ctrl+C lopettaa)")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
