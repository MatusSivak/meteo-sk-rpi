# Termostaty Tuya a meranie internetu

## Aktualizácia existujúceho panelu

V priečinku projektu na Raspberry Pi spusti nasledujúce príkazy. Najprv si ulož vlastné rozpracované zmeny. Súbory `config.json` a kalibrácia ostávajú lokálne.

```bash
git fetch origin
git switch tuya-internet
sudo systemctl restart meteo-sk.service
```

Internet začne merať aj bez nastavenia Tuya. V menu je **Internet** v hornej lište a dlaždica **Termostaty** vpravo dole. Náhľady so vzorovými údajmi vytvoríš príkazom `python3 main.py --render-demo preview_shots`. Pri deme sa žiadne testy internetu nespúšťajú.

## 1. Pripojenie termostatov

1. V aplikácii **Smart Life** alebo **Tuya Smart** pridaj termostat cez **+ → Pridať zariadenie**. Pri párovaní použi 2,4 GHz Wi-Fi. Párovací režim zapni podľa návodu konkrétneho modelu. Kombinácie tlačidiel sa líšia. Kvôli párovaniu neotváraj zariadenie ani nemeň zapojenie.
2. V aplikácii daj každému termostatu jedinečný názov, napríklad *Termostat obývačka*. Skontroluj nameranú aj nastavenú teplotu.
3. Na [Tuya Developer Platform](https://platform.tuya.com/) vytvor projekt Smart Home v dátovom centre účtu aplikácie. V časti Devices ho prepoj s účtom aplikácie cez QR kód. Postup a potrebné API služby uvádza [TinyTuya Setup Wizard](https://github.com/jasonacox/tinytuya#setup-wizard). Dostupnosť a podmienky vývojárskeho prístupu určuje Tuya.
4. Raspberry Pi musí mať spojenie s termostatmi v lokálnej sieti. Odporúčam rezervovať ich IP adresy v routeri. Zavri aplikáciu v mobile, ak blokuje súbežné lokálne spojenie.
5. V priečinku projektu spusti sprievodcu pod rovnakým používateľom, ktorý spúšťa panel.

```bash
sudo apt-get install -y python3-venv
bash setup_thermostats.sh
```

Sprievodca potrebuje údaje projektu Tuya a ID vlastného zariadenia. Na **Download DP Name mappings?** a **Poll local devices?** odpovedz **Y** vo svojej domácej sieti. Priečinok `.tuya/` obsahuje prístupové údaje a zoznam zariadení. Je vylúčený z Gitu. **Nezdieľaj ho ani výstup sprievodcu.** Po opätovnom spárovaní sa lokálny kľúč môže zmeniť.

## 2. Výber miestností

Do existujúceho `config.json` pridaj k ostatným sekciám objekt `thermostats`. Vľavo je názov na displeji a vpravo presný názov zo Smart Life alebo ID z `.tuya/devices.json`. Neprepisuj zvyšok konfigurácie.

```json
{
  "thermostats": {
    "devices_file": ".tuya/devices.json",
    "rooms": {
      "Obývačka": "Termostat obývačka",
      "Kúpeľňa": "Termostat kúpeľňa"
    }
  }
}
```

Po prvom nastavení znova nainštaluj službu, aby používala Python s TinyTuya. Ďalšie zmeny konfigurácie vyžadujú iba reštart.

```bash
bash install.sh
sudo systemctl restart meteo-sk.service
```

Na ručné spustenie použi `.tuya/venv/bin/python main.py`. Prázdny zoznam miestností vypína čítanie termostatov. Panel každú minútu požaduje iba stav zariadenia. Teplotu, režim ani spínanie nemení. Pri viac ako štyroch miestnostiach ťukni na číslo strany. Stav kúrenia sa zobrazuje iba pri dostupnej informácii zo zariadenia.

### Ak teploty nesedia

- **Bez spojenia** znamená, že treba overiť lokálnu IP, verziu protokolu, kľúč a dostupnosť zariadenia. Niektoré firmvéry nepodporujú lokálny prístup ani pri funkčnej Wi-Fi.
- **Over názov** znamená, že názov alebo ID v zozname chýba alebo sa opakuje.
- **Over DP** znamená, že chýba údaj alebo jeho mierka. Prvýkrát porovnaj oba údaje s displejom. Panel vyhľadá `temp_current` a `temp_set` v mapovaní a použije údaj `scale`. Ak ho výrobca neuvádza alebo používa inú mierku, doplň čísla dátových bodov (DP) a násobitele pre konkrétnu miestnosť.

Príklad iba pre zariadenie, ktoré v DP 3 hlási hodnotu 50 pre 25 °C a v DP 2 hodnotu 46 pre 23 °C. Skutočné čísla over v údajoch vlastného zariadenia. Hodnota 250 pre 25 °C by vyžadovala násobiteľ 0.1.

```json
{
  "Obývačka": {
    "device": "Termostat obývačka",
    "current_dp": 3,
    "target_dp": 2,
    "current_factor": 0.5,
    "target_factor": 0.5
  }
}
```

Tento objekt patrí do `rooms`. Voliteľné `power_dp` a `work_dp` určujú dátové body zapnutia a aktuálnej činnosti.

## 3. Internet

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
