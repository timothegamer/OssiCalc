// /api/youtube?handle=jofa1  → kanavan videot (16.9. alkaen), katselut, pikkukuvat, tilaajat
const CUTOFF = "2026-09-16";
const day = t => new Date(t).toLocaleDateString("sv", { timeZone: "Europe/Helsinki" });
const secs = d => { const m = /PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?/.exec(d || ""); return m ? (+m[1] || 0) * 3600 + (+m[2] || 0) * 60 + (+m[3] || 0) : null; };

async function yt(path, key) {
  const r = await fetch(`https://www.googleapis.com/youtube/v3/${path}&key=${key}`);
  const d = await r.json().catch(() => ({}));
  if (!r.ok) {
    const why = d?.error?.errors?.[0]?.reason;
    throw new Error(why === "quotaExceeded" ? "YouTuben päiväkiintiö on täynnä. Yritä huomenna uudelleen."
      : why === "keyInvalid" ? "YouTube API -avain on virheellinen. Tarkista YOUTUBE_API_KEY Vercelissä."
      : "YouTube-haku epäonnistui: " + (d?.error?.message || r.status));
  }
  return d;
}

module.exports = async (req, res) => {
  const send = (code, obj) => {
    res.setHeader("Cache-Control", code === 200 ? "s-maxage=900, stale-while-revalidate=3600" : "no-store");
    res.status(code).json(obj);
  };
  const key = process.env.YOUTUBE_API_KEY;
  const handle = String(req.query.handle || "").replace(/^@/, "");
  if (!key) return send(500, { error: "YOUTUBE_API_KEY puuttuu. Lisää se Vercelissä: Settings → Environment Variables, ja julkaise sivusto uudelleen." });
  if (!/^[A-Za-z0-9._-]{1,60}$/.test(handle)) return send(400, { error: "Virheellinen YouTube-käyttäjänimi." });
  try {
    const ch = await yt(`channels?part=snippet,statistics,contentDetails&forHandle=${encodeURIComponent("@" + handle)}`, key);
    const c = ch.items?.[0];
    if (!c) return send(404, { error: `YouTube-kanavaa @${handle} ei löytynyt. Tarkista käyttäjänimi.` });
    const ids = []; let page = "";
    for (let i = 0; i < 4; i++) {
      const p = await yt(`playlistItems?part=contentDetails&maxResults=50&playlistId=${c.contentDetails.relatedPlaylists.uploads}${page ? "&pageToken=" + page : ""}`, key);
      let old = false;
      for (const it of p.items || []) {
        if (day(it.contentDetails.videoPublishedAt) < CUTOFF) old = true; else ids.push(it.contentDetails.videoId);
      }
      page = p.nextPageToken;
      if (old || !page) break;
    }
    const videos = [];
    for (let i = 0; i < ids.length; i += 50) {
      const v = await yt(`videos?part=snippet,statistics,contentDetails&id=${ids.slice(i, i + 50).join(",")}`, key);
      for (const x of v.items || []) videos.push({
        id: x.id, platform: "youtube", date: day(x.snippet.publishedAt), views: +x.statistics?.viewCount || 0,
        title: x.snippet.title, url: "https://www.youtube.com/watch?v=" + x.id,
        thumb: (x.snippet.thumbnails.medium || x.snippet.thumbnails.default || {}).url, duration: secs(x.contentDetails.duration),
      });
    }
    send(200, { channel: { title: c.snippet.title, thumb: c.snippet.thumbnails?.default?.url },
      followers: c.statistics.hiddenSubscriberCount ? null : +c.statistics.subscriberCount, videos });
  } catch (e) { send(502, { error: e.message }); }
};
