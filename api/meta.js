// /api/meta?url=…  → yhden videon tiedot linkistä (YouTube, TikTok, Instagram). TikTok/Instagram: paras yritys.
const UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36";
const day = t => new Date(t).toLocaleDateString("sv", { timeZone: "Europe/Helsinki" });
const page = async (url, ms = 9000) => { const r = await fetch(url, { headers: { "user-agent": UA, "accept-language": "en-US,en;q=0.9" }, redirect: "follow", signal: AbortSignal.timeout(ms) }); return { html: await r.text(), url: r.url, ok: r.ok }; };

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

const tkId = s => (/(?:video|photo)\/(\d{15,})/.exec(s || "") || [])[1];
const tkDate = id => { try { return day(Number(BigInt(id) >> 32n) * 1000); } catch (e) { return null; } }; // TikTok-tunnuksen alkuosa on julkaisuaika
const getJson = async (url) => { try { const r = await fetch(url, { headers: { "user-agent": UA }, signal: AbortSignal.timeout(8000) }); return r.ok ? await r.json() : null; } catch (e) { return null; } };

async function tiktok(u) {
  let p = { html: "", url: u.href };
  try { p = await page(u.href, 4500); } catch (e) { /* jatketaan muilla lähteillä */ }
  const id = tkId(p.url) || tkId(u.href);
  const d = { platform: "tiktok", id: id || null, title: "", thumb: null, views: null, date: null, duration: null, author: null };
  const fill = (o) => { for (const k in o) if (d[k] == null || d[k] === "") d[k] = o[k]; };
  try { // 1) TikTokin oma sivudata
    const raw = /<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)<\/script>/s.exec(p.html)?.[1];
    const s = JSON.parse(raw).__DEFAULT_SCOPE__["webapp.video-detail"].itemInfo.itemStruct;
    fill({ id: s.id, title: s.desc, thumb: s.video?.cover, views: s.stats?.playCount, date: s.createTime ? day(s.createTime * 1000) : null, duration: s.video?.duration, author: s.author?.uniqueId });
  } catch (e) { /* TikTok esti */ }
  const pick = (t) => fill({ title: t.title, thumb: t.cover, views: t.play_count, date: t.create_time ? day(t.create_time * 1000) : null, duration: t.duration, author: t.author?.unique_id });
  let why = "";
  if (d.views == null && d.id) { // 2) varalähde (tikwm: max 1 haku/s, joten odotetaan ja yritetään uudelleen)
    const canon = d.author ? `https://www.tiktok.com/@${d.author}/video/${d.id}` : null;
    const urls = [...new Set([canon, u.href, p.url].filter(Boolean))].slice(0, 2);
    let t = null;
    for (const x of urls) {
      for (let k = 0; k < 4 && !t; k++) {
        const j = await getJson("https://www.tikwm.com/api/?hd=0&url=" + encodeURIComponent(x));
        if (j?.code === 0 && j.data?.play_count != null) t = j.data;
        else if (!j) { why = "tikwm ei vastannut"; await new Promise(r => setTimeout(r, 900)); }
        else { why = "tikwm: " + (j.msg || "tuntematon virhe"); if (/limit|second|frequen|busy/i.test(j.msg || "")) await new Promise(r => setTimeout(r, 1300 + Math.random() * 700)); else break; }
      }
      if (t) break;
    }
    if (t) pick(t);
  }
  if (d.views == null && d.id) { // 2b) TikTokin oma item-rajapinta (toimii joskus kun sivu ei toimi)
    const j = await getJson("https://www.tiktok.com/api/item/detail/?itemId=" + d.id);
    const s2 = j?.itemInfo?.itemStruct;
    if (s2?.stats?.playCount != null) fill({ title: s2.desc, thumb: s2.video?.cover, views: s2.stats.playCount, date: s2.createTime ? day(s2.createTime * 1000) : null, duration: s2.video?.duration, author: s2.author?.uniqueId });
  }
  if (!d.title || !d.thumb || !d.author) { // 3) oEmbed: otsikko, kuva, tekijä
    const o = await getJson("https://www.tiktok.com/oembed?url=" + encodeURIComponent(p.url));
    if (o) fill({ title: o.title, thumb: o.thumbnail_url, author: o.author_unique_id || (o.author_url || "").split("@")[1] });
  }
  if (!d.id) throw Object.assign(new Error("TikTok-linkistä ei löytynyt videon tunnusta. Käytä koko videolinkkiä."), { code: 400 });
  fill({ date: tkDate(d.id) }); // 4) päivä tunnuksesta, toimii aina
  d.url = d.author ? `https://www.tiktok.com/@${d.author}/video/${d.id}` : p.url;
  if (d.views == null) { d.partial = true; d.note = "TikTok ei antanut katseluja" + (why ? " (" + why + ")" : "") + ". Kirjoita ne käsin, niin video tulee mukaan laskuun."; }
  return d;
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
  const send = (code, o) => { res.setHeader("Cache-Control", code === 200 && !o.partial ? "s-maxage=60" : "no-store"); res.status(code).json(o); };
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
