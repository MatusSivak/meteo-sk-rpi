# Filmy, seriály a meranie internetu

## Aktualizácia na Raspberry Pi

V priečinku projektu si najprv ulož prípadné vlastné zmeny. Potom spusti nasledujúce príkazy.

```bash
git fetch origin
git switch tuya-internet
git pull --ff-only origin tuya-internet
sudo systemctl restart meteo-sk.service
```

Ak si predtým inštaloval službu s virtuálnym prostredím pre termostaty, pred reštartom znovu spusti `bash install.sh`. Inštalátor nastaví systémový Python a zachová existujúci súbor `config.json`. Staré nastavenia termostatov sa ignorujú. Lokálne údaje ani kľúče sa nemažú.

## Filmy a seriály

V menu otvor dlaždicu **Filmy a seriály** vpravo dole. Kategóriu vyber hore, tlačidlom vpravo hore prepínaj strany po piatich tituloch. **Obnoviť** alebo dlhé podržanie spustí nové načítanie.

Panel číta [Top 100 videí za 48 hodín](https://piratebay.party/top/48h200). Zdroj zoraďuje položky pridané počas posledných 48 hodín. Presné počty stiahnutí neuvádza. Poradie ostáva zachované v každej kategórii. Program vyberá najviac desať rôznych titulov. Viac vydaní filmu s rovnakým názvom a rokom spojí. Pri seriáli zobrazí najvyššie umiestnenú epizódu. Rozpoznávanie názvu, roka a epizódy vychádza z textu na stránke, preto sa pri neobvyklých názvoch môže pomýliť.

Po spustení sa každých 30 minút načíta iba HTML tabuľka rebríčka. Aplikácia nespúšťa skripty stránky, neotvára odkazy na súbory a nesťahuje videá. Pri výpadku označí posledné výsledky, skúsi obnovu po piatich minútach a po dvoch hodinách staré údaje skryje. Zdroj môže byť v niektorých sieťach nedostupný.

Voliteľná sekcia `media` v `config.json` umožňuje vypnúť načítanie pomocou `enabled: false`. Prípadná alternatívna adresa musí mať rovnakú štruktúru HTML a cestu `/top/48h200`.

```json
{
  "media": {
    "enabled": true,
    "base_url": "https://piratebay.party"
  }
}
```

Offline ukážky všetkých obrazoviek vytvoríš príkazom `python3 main.py --render-demo preview_shots`. Testy spustíš cez `python3 -m unittest discover -s tests`.

## Internet

Východiskové nastavenie platí aj pre starší `config.json`. Na obmedzenom pripojení ho zmeň pred spustením. Hodnota `enabled` nastavená na `false` meranie vypne.

```json
{
  "internet": {
    "enabled": true,
    "interval_minutes": 10,
    "size_mib": 16
  }
}
```

- Interval môže byť 1 až 1440 celých minút a objem dát 1 až 64 celých MiB. Pri 16 MiB každých 10 minút je to 144 testov, 2,25 GiB denne a 67,5 GiB za 30 dní plus sieťová réžia. Manuálne merania spotrebujú ďalšie dáta.
- **Zmerať** spustí test hneď a posunie nasledujúce automatické meranie. Tlačidlom v dolnej lište prepínaš poslednú 1 hodinu, 6 hodín a 24 hodín. Výsledky sa ukladajú na 7 dní v súbore `.internet.sqlite3` vedľa lokálnej cache. Červená značka označuje neúspešný test. Priemer zahŕňa iba úspešné merania.
- Meria sa prenos jedného úseku súboru cez HTTPS zo servera `fsn1-speed.hetzner.com` na Raspberry Pi. **Prvé dáta** udávajú čas od začatia požiadavky po prvý bajt vrátane spojenia a TLS. Výsledok ovplyvňuje Wi-Fi, sieťová karta Pi, zaťaženie aj trasa k serveru. Meranie nepokrýva upload ani ICMP ping. Ak server nevráti požadovaný rozsah, panel test ukončí.
