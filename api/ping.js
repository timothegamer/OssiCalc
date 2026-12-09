// /api/ping → kertoo, ovatko palvelinfunktiot ja YouTube-avain kunnossa
module.exports = (req, res) => {
  res.setHeader("Cache-Control", "no-store");
  res.status(200).json({ ok: true, youtubeKey: !!process.env.YOUTUBE_API_KEY });
};
