// /api/tiktok?handle=nimi  → tilin videot (16.9. alkaen), katselut, pikkukuvat. Yksi tikwm-haku/sivu, ei per-video-hakuja.
const CUTOFF = "2026-09-16";
const UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36";
const day = t => new Date(t).toLocaleDateString("sv", { timeZone: "Europe/Helsinki" });
const sleep = ms => new Promise(r => setTimeout(r, ms));

async function tikwm(handle, cursor) {
  const url = `https://www.tikwm.com/api/user/posts?unique_id=${encodeURIComponent(handle)}&count=30&cursor=${cursor}`;
  let why = "";
  for (let k = 0; k < 4; k++) {
    try {
      const r = await fetch(url, { headers: { "user-agent": UA }, signal: AbortSignal.timeout(12000) });
      const j = await r.json();
      if (j?.code === 0 && j.data) return j.data;
      why = j?.msg || "tuntematon virhe";
      if (/limit|second|frequen|busy/i.test(why)) { await sleep(1300 + Math.random() * 700); continue; }
      break;
    } catch (e) { why = "tikwm ei vastannut"; await sleep(900); }
  }
  throw new Error("TikTok: " + why);
}

module.exports = async (req, res) => {
  const send = (code, obj) => { res.setHeader("Cache-Control", code === 200 ? "s-maxage=60" : "no-store"); res.status(code).json(obj); };
  const handle = String(req.query.handle || "").replace(/^@/, "");
  if (!/^[A-Za-z0-9._-]{1,60}$/.test(handle)) return send(400, { error: "Virheellinen TikTok-käyttäjänimi." });
  try {
    const videos = []; let cursor = 0;
    for (let i = 0; i < 4; i++) {
      if (i) await sleep(1100); // tikwm: max 1 haku/s
      const d = await tikwm(handle, cursor);
      let old = 0;
      for (const v of d.videos || []) {
        const date = v.create_time ? day(v.create_time * 1000) : null;
        if (!date) continue;
        if (date < CUTOFF) { old++; continue; }
        videos.push({ id: String(v.video_id || v.id), platform: "tiktok", date, views: +v.play_count || 0, title: v.title || "",
          url: `https://www.tiktok.com/@${v.author?.unique_id || handle}/video/${v.video_id || v.id}`, thumb: v.cover || null, duration: v.duration ?? null });
      }
      if (!d.hasMore || old >= 3 || !(d.videos || []).length) break;
      cursor = d.cursor;
    }
    send(200, { videos });
  } catch (e) { send(502, { error: e.message }); }
};
