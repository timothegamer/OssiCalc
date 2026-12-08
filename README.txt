OSSICALC – VERCEL-VALMIS PAKETTI

SISÄLTÖ
- index.html: OssiCalcin selainkäyttöliittymä
- ossicalc.html: sama sivu paikalliseen ajoon
- api/: Vercelin API-reitit
- ossicalc_backend.py: yhteinen videohaku ja välimuisti
- server.py: paikallinen palvelin
- requirements.txt, .python-version ja vercel.json

VERCEL-KÄYTTÖÖNOTTO
1. Pura ZIP ja korvaa GitHub-repositorion vanhat tiedostot kaikilla tämän paketin tiedostoilla.
2. Vercelissä Root Directory = projektin juuri ja Framework Preset = Other.
3. Luo Google Cloudissa API-avain ja ota projektille käyttöön YouTube Data API v3. Lisää Vercelin Environment Variables -kohtaan YOUTUBE_API_KEY. Rajoita avain käyttämään vain YouTube Data API v3:a.
4. Lisää projektiin Upstash Redis Vercel Marketplace -integraatiosta (Storage/Redis → Connect Project).
5. Tarkista, että Vercelin Environment Variables -kohdassa ovat käytössä joko
   UPSTASH_REDIS_REST_URL ja UPSTASH_REDIS_REST_TOKEN
   tai KV_REST_API_URL ja KV_REST_API_TOKEN.
6. Tee uusi Deploy.

VÄLIMUISTI
- Redis-välimuisti säilyttää tilin videotiedot 7 päivää ja tavallinen tuore välimuisti kestää 30 minuuttia.
- Jos YouTube ei vastaa, OssiCalc näyttää viimeksi tallennetut videot eikä tyhjennä näkymää.
- Ilman Redis-yhteyttä käytössä on vain prosessin muisti ja Vercelin /tmp-varavälimuisti. /tmp ei säily kylmäkäynnistysten välillä, joten pysyvää Vercel-välimuistia varten Redis-integraatio on tarpeen.
- Selaimen videotiedot tallentuvat lisäksi localStorageen. Käytä Videot → Vie JSON varmuuskopiointiin.

PAIKALLINEN KÄYTTÖ
1. Asenna Python 3.12.
2. Aja: pip install -r requirements.txt
3. Käynnistä: python server.py
4. Avaa: http://127.0.0.1:8000

MITÄ ON KORJATTU
- Tiliasetusten popupin painikkeet toimivat myös popupin sisällä.
- Kun YOUTUBE_API_KEY on asetettu, YouTube-videot haetaan virallisesta YouTube Data API v3:sta erissä (kanava, uploads-lista ja videoiden tiedot). yt-dlp toimii varareittinä.
- YouTube-pikkukuvalle on i.ytimg.com-varakuvaosoite ja selaimessa toinen latausyritys.
- Videot yhdistetään olemassa oleviin riveihin, jotta päivitys ei lisää samoja videoita uudelleen.
- Hakupyynnöillä on aikakatkaisu ja virheviestit kertovat, jos yhteys tai haku epäonnistuu.
- Vercel-funktiolle on annettu enintään 60 sekunnin suoritusaika.
- Käyttöliittymän värejä, fontteja ja pintoja on rauhoitettu; ulkoinen Google Fonts -riippuvuus poistettu.

HUOMIO
YouTube Data API -avain on suositeltu luotettavaa YouTube-hakua varten. Ilman avainta OssiCalc käyttää yt-dlp-varareittiä, jonka YouTube voi estää tai rajoittaa datakeskusten IP-osoitteista. Välimuisti näyttää viimeksi tallennetut videot myös silloin, kun uusi haku epäonnistuu.
