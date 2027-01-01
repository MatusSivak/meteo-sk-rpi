# Meteo SK pre Raspberry Pi

## Aktualizácia

V priečinku projektu si ulož vlastné úpravy sledovaných súborov. Na Raspberry Pi OS Bookworm alebo novšom spusti príkazy ako používateľ, pod ktorým beží služba.

```bash
git fetch origin
git switch main
git pull --ff-only origin main
bash install.sh
sudo systemctl restart meteo-sk.service
```

Inštalátor zachová existujúci `config.json` a kalibráciu dotyku. Pre výpočty dráh nainštaluje PyEphem do `.venv` a nastaví službu na používanie tohto prostredia. Pri aktualizácii zo ZIP súboru v priečinku projektu stačia posledné dva príkazy. Staré nastavenia termostatov sa ignorujú.

**Pred prvým spustením na dátovo obmedzenom pripojení** skontroluj časť Internet. Predvolené testy prenesú približne 2,53 GiB denne aj pri staršom nastavení.

### Jednorazový prechod zo starej vetvy

Ak bola tvoja inštalácia predtým na vetve `tuya-internet`, jej webový aktualizátor ešte stále sleduje starú vetvu. Zámerne nesmie meniť svoj vlastný kód. Raz preto vykonaj vyššie uvedený postup na Raspberry Pi (SSH alebo terminál). Po reštarte bude kontrolovať už iba `main`. Starý checkout, lokálne upravené sledované súbory a konfiguráciu si pred prechodom zálohuj; `git pull --ff-only` neprepíše divergentnú históriu. Konfigurácia, kalibrácia, súkromné prihlásenie a miestna história zostávajú v pôvodnom priečinku. Automatický aktualizátor začne s novou základnou verziou.

## Automatické aktualizácie

Prvý raz aktualizuj službu podľa postupu vyššie. Ak chceš zapnúť aj automatiku, použi namiesto `bash install.sh` príkaz `bash install.sh --auto-update` alebo po inštalácii zapni v mobile **Nastavenia → Aktualizácia aplikácie → Automatické aktualizácie** a ulož. Bez tejto voľby zostáva predvolene vypnutá. Pre vypnutie zruš zaškrtnutie. Vyžaduje sa inštalácia cez Git na vetve `main` a služba systemd. Inštalácia zo ZIP funguje bez aktualizačnej služby.

