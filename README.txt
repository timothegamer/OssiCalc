OSSICALC – VERCEL-VALMIS RAKENNE

1. Pura ZIP kokonaan omaan kansioon.
2. Tuo KAIKKI kansion tiedostot GitHub-repositorioon (projektin juureen), tai lataa kansio Verceliin GitHubin kautta.
3. Vercelissä Framework Preset: Other. Root Directory: projektin juuri.
4. Deploy.
5. Avaa sivusto. Käyttöliittymä ja /api/ping sekä /api/videos ovat samassa domainissa.

TIEDOSTORAKENNE
- index.html: alkuperäinen käyttöliittymä (ei muutettu)
- api/videos.py: Vercel Function videohakua varten
- api/ping.py: Vercel Function yhteystestiä varten
- ossicalc_backend.py: YouTube/TikTok/Instagram-hakulogiikka
- requirements.txt: Python-riippuvuudet
- .python-version: Vercelin Python 3.14
- vercel.json: Vercelin asetukset

HUOMIOITA
- Vercel ei käynnistä vanhaa server.py-tiedostoa serve_forever()-palvelimena. API-reitit ovat nyt api/-kansion funktioita.
- Vercelin ympäristömuuttujat asetetaan Project Settings > Environment Variables -kohdassa.
  Instagramia varten aseta IG_USERNAME ja IG_SESSIONID. YouTube/TikTok-cookiet voi
  tarvittaessa asettaa COOKIES_FILE-muuttujalla, mutta cookie-tiedoston täytyy myös
  olla mukana deploymentissa ja polun täytyy vastata tiedoston sijaintia.
- Paikallinen cache.json ei ole Vercelissä pysyvä. Funktio käyttää siellä /tmp-kansiota,
  joka on vain väliaikainen ja voi tyhjentyä instanssin vaihtuessa. Selain tallentaa
  edelleen käyttöliittymän tiedot localStorageen kuten ennenkin.
- Vercelin funktioilla on suoritusaikarajat. Suurten tilien ensimmäinen haku voi
  kestää liian kauan, koska yt-dlp hakee jokaisen videon tarkat tiedot. Jos haku
  aikakatkaistaan, kannattaa siirtää tämä taustahaku jatkuvasti käynnissä olevaan
  palveluun (esim. Render/Railway) tai tehdä erillinen jonopohjainen haku.

Paikallista käyttöä varten alkuperäinen server.py voi edelleen olla käytössä.
