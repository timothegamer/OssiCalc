// /api/meta?url=…  → yhden videon tiedot linkistä (YouTube, TikTok, Instagram). TikTok/Instagram: paras yritys.
const UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36";
const day = t => new Date(t).toLocaleDateString("sv", { timeZone: "Europe/Helsinki" });
const page = async (url) => { const r = await fetch(url, { headers: { "user-agent": UA, "accept-language": "en-US,en;q=0.9" }, redirect: "follow" }); return { html: await r.text(), url: r.url, ok: r.ok }; };

async function youtube(u) {
  const key = process.env.YOUTUBE_API_KEY;
  if (!key) throw Object.assign(new Error("YOUTUBE_API_KEY puuttuu Vercelin asetuksista."), { code: 500 });
  const id = u.hostname.includes("youtu.be") ? u.pathname.slice(1) : u.searchParams.get("v") || (u.pathname.match(/\/(?:shorts|live)\/([\w-]{11})/) || [])[1];
  if (!/^[\w-]{11}$/.test(id || "")) throw Object.assign(new Error("YouTube-linkistä ei löytynyt videon tunnusta."), { code: 400 });
  const r = await fetch(`https://www.googleapis.com/youtube/v3/videos?part=snippet,statistics,contentDetails&id=${id}&key=${key}`);
  const x = (await r.json()).items?.[0];
  if (!x) throw Object.assign(new Error("Videota ei löytynyt (poistettu tai yksityinen?)."), { code: 404 });
  const m = /PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?/.exec(x.contentDetails.duration || "");
  return { platform: "youtube", id, title: x.snippet.title, thumb: (x.snippet.thumbnails.medium || {}).url, views: +x.statistics.viewCount || 0,
    date: day(x.snippet.publishedAt), duration: m ? (+m[1] || 0) * 3600 + (+m[2] || 0) * 60 + (+m[3] || 0) : null, url: "https://www.youtube.com/watch?v=" + id };
}

async function tiktok(u) {
  const p = await page(u.href);
  const raw = /<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)<\/script>/s.exec(p.html)?.[1];
  try {
    const s = JSON.parse(raw).__DEFAULT_SCOPE__["webapp.video-detail"].itemInfo.itemStruct;
    return { platform: "tiktok", id: s.id, title: s.desc, thumb: s.video?.cover, views: s.stats?.playCount ?? null,
      date: s.createTime ? day(s.createTime * 1000) : null, duration: s.video?.duration ?? null,
      url: `https://www.tiktok.com/@${s.author?.uniqueId}/video/${s.id}` };
  } catch (e) { /* varasuunnitelma: oEmbed (ei katseluja) */ }
  const o = await fetch("https://www.tiktok.com/oembed?url=" + encodeURIComponent(p.url)).then(r => r.ok ? r.json() : null).catch(() => null);
  const id = /video\/(\d+)/.exec(p.url)?.[1];
  if (!o && !id) throw Object.assign(new Error("TikTok esti tietojen haun. Syötä katselut ja päivä käsin."), { code: 422 });
  return { platform: "tiktok", id: id || p.url, title: o?.title || "", thumb: o?.thumbnail_url, views: null, date: null, duration: null, url: p.url, partial: true,
    note: "TikTok antoi vain otsikon ja kuvan – syötä katselut ja julkaisupäivä käsin." };
}

async function instagram(u) {
  const sc = /\/(?:reels?|p|tv)\/([\w-]+)/.exec(u.pathname)?.[1];
  if (!sc) throw Object.assign(new Error("Instagram-linkistä ei löytynyt videon tunnusta."), { code: 400 });
  const { html } = await page(`https://www.instagram.com/reel/${sc}/`);
  const og = n => new RegExp(`<meta property="og:${n}" content="([^"]*)"`).exec(html)?.[1]?.replace(/&amp;/g, "&").replace(/&quot;/g, '"');
  const views = /"(?:video_play_count|play_count|video_view_count)":(\d+)/.exec(html)?.[1];
  const ts = /"taken_at(?:_timestamp)?":(\d{9,})/.exec(html)?.[1];
  if (!og("image") && !views) throw Object.assign(new Error("Instagram esti tietojen haun (vaatii kirjautumisen). Syötä katselut ja päivä käsin."), { code: 422 });
  return { platform: "instagram", id: sc, title: og("title") || "", thumb: og("image"), views: views ? +views : null, date: ts ? day(+ts * 1000) : null,
    duration: null, url: `https://www.instagram.com/reel/${sc}/`, partial: !views || !ts,
    note: !views || !ts ? "Instagram ei antanut kaikkia tietoja – täydennä katselut ja päivä käsin." : undefined };
}

module.exports = async (req, res) => {
  const send = (code, o) => { res.setHeader("Cache-Control", code === 200 ? "s-maxage=300" : "no-store"); res.status(code).json(o); };
  let u;
  try { u = new URL(String(req.query.url || "")); } catch (e) { return send(400, { error: "Linkki ei näytä oikealta osoitteelta." }); }
  const h = u.hostname.replace(/^(www|m)\./, "");
  try {
    if (u.protocol !== "https:" && u.protocol !== "http:") throw Object.assign(new Error("Linkin pitää alkaa https://"), { code: 400 });
    if (h === "youtube.com" || h === "youtu.be") return send(200, await youtube(u));
    if (h === "tiktok.com" || h.endsWith(".tiktok.com")) return send(200, await tiktok(u));
    if (h === "instagram.com") return send(200, await instagram(u));
    send(400, { error: "Tuettuja ovat YouTube-, TikTok- ja Instagram-linkit." });
  } catch (e) { send(e.code || 502, { error: e.message || "Haku epäonnistui." }); }
};