Pri zapnutí dôveruješ novému kódu z vetvy [MatusSivak/meteo-sk-rpi](https://github.com/MatusSivak/meteo-sk-rpi/tree/main). Kontrola a prípadná inštalácia prebehne raz denne medzi 03:00 a 04:00 slovenského času, ak je Pi vtedy zapnuté. V mobile sú aj tlačidlá **Skontrolovať**, **Inštalovať** a **Vrátiť verziu**. Pri zmene verzie sa aplikácia reštartuje a odhlási ťa.

- Aktualizátor kontroluje nadväznosť histórie Git, preskočí upravené sledované súbory a novú verziu skúsi vykresliť v samostatnom pracovnom priečinku. Zmeny inštalátora, aktualizátora, požiadaviek alebo jednotky systemd vyžadujú ručnú aktualizáciu.
- Pôvodný priečinok a jeho Git vetva ostávajú na ručne nainštalovanej verzii. Aktívnu verziu ukazuje mobilná správa. Nové súbory sú v `.meteo-updates/`. Pred skúškou sa vytvorí súkromná kópia `.meteo-updates/config.backup.json`, ktorá obsahuje aj tajné údaje. Nezdieľaj ju.
- Nová verzia musí do 120 sekúnd zobraziť obraz, spustiť povolenú mobilnú správu a bežať aspoň 30 sekúnd. Pri neúspechu sa vráti pôvodná verzia. Ručný návrat obnoví posledný funkčný kód a vypne automatiku. Všetky verzie zdieľajú aktuálnu konfiguráciu, kalibráciu a históriu. Ručná aktualizácia cez Git nastaví nový východiskový bod.

## Správa z mobilu

Správa je voliteľná. Na Raspberry Pi si nastav vlastné heslo s dĺžkou 12 až 256 znakov.

```bash
.venv/bin/python main.py --setup-admin
sudo systemctl restart meteo-sk.service
```

1. Pripoj mobil k rovnakej domácej sieti a otvor vypísanú HTTPS adresu. Predvolený port je 8080. Certifikát je podpísaný lokálne. Pred zadaním hesla skontroluj, že jeho odtlačok SHA-256 sa zhoduje s výpisom na Pi.
2. V **Prehľade** uvidíš aktuálny obraz každých päť sekúnd aj dostupnosť údajov služieb. Snímka môže obsahovať súkromné údaje kalendára alebo obraz kamery. Správa prijíma iba lokálne a súkromné IPv4 adresy. Port nesprístupňuj cez internet ani cez verejnú proxy.
3. V **Menu** vyber viditeľné obrazovky, ich poradie a úvodnú obrazovku. Na Pi prepni skupinu ťuknutím na jej názov alebo potiahnutím do strany. Automatické striedanie vynecháva kamery a Fotorámik. Skrytie dlaždice ponechá službu na pozadí aktívnu.
4. V **Nastaveniach** zmeníš jas, nočné stmievanie, čas striedania, intervaly počasia, rebríčka a testov siete. Prázdne polia kľúčov zachovajú pôvodnú hodnotu. Na odstránenie kľúča ho vymaž priamo v `config.json`.
5. Stlač **Uložiť**. Jas a stmievanie sa upravia hneď. Pri ostatných zmenách stlač aj **Reštartovať aplikáciu**. Prihlásenie platí najviac hodinu.

Heslo zmeníš opakovaním nastavenia. Vygeneruje sa aj nový certifikát s platnosťou rok. Súbory v `.meteo-admin/` a `config.json` patria iba používateľovi služby. API kľúče sú v lokálnom konfiguračnom súbore uložené v otvorenom tvare. Správu vypneš nastavením `admin.enabled` na `false` a reštartom služby.

## Fotorámik z mobilu

1. Na domácej Wi-Fi otvor v mobile svoju HTTPS správu, prihlás sa a vyber **Fotky → Vybrať a zobraziť fotky**. Ak máš vlastné obmedzené menu, najprv v ňom zapni **Fotorámik**, ulož zmenu a reštartuj aplikáciu.
2. Vyber jednu fotku alebo niekoľko naraz. Jedna ostane zobrazená, viacero spustí prezentáciu z tohto výberu. Zmeny v časti **Fotky** sa používajú hneď bez reštartu.
3. V albume ťukni na náhľad pre jednu fotku alebo na **Vybrať viac**, potom ťukaj na fotky v želanom poradí a stlač **Zobraziť výber**. Cez **Prehrať všetky** spustíš celý album v poradí nahratia.
4. Nastav striedanie každých 5, 10 alebo 30 sekúnd, prípadne každú 1, 5 alebo 15 minút. **Celá fotka** zachová celý záber s rozostreným pozadím po okrajoch. **Vyplniť displej** oreže okraje zo stredu. Voliteľná fotka na Domove nahradí kartu 3D tlače. Po vypnutí sa karta vráti.
5. Na displeji ťukni na fotku pre ovládanie. Po piatich sekundách sa tlačidlá skryjú. Medzi viacerými zábermi prejdi potiahnutím do strán. Potiahnutím zhora otvoríš menu aplikácií. Prehrávanie beží pri otvorenom Fotorámiku alebo viditeľnej fotke na Domove. Ako úvodnú aplikáciu môžeš cez **Menu** nastaviť aj Fotorámik.
6. Ak chceš fotku odstrániť, ťukni na ňu v mobilnom albume a potvrď **Odstrániť aktuálnu**. Originál v mobile zostane zachovaný.

Album má najviac 100 fotiek. Mobilný prehliadač zmenší každý obrázok na maximálne 960 pixelov na dlhšej strane a pošle JPEG do 1 MiB. Pri nepodporovanom HEIC vyber JPG alebo PNG. Fotku spracuje iba prehliadač a Pi. Zmenšené kópie bez EXIF, náhľady, výber a nastavenia sú uložené v súkromnom lokálnom súbore `.meteo-admin/album.sqlite3` vedľa konfigurácie. Album zostane aj po aktualizácii a reštarte. Postup automatickej prezentácie sa nezapisuje pri každom snímku, takže po reštarte sa obnoví posledný ručne uložený stav. Album je prístupný každému, kto sa prihlási do mobilnej správy. Ľudia pri displeji uvidia zobrazené zábery a cez dotykové menu môžu otvoriť Fotorámik.

## Nočné stmievanie

V hlavnom menu na displeji ťukni vľavo hore na **Stmievanie Zap** alebo **Stmievanie Vyp**. Nápis ukazuje aktuálne nastavenie. Pri vypnutí zostane celý deň aj noc nastavený denný jas. Pri zapnutí sa po západe slnka použije nočný jas. Dotyk obrazovku na 15 sekúnd rozjasní. Bez údajov o slnku sa nočný jas používa od 21.00 do 6.30.

Zmena sa ukladá do `display.auto_night_dim` v `config.json` a platí aj po reštarte. Ak vidíš **Neuložené**, ostalo pôvodné nastavenie. Skontroluj oprávnenia na zápis do priečinka s konfiguráciou. V mobile nájdeš rovnakú voľbu v **Nastavenia → Displej → Nočné stmievanie**.

## Webový portál pre mobil a počítač

Pripoj sa k domácej Wi-Fi a v mobilnej správe otvor **Prehľad → Otvoriť webový portál**. Priama adresa je HTTPS adresa tvojej správy doplnená o `/portal`, napríklad `https://192.168.0.203:8080/portal`. Prihlás sa rovnakým heslom. V prehliadači môžeš použiť **Pridať na plochu**.

- Zo spodnej lišty otvoríš Domov, Počasie, Dopravu alebo Aplikácie. Ponuka vychádza z nastavení viditeľnosti a poradia na Pi. Hodiny otvoríš cez riadok s meninami.
- Aplikácie v portáli prezeráš nezávisle od displeja. Na otvorenie rovnakej aplikácie na zariadení použi **Zobraziť na Pi**. Vo Fotorámiku tým zobrazíš vybranú fotku. Prezentáciu a nahrávanie nájdeš pod **Pridať a spravovať fotky**.
- Na radare si môžeš prehrávať snímky a zapínať blesky nezávisle od Pi. Flight Radar používa nastavený dosah zariadenia a stránka preletov zobrazuje vybraný satelit. Pri kamerách ide o obnovované snímky. Po zatvorení stránky záujem portálu o živé údaje vyprší do 15 sekúnd.
- Zmena stavu zásuvky, ovládanie Spotify, označenie oznamov či ručné spustenie merania ovplyvňujú spoločné zariadenia a služby. Na prepnutie zásuvky treba potvrdiť jej názov. Vlastný čas príchodu, seriály a ďalšie nastavenia nájdeš cez ikonu správy vpravo hore.
- Priame ovládanie dotykovej obrazovky ostáva dostupné cez **Aplikácie → Ovládať displej**. Odhlásenie v ponuke Aplikácie ukončí aj reláciu správy v tom istom prehliadači.

Portál beží na Pi a používa existujúcu lokálnu HTTPS službu. Nevyžaduje ďalší otvorený port ani samostatný účet. Obsahuje aj súkromné údaje, preto ho nesprístupňuj cez internet.

## Ovládanie displeja z mobilu

V mobilnej správe otvor **Prehľad** a ťukni na snímku alebo na **Ovládať displej**. Zväčšený náhľad sa obnovuje približne každých 0,4 sekundy. Na šírku máš väčšiu plochu na presné dotyky.

- Ťukni priamo na aplikáciu alebo tlačidlo. Dotyk vykoná rovnakú akciu ako na Pi vrátane prepínania zásuviek a ovládania Spotify.
- Potiahnutím do strán listuješ. Potiahnutím nadol otvoríš menu, nahor ho zavrieš. Dlhé podržanie trvá aspoň 0,65 sekundy.
- Ak sa ovládacie prvky medzitým zmenili, panel starý dotyk odmietne. Po obnovení obrazu ho zopakuj.
- Tlačidlom **Zavrieť** ukončíš ovládanie a vrátiš sa do Prehľadu. Na Pi zostane otvorená vybraná aplikácia.

Ovládanie vyžaduje prihlásenie v lokálnej HTTPS správe. Pri prepnutí prehliadača do pozadia sa živý náhľad pozastaví.

## Aplikácie a Domov

**Domov** je úvodný prehľad. Ťuknutím na čas alebo na **Hodiny** otvoríš detail s meninami, dĺžkou dňa, fázou Mesiaca a tlakom. Tlačidlom **Domov** v spodnej lište sa vrátiš na prehľad. V odporúčanom menu sa Hodiny pri listovaní ani automatickom striedaní nezobrazujú.

Ponuku otvoríš cez **Menu** v spodnej lište alebo potiahnutím zhora. Na displeji aj v mobilnom **Prehľade** nájdeš rovnaké skupiny.

- **Denne** obsahuje Domov, Kalendár, Oznamy, Odpad, Dopravu, Ceny palív, Flight Radar a Internet.
- **Počasie a obloha** združuje aktuálne počasie, predpovede, ovzdušie, oba radary, družicu a prelety satelitov.
- **Dom a zábava** obsahuje kameru, 3D tlač, Tapo, Fotorámik, Spotify, Večer, V kinách a Filmy a seriály.

Výber aplikácie z ponuky alebo z mobilu vypne automatické striedanie. Znova ho zapneš cez **Auto** v ponuke.

V mobilnom **Menu** upravíš viditeľnosť, poradie aj úvodnú obrazovku. Pri vlastnom poradí naprieč skupinami sa zachová tvoje zoradenie a stránky dostanú názvy **Moje 1**, **Moje 2** a podobne. Krátky výber sa zmestí na jednu stránku. Pri prechode zo staršieho vlastného menu s Domovom sa samostatné Hodiny skryjú, ak neboli nastavené ako úvodná obrazovka. V zozname ich môžeš znova zapnúť.

Ak chceš všetky tri skupiny a štart na Domove, vyber **Menu → Použiť odporúčané menu → Uložiť → Reštartovať aplikáciu**. Tým sa obnoví aj viditeľnosť všetkých 24 aplikácií.

V pracovné dni od 05:00 do času príchodu vidíš na Domove plánovaný odchod aj čas jazdy. Od 18:00 vidíš prvú zajtrajšiu udalosť a tip na film alebo epizódu. Ťuknutím na zvonček otvoríš oznamy. V nastaveniach môžeš **Domov podľa časti dňa** vypnúť.

**Oznamy** sledujú dokončenie rozbehnutej 3D tlače, výpadok a obnovenie spojenia, meteorologické výstrahy, blesky približne do 25 km a zajtrajší odvoz odpadu. Ťuknutím na riadok ho označíš ako prečítaný a otvoríš príslušnú obrazovku, ak je zapnutá. **Prečítané** označí všetky. Aplikácia uchováva v pamäti najviac 48 udalostí za posledných 24 hodín. Reštart históriu vyprázdni. Funkcia je lokálna a neodosiela správy mimo zariadenia.

## Blesky na radare

Na mapách **Radar SK** a **Radar okolia** prepneš blesky tlačidlom vpravo dole nad navigáciou. Ťuknutie inde na mapu ovláda animáciu. Každá snímka používa príslušnú vrstvu SHMÚ LINET s rovnakým časom UTC. Žlté značky predstavujú polohy odčítané z mapového obrázka. Vzdialenosť k najbližšej značke je orientačná. Prekryté výboje môžu splývať.

**Bez záznamu** znamená, že vrstva v danom čase neobsahuje značky. **Bez dát** znamená, že zodpovedajúca vrstva sa nenačítala. Pri rozhodovaní o bezpečnosti sleduj oficiálne výstrahy SHMÚ.

## Doprava

Hlásenia pochádzajú z [mapy SSC](https://www.zjazdnost.sk/map/view.html). Aplikácia vyberá body v oblasti Bratislavy, Rovinky, Hamuliakova a Šamorína. Zobrazí aj úseky, ktoré pokračujú za hranice tejto oblasti. Ťuknutím na riadok otvoríš popis.

V **Moje cesty** sú len jazdy z Hamuliakova do Bratislavy (Hodžovo námestie), Rovinky a Šamorína. Tlačidlo odchodu otvorí detail s plánom a QR kódom pre Google Maps. Čas príchodu v pracovné dni (predvolene 09:00), cieľ a rezervu (5 minút) nastav v mobile cez **Nastavenia → Odchod z Hamuliakova**. Po zmene ulož a reštartuj. Plán odpočíta čas jazdy a rezervu. Viac ako dve hodiny pred príchodom používa základný odhad. Nezohľadňuje sviatky ani budúci vývoj zápch.

Pre Rovinku sa porovnávajú trasy cez [Kalinkovo a Dunajskú Lužnú](https://router.project-osrm.org/route/v1/driving/17.2533,48.0439;17.24956,48.059898;17.257569,48.085934;17.2372,48.0978?overview=false) a cez [Šamorín a R7](https://router.project-osrm.org/route/v1/driving/17.2533,48.0439;17.304162,48.030514;17.261783,48.067371;17.2372,48.0978?overview=false). Používajú sa rovnaké pevné prejazdné body aj v QR kóde. Navigácia môže trasu prepočítať. Skontroluj si podmienky používania spoplatnených úsekov. Ak chýba jeden čerstvý výsledok alebo je rozdiel meraní nad 3 minúty, porovnajú sa dva uložené odhady. **cca** znamená uložený čas bez aktuálnych kolón a uzávierok. Zdroje sú OSRM vrátane [tabuľky pre Bratislavu a Šamorín](https://router.project-osrm.org/table/v1/driving/17.2533,48.0439;17.3127,48.0269;17.2372,48.0978;17.1077,48.1486?annotations=duration,distance) a © [prispievatelia OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL.

Pre živú premávku použi [TomTom Routing API](https://my.tomtom.com/keys) v mobilnej správe v **Nastaveniach → API kľúče** alebo v `traffic.tomtom_key`. Po uložení reštartuj aplikáciu. Výsledky platia 30 minút. V časovom pásme Bratislavy sa počas pracovných dní 06:00 – 09:00 a 15:00 – 18:00 obnovujú približne každých 10 minút, inak každých 25 minút. Od 22:00 do 05:00 sa TomTom nepoužíva. Ručná obnova a reštart rešpektujú odstup 5 minút. Hlásenia SSC sa obnovujú samostatne.

V mobile vidíš miestne počítadlo. Pri každej dávke sa pred odoslaním rezervujú štyri volania aj v prípade chyby. Po 18 000 rezerváciách za kalendárny mesiac UTC sa volania zastavia. Súbor `.tomtom-usage.json` prežije reštart. Nezahŕňa použitie kľúča inde ani spotrebu pred aktualizáciou. Skontroluj si [limity účtu](https://docs.tomtom.com/pricing).

## Večer

V telefóne otvor **Večer**, zadaj názov seriálu, stlač **Hľadať** a vyber správny rok. Zoznam (maximálne 20) upravíš tlačidlom **Odobrať**. Ulož ho a reštartuj aplikáciu. **Moje seriály** používa iba vybrané ID z [TVmaze](https://www.tvmaze.com/api) (CC BY-SA). Nepotrebuješ kľúč. Dátum a čas epizódy vychádzajú z pôvodného vysielania prepočítaného na slovenský čas, slovenská streamovacia premiéra môže byť inokedy. Ak dátum chýba, uvidíš stav seriálu.

Pre **Tipy na večer** vlož do **Nastavenia → API kľúče** [TMDB kľúč v3](https://www.themoviedb.org/settings/api). Aplikácia vyberá až osem filmov podľa popularity, žánru, minimálneho hodnotenia (predvolene 7/10) a aspoň 100 hlasov. Overuje slovenské predplatné podľa TMDB a JustWatch, vynechá požičovne a nákup. Výber sa denne posunie. Ťukni na film alebo seriál pre detail a QR kód. Obnova sa skúša každú hodinu. Pôvodný 48-hodinový rebríček je samostatná aplikácia.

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

### Obľúbené aplikácie

V mobilnej správe v záložke **Menu** ťukni na hviezdičku najviac pri štyroch zapnutých aplikáciách (ďalším ťuknutím ju zrušíš). Po uložení a reštarte sa rovnaké skratky zobrazia na Domove displeja aj vo webovom portáli. Predvolené skratky sú Radar okolia, Ovzdušie, Kamera a Tapo.

### Radar a grafy

Na radare ťukni na konkrétny čas v hornej lište: animácia sa pozastaví na skutočnej snímke. Prehrávanie obnovíš tlačidlom Prehrať. Na portáli je dostupný aj posuvník snímok.

V grafoch teploty, zrážok, histórie ovzdušia, internetu a cien palív ťukni na bod. Svetlý ukazovateľ a popis zobrazia presný čas a dostupnú hodnotu (pri ovzduší sú všetky tri metriky synchronizované). Pri chýbajúcom meraní sa hodnota nevymýšľa. V prehľade 5 dní ťukni na konkrétny deň pre presnejšie hodnoty.
