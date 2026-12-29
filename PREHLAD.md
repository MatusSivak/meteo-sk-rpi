# Meteo SK pre Raspberry Pi

## Aktualizácia

V priečinku projektu si ulož vlastné úpravy sledovaných súborov. Na Raspberry Pi OS Bookworm alebo novšom spusti príkazy ako používateľ, pod ktorým beží služba.

```bash
git fetch origin
git switch tuya-internet
git pull --ff-only origin tuya-internet
bash install.sh
sudo systemctl restart meteo-sk.service
```

Inštalátor zachová existujúci `config.json` a kalibráciu dotyku. Pre výpočty dráh nainštaluje PyEphem do `.venv` a nastaví službu na používanie tohto prostredia. Pri aktualizácii zo ZIP súboru v priečinku projektu stačia posledné dva príkazy. Staré nastavenia termostatov sa ignorujú.

**Pred prvým spustením na dátovo obmedzenom pripojení** skontroluj časť Internet. Predvolené testy prenesú približne 2,53 GiB denne aj pri staršom nastavení.

## Správa z mobilu

Správa je voliteľná. Na Raspberry Pi si nastav vlastné heslo s dĺžkou 12 až 256 znakov.

```bash
.venv/bin/python main.py --setup-admin
sudo systemctl restart meteo-sk.service
```

1. Pripoj mobil k rovnakej domácej sieti a otvor vypísanú HTTPS adresu. Predvolený port je 8080. Certifikát je podpísaný lokálne. Pred zadaním hesla skontroluj, že jeho odtlačok SHA-256 sa zhoduje s výpisom na Pi.
2. V **Prehľade** uvidíš aktuálny obraz každých päť sekúnd aj dostupnosť údajov služieb. Snímka môže obsahovať súkromné údaje kalendára alebo obraz kamery. Správa prijíma iba lokálne a súkromné IPv4 adresy. Port nesprístupňuj cez internet ani cez verejnú proxy.
3. V **Menu** vyber viditeľné obrazovky, ich poradie a úvodnú obrazovku. Prvých dvanásť je na prvej strane. Na Pi prepni stranu potiahnutím do boku alebo ťuknutím na číslo strany. Automatické striedanie vynecháva kamery. Skrytie dlaždice ponechá službu na pozadí aktívnu.
4. V **Nastaveniach** zmeníš jas, nočné stlmenie, čas striedania, intervaly počasia, rebríčka a testov siete. Prázdne polia kľúčov zachovajú pôvodnú hodnotu. Na odstránenie kľúča ho vymaž priamo v `config.json`.
5. Stlač **Uložiť** a potom **Reštartovať aplikáciu**. Zmeny sa použijú po reštarte. Prihlásenie platí najviac hodinu.

Heslo zmeníš opakovaním nastavenia. Vygeneruje sa aj nový certifikát s platnosťou rok. Súbory v `.meteo-admin/` a `config.json` patria iba používateľovi služby. API kľúče sú v lokálnom konfiguračnom súbore uložené v otvorenom tvare. Správu vypneš nastavením `admin.enabled` na `false` a reštartom služby.

## Filmy a seriály

