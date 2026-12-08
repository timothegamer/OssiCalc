OSSICALC – VERCEL-VALMIS PAKETTI

Sisältö
- index.html: uusi OssiCalc-käyttöliittymä Verceliin
- ossicalc.html: sama käyttöliittymä paikallisen server.py-palvelimen käyttöön
- api/: Vercelin /api/ping ja /api/videos -funktiot
- ossicalc_backend.py: videohakujen taustakoodi (thumbnail-tuki mukana)
- server.py: paikallinen kehityspalvelin (thumbnail-tuki mukana)
- requirements.txt, .python-version ja vercel.json

Käyttö Vercelissä
1. Pura ZIP.
2. Lataa kaikki puretun kansion tiedostot GitHub-repositorion juureen.
3. Tuo repositorio Verceliin. Framework Preset: Other, Root Directory: projektin juuri.
4. Deploy.
5. Aseta Vercelin Environment Variables -kohtaan Instagramia varten IG_USERNAME ja IG_SESSIONID.

Käyttö paikallisesti
1. Asenna riippuvuudet: pip install -r requirements.txt
2. Käynnistä: python server.py
3. Avaa http://127.0.0.1:8000

Muutokset tässä versiossa
- Tumma, somehallintapaneelista inspiraationsa saanut ulkoasu. Tuotteen nimi on OssiCalc.
- Sometilien valinta avautuu popup-ikkunassa, ei erillisenä sivuna.
- Videolistalla näytetään pikkukuvat. YouTube-kuvat muodostetaan video-ID:stä; backend palauttaa lisäksi alustan thumbnail-URL:n silloin kun se on saatavilla.
- Selkeämmät synkronoinnin tilaviestit ja käyttäjäystävällisemmät virheilmoitukset.
- Korjattu tilien popupin ja tietojen tyhjennyksen näkymälogiikka.
- Vanha CPM-, payout-, referral-, credit-, tuonti- ja vientilogiikka säilytetty.

Huomioitavaa
- Sometilien ja videoiden tiedot tallentuvat selaimen localStorageen. Tiedot ovat selainkohtaisia; käytä Videot → Vie JSON varmuuskopiointiin.
- Vercelin /tmp-välimuisti on väliaikainen. Se ei ole pysyvä tietokanta.
- Suurten tilien ensimmäinen haku voi kestää pitkään ja ylittää serverless-funktion aikarajan. Jos näin käy, videohaku kannattaa siirtää aina päällä olevalle taustapalvelimelle (esim. Render/Railway).
- YouTube-thumbnailin haku käyttää YouTuben i.ytimg.com-kuvapalvelua. TikTokin ja Instagramin pikkukuvat näkyvät, kun hakupalvelu palauttaa thumbnail-URL:n.


Korjaus: Vercelissä välimuisti kirjoitetaan vain /tmp/ossicalc-cache.json-tiedostoon. Välimuistin tallennuksen epäonnistuminen ei estä videohakua. Paikallinen cache.json pysyy käytössä paikallisessa ajossa.
