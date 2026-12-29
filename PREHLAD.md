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
4. V **Nastaveniach** zmeníš jas, nočné stmievanie, čas striedania, intervaly počasia, rebríčka a testov siete. Prázdne polia kľúčov zachovajú pôvodnú hodnotu. Na odstránenie kľúča ho vymaž priamo v `config.json`.
5. Stlač **Uložiť**. Jas a stmievanie sa upravia hneď. Pri ostatných zmenách stlač aj **Reštartovať aplikáciu**. Prihlásenie platí najviac hodinu.

Heslo zmeníš opakovaním nastavenia. Vygeneruje sa aj nový certifikát s platnosťou rok. Súbory v `.meteo-admin/` a `config.json` patria iba používateľovi služby. API kľúče sú v lokálnom konfiguračnom súbore uložené v otvorenom tvare. Správu vypneš nastavením `admin.enabled` na `false` a reštartom služby.

## Nočné stmievanie

V hlavnom menu na displeji ťukni vľavo hore na **Stmievanie Zap** alebo **Stmievanie Vyp**. Nápis ukazuje aktuálne nastavenie. Pri vypnutí zostane celý deň aj noc nastavený denný jas. Pri zapnutí sa po západe slnka použije nočný jas. Dotyk obrazovku na 15 sekúnd rozjasní. Bez údajov o slnku sa nočný jas používa od 21.00 do 6.30.

Zmena sa ukladá do `display.auto_night_dim` v `config.json` a platí aj po reštarte. Ak vidíš **Neuložené**, ostalo pôvodné nastavenie. Skontroluj oprávnenia na zápis do priečinka s konfiguráciou. V mobile nájdeš rovnakú voľbu v **Nastavenia → Displej → Nočné stmievanie**.

## Domov a oznamy

**Domov** je nová úvodná obrazovka s číslom 19. Ťuknutím na čas otvoríš pôvodné Hodiny. Ďalšie skratky vedú na počasie, internet, dopravu, 3D tlač, kalendár, oznamy a miestny radar. Stredná karta ukazuje čas jazdy z Hamuliakova do Bratislavy. Ťuknutím na ňu otvoríš **Doprava → Časy jázd**.

Pri pôvodnom predvolenom nastavení sa Domov otvorí automaticky. Ak už máš uložené poradie všetkých 19 obrazoviek, nové štyri pribudnú na konci. Pri vlastnom výbere menšieho počtu obrazoviek zapni v správe cez **Menu** položky **Domov**, **Oznamy**, **Doprava** a **V kinách**. Ako úvodnú zvoľ **Domov**. V súbore `config.json` majú tieto obrazovky čísla 19 až 22. Pre ručný výber pôvodných Hodín nastav `display.menu_version` na 2 a `display.start_view` na 2.

**Oznamy** sledujú dokončenie rozbehnutej 3D tlače, výpadok a obnovenie spojenia, meteorologické výstrahy, blesky približne do 25 km a zajtrajší odvoz odpadu. Ťuknutím na riadok ho označíš ako prečítaný a otvoríš príslušnú obrazovku, ak je zapnutá. **Prečítané** označí všetky. Aplikácia uchováva v pamäti najviac 48 udalostí za posledných 24 hodín. Reštart históriu vyprázdni. Funkcia je lokálna a neodosiela správy mimo zariadenia.

## Blesky na radare

Na mapách **Radar SK** a **Radar Obec** prepneš blesky tlačidlom vpravo dole nad navigáciou. Ťuknutie inde na mapu ovláda animáciu. Každá snímka používa príslušnú vrstvu SHMÚ LINET s rovnakým časom UTC. Žlté značky predstavujú polohy odčítané z mapového obrázka. Vzdialenosť k najbližšej značke je orientačná. Prekryté výboje môžu splývať.

**Bez záznamu** znamená, že vrstva v danom čase neobsahuje značky. **Bez dát** znamená, že zodpovedajúca vrstva sa nenačítala. Pri rozhodovaní o bezpečnosti sleduj oficiálne výstrahy SHMÚ.

## Doprava

Hlásenia pochádzajú z [mapy SSC](https://www.zjazdnost.sk/map/view.html). Aplikácia vyberá body v oblasti Bratislavy, Rovinky, Hamuliakova a Šamorína. Zobrazí aj úseky, ktoré pokračujú za hranice tejto oblasti. Ťuknutím na riadok otvoríš popis.

**Časy jázd** ponúkajú šesť trás medzi štyrmi mestami a obcami. Vpravo hore prepínaš strany, tlačidlom **Otočiť** zmeníš smer. Ťuknutím na trasu zobrazíš QR kód pre Google Maps aj bez kľúča. Trasy vedú medzi pevnými bodmi v obciach.

**Aj bez API kľúča** sa okamžite zobrazia kilometre a orientačný čas pre všetkých dvanásť smerov. Označenie **cca** znamená uložený odhad bez aktuálnych kolón a uzávierok. Bratislavský bod je pri Hodžovom námestí. Odhady vychádzajú z [tabuľky OSRM](https://router.project-osrm.org/table/v1/driving/17.2533,48.0439;17.3127,48.0269;17.2372,48.0978;17.1077,48.1486?annotations=duration,distance) pre pevné súradnice v poradí Hamuliakovo, Šamorín, Rovinka, Bratislava. Mapové údaje © [prispievatelia OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL. Hodnoty sú súčasťou aplikácie, takže fungujú aj offline a medzi aktualizáciami sa nemenia.

Pre čas podľa aktuálnej premávky a zdržanie nastav vlastný [TomTom Routing API kľúč](https://developer.tomtom.com/) v mobilnej správe v **Nastaveniach** alebo v `traffic.tomtom_key`. Po uložení reštartuj aplikáciu. Údaje sa obnovujú približne každých 15 minút. Pri zapnutom TomTom ide o 12 požiadaviek na obnovu, najviac približne 1 152 denne pri bežnom automatickom režime. Ručná obnova a reštart môžu spotrebu zvýšiť. Skontroluj kvóty a ceny svojho účtu. Ak je výsledok starší ako 30 minút alebo chýba, aplikácia pri danej trase zobrazí odhad s označením **cca**.

## V kinách

Obrazovka číta [pripravované premiéry](https://www.cine-max.sk/filmy/pripravujeme) a [aktuálne filmy](https://www.cine-max.sk/filmy/hrame) slovenského CINEMAX bez API kľúča. Aktualizuje ich približne každých šesť hodín. V detaile nájdeš QR kód na stránku filmu, kde si môžeš vybrať kino a overiť dostupné predstavenia. Zoznam je spoločný pre celú sieť.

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