Rebríček číta poradie [videí pridaných za 48 hodín](https://piratebay.party/top/48h200). Zdroj neuvádza presné počty stiahnutí. Panel ponechá najviac desať rôznych titulov v každej kategórii. Názvy a epizódy rozpoznáva z textu, pri podobných názvoch sa môže pomýliť. Aplikácia číta iba HTML tabuľku, videá nesťahuje. Predvolená obnova je každých 30 minút. Pri chybe skúsi zdroj o päť minút a po dvoch hodinách staré výsledky skryje. Zdroj nemusí byť dostupný v každej sieti.

- Hore prepni kategóriu alebo stranu. Šípky a označenie **NOVÉ** porovnávajú poradie s poslednou uloženou snímkou zo včera v `.media-history.json`. Objavia sa po nazbieraní údajov.
- Ťuknutím na názov otvoríš detail. Bez kľúča používa Cinemeta a plagáty z MetaHub. Popis býva anglický. Ak existuje trailer, **Trailer QR** ukáže odkaz na YouTube.
- Pre slovenské popisy, hodnotenie TMDB a slovenské predplatné podľa JustWatch doplň [TMDB API kľúč v3](https://www.themoviedb.org/settings/api) v správe alebo do `media.tmdb_key`. Pri chýbajúcom preklade sa použije čeština alebo angličtina. Pri chybe TMDB sa skúsi Cinemeta. Dostupnosť údajov závisí od titulu.
- This product uses the TMDB API but is not endorsed or certified by TMDB. Streaming availability data provided by JustWatch.

## Internet

```json
{
  "internet": {
    "enabled": true,
    "interval_minutes": 10,
    "size_mib": 16,
    "upload_mib": 2
  }
}
```

- Interval môže byť 1 až 1440 minút, príjem 1 až 64 MiB a upload 0 až 16 MiB. Nula vypne upload. Nastavenie `internet.enabled` na `false` vypne aj kontroly spojenia. Predvolene ide o 144 meraní denne, približne 75,94 GiB za 30 dní plus sieťová réžia. Manuálne merania spotrebujú ďalšie dáta.
- **Príjem** meria jeden úsek súboru z Hetzneru. **Upload** odošle prázdne bajty na testovací server WTNNet a zahŕňa čas spojenia cez HTTPS. **Prvé dáta** udávajú čas do prvého bajtu pri sťahovaní. Výsledky ovplyvňuje aj Wi-Fi, sieťová karta Pi a trasa k serveru.
- **Zmerať** začne nový test a posunie ďalšie plánované meranie. V dolnej lište vyber 1, 6 či 24 hodín alebo 7 či 30 dní. Lokálna databáza `.internet.sqlite3` zachová pri aktualizácii pôvodné merania. Chýbajúce výsledky sa do priemeru nezapočítajú.
- **Stav siete** každú minútu kontroluje spojenie štyrmi ICMP paketmi na 1.1.1.1. Zobrazuje posledný priemerný ping, priemer absolútnych rozdielov susedných odoziev a stratu paketov. Ak ICMP zlyhá, skúsi TCP na porte 443 na 1.1.1.1 a 8.8.8.8 a pri neúspechu lokálny router. Router môže mať ICMP zablokované.
- Počet výpadkov, ich trvanie a dostupnosť sú odhady za posledných 24 hodín sledovania s minútovým rozlíšením. Krátke výpadky môže kontrola vynechať. Dlhé medzery medzi kontrolami sa nezapočítavajú ako výpadok.

## ISS a satelity

Ťukni na **Satelit** vpravo hore. Zlatá čiara je predošlých 20 minút, biela ukazuje ďalších 80 minút a zelený bod je tvoja poloha z nastavení. Mapa používa dáta Natural Earth 1:110m. PyEphem vypočíta polohu približne každé štyri sekundy z dráhových údajov Where the ISS at a CelesTrak. Tie sa obnovujú každých šesť hodín. Ak časť zdroja vypadne, aplikácia používa posledné dostupné dráhy najviac desať dní od ich epochy.

Predpoveď hľadá počas nasledujúcich siedmich dní osvetlený prelet aspoň 10° nad obzorom, keď je Slnko nižšie ako 6° pod obzorom. Viditeľnosť závisí aj od oblačnosti a jasnosti satelitu. Skontroluj časové pásmo Raspberry Pi. Pre Hamuliakovo použi `Europe/Bratislava`. Položka `orbit.starlink_ids` obsahuje najviac šesť čísel NORAD, predvolene 44714 a 44718. Prázdny zoznam ponechá len ISS.

## Ceny palív

Panel zobrazuje celoštátne týždenné priemery benzínu 95 a nafty z Oil Bulletin cez [fuel-prices.eu](https://www.fuel-prices.eu/Slovakia/), dátum údajov, zmenu v centoch na liter a cenu 50 litrov. Tlačidlom vpravo dole prepneš 12 a 52 týždňov. Obnova sa skúša každých šesť hodín. Ceny konkrétnych čerpacích staníc sa môžu líšiť.

## Overenie

```bash
.venv/bin/python main.py --render-demo preview_shots
.venv/bin/python -m unittest discover -s tests
sudo journalctl -u meteo-sk.service -n 50
```
