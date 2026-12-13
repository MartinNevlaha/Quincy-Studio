# Inštalácia a zostavenie Quincy Studio

## Pre používateľa

Plné vydanie 1.0.0 s výberom zo štyroch návrhov vyžaduje internet počas inštalácie. [Príprava FLUX.2 Klein](#flux2-klein-pre-samostatné-kartičky-v-100)

### Staršie offline inštalátory

1. **Windows 10 alebo 11, x64.** Otvorte `Quincy-Studio-Offline-Setup-x64.exe`,
   dokončite inštaláciu a spustite **Quincy Studio** z ponuky Štart.
   Pri lokálnom nepodpísanom inštalátore Windows môže zobraziť upozornenie.
2. **Linux x86-64.** Otvorte `Quincy-Studio-Offline-amd64.deb` v správcovi
   balíkov a povoľte inštaláciu. Quincy Studio potom nájdete v ponuke
   aplikácií. Balík používa glibc 2.39 alebo novšiu, napríklad Ubuntu 24.04.

Inštalátor obsahuje slovenský hlas Lili, model kreslenia QuincyDraw a model
rozpoznávania QuincyVision. Na ich používanie stačí CPU. Počas tvorby a exportu
lekcie sa nevyžaduje internet, účet ani samostatná inštalácia Pythonu.
QuincyVision dosiahla 82,53 % správnych prvých odpovedí na testovacej sade
Google Quick, Draw! (36 447 zo 44 160 obrázkov, 345 kategórií).

## Ako pridať lekciu na pamäťovú kartu

1. Vložte SD kartu robota. Studio ju nájde po pripojení v systéme, skontroluje
   ju a uloží overenú zálohu do miestnych údajov aplikácie.
2. Kliknite na **Vybrať lekciu…** a otvorte súbor `.quincy`, ktorý Studio
   vytvorilo pri exporte lekcie.
3. Potvrďte zápis. Keď Studio oznámi dokončenie, vysuňte kartu cez operačný
   systém a vložte ju do robota.

Ak je pripojených viac kariet Quincy, vyberte správnu zo zoznamu. Studio
automaticky rozpoznáva FAT zväzky so súbormi robota. Nastavenia robota a
tlačiteľné PDF zostanú na svojom mieste. Pri karte chránenej proti zápisu
Studio vytvorí zálohu a zobrazí stav ochrany. V časti **Ručná správa karty**
nájdete výber priečinka, kontrolu, zálohovanie a obnovu.

## Ako nainštalovať slovenčinu do robota

1. Vložte kompatibilnú anglickú SD kartu Quincy s obsahom verzie `117`.
   Počkajte, kým Studio skontroluje kartu a vytvorí overenú zálohu.
2. V časti **SD karta** kliknite na **Nainštalovať slovenčinu**.
   Studio overí súbory na karte a pripraví slovenské systémové hlášky,
   existujúce lekcie a hláskovanie.
3. Potvrďte zápis. Po skončení vysuňte kartu cez operačný systém
   a vložte ju späť do robota.

Od verzie 0.9.7 obsahujú oba plné inštalátory aj slovenskú sadu. Na prvú skúšku zvoľte **Pamäťová karta → Pracovať na kópii…**.
Aktualizácia používa pôvodné kresby z vloženej karty a zachováva
existujúce QR kartičky aj súbor `Version.txt`.

Android si pripravte podľa [návodu Quincy Mobile](../mobile/quincy_mobile/README.md).

## Pre vývojára

Pre formáty a príkazový riadok použite Python 3.11 alebo novší. Pre GUI a
offline zvuk nainštalujte projekt z koreňa repozitára.

```bash
python3 -m pip install -e '.[gui,audio-cpu,dev]'
python3 -m pytest -q
python3 -m quincy_studio.cli --help
```

Testy s referenčnou SD kartou použijú súkromné kópie z
`QUINCY_REFERENCE_SD_ROOTS` a pri ich absencii sa preskočia.
Zdrojový export používa syntetické príklady. Pôvodné súbory továrenskej karty ostávajú u používateľa.

### Príprava nového hlasu

V prostredí s balíkom `onnx==1.23.2` pripravte novú Lili z pripnutej verejnej
revízie Piper Voices. Ako druhý argument zadajte zostavený priečinok
`espeak-ng-data` so slovenským slovníkom `sk_dict` z receptu
[eSpeak NG pre sherpa-onnx](https://github.com/csukuangfj/espeak-ng/tree/ed530aa113046142eb5115cf2fc9157854d0ffe1).

```bash
python3 scripts/prepare_piper.py output/piper-upstream /path/to/espeak-ng-data \
  models/piper/sk_SK-lili-medium --download
```

Skript overí váhy, konfiguráciu a pôvodnú modelovú kartu, doplní metadáta pre
sherpa-onnx a vytvorí mapu foném. `QUINCY_PIPER_MODEL_DIR` nastaví inú lokálnu
cestu. Aplikácia počas behu používa pripravené súbory a zvuk prevádza na
16 kHz PCM pre robot.

### Plné balíky od verzie 0.9.7

Skript `scripts/package_quincy_fresh.py` používa zoznam súborov v Gite. Pre plné vydanie zadajte aj `--android-apk` so súborom Quincy Mobile 1.0.0 z oficiálneho vydania projektu a `--slovak-sd-package` s verejnou sadou formátu 2. Balíky pri prvom nastavení stiahnu pripnuté knižnice.

```bash
python3 scripts/package_quincy_fresh.py linux output/Quincy-Studio-1.0.0-Full-amd64.deb \
  --vision models/quincyvision/quincyvision-345.onnx \
  --photo-vision models/quincyvision/quincyvision-photo.onnx \
  --drawing models/quincydraw/quincy-draw.onnx --voice models/piper/sk_SK-lili-medium \
  --android-apk mobile/Quincy-Mobile-arm64.apk \
  --slovak-sd-package models/sd-localization/Quincy-Slovak.quincy
```

Pre Windows zvoľte `windows`, výstup s príponou `.exe` a `--python-setup setup-python.exe` zostavený z `quincy_studio/packaging/fresh/python_windows.go` pre Windows amd64. Potrebný je NSIS.

Verejnú jazykovú sadu zostaví `scripts/package_studio_language.py` zo samostatných priečinkov so syntetickými zvukmi a novými kresbami písmen a z mapy slov. Z referenčnej karty prečíta názvy, programy a kontrolné súčty. Do sady zabalí iba dodané nové zvuky, písmená a metadáta. Pri inštalácii sa časti programu pre hláskovanie zostavia z overenej zálohy v počítači používateľa.

### FLUX.2 Klein pre samostatné kartičky v 1.0.0

Plný inštalátor pre Windows spustí `bootstrap.py --prepare`. Balík DEB pri konfigurácii použije `--prepare-flux` a uloží modely do `/var/lib/quincy-studio/flux-klein-4b`. Ak sťahovanie zlyhá, pri spustení v Ubuntu sa Studio pokúsi dokončiť prípravu v používateľskom priečinku. Sťahovanie kontroluje veľkosť a SHA-256 podľa `quincy_studio/flux_install.py`. Tri modely z Hugging Face majú spolu 4,98 GB. Pre samotné modely a program na generovanie počítajte s aspoň 5,3 GB voľného miesta navyše.

Na počítači so zdrojovým kódom a Pythonom 3.12 v Ubuntu spustite z koreňa projektu `python3 -I quincy_studio/packaging/fresh/bootstrap.py --prepare`. Modely nájdete v `~/.local/share/quincy-studio/flux-klein-4b` pri predvolenom nastavení. Na Windows sú v `%LOCALAPPDATA%\Quincy Studio\flux-klein-4b`. Výber CPU alebo GPU sa ukladá v nastaveniach Studia. Pre celý postup so samostatnou kartičkou pozrite [návod](../README.md#kartičky-vo-verzii-100).

### Offline desktopový balík

Na každej cieľovej platforme najprv zostavte natívny variant `full` z
`quincy_studio/packaging/quincy_studio.spec`. Baliaci skript potrebuje
`dpkg-deb` pre Linux alebo `makensis` pre Windows. Cesty v príklade nahraďte
cestami k pripraveným artefaktom.

```bash
python3 scripts/package_quincy_offline.py linux NATIVE_FULL QUINCYDRAW.onnx \
  output/Quincy-Studio-Offline-amd64.deb \
  --voice-dir models/piper/sk_SK-lili-medium \
  --vision-model QUINCYVISION_64.onnx --platform-notices LINUX_RUNTIME_NOTICES
```

Pre Windows zvoľte `windows`, natívnu Windows zostavu a cieľ
`output/Quincy-Studio-Offline-Setup-x64.exe`. Pre modely a natívne knižnice
platia podmienky v [licenčných oznámeniach](../THIRD_PARTY_NOTICES.md).

Pri príprave súkromnej zostavy možno zo samostatnej anglickej a overenej
slovenskej kópie pripraviť aktualizačný balík.

```bash
python3 scripts/package_slovak_sd.py LOCAL_EN LOCAL_SK output/Quincy-Slovak.quincy
```

Baliaci skript ho pridá pri zadaní `--slovak-sd-package output/Quincy-Slovak.quincy`.
Pri skladaní používa iba zmenené súbory a kontrolné súčty. Lokálne odvodené
lekcie sa spravujú oddelene od zdrojového exportu projektu.

### Vydanie pre kontrolu aktualizácií

Vytvorte stabilné vydanie v GitHub Releases s tagom zodpovedajúcim verzii v
inštalátore, napríklad `v0.9.1`. Priložte inštalátory pod názvami
`Quincy-Studio-Offline-Setup-x64.exe` a `Quincy-Studio-Offline-amd64.deb`.
Studio ponúkne novšie vydanie iba vtedy, keď obsahuje súbor pre danú
platformu. Samotný tag, koncept alebo predbežné vydanie ponuku nevyvolá.
Pri vydaní použite balíky s podkladmi a licenciami schválenými na verejnú
redistribúciu. [GitHub Releases](https://github.com/MartinNevlaha/Quincy-Studio/releases)


### Aktualizačné balíky 0.9.1

`scripts/package_quincy_update.py` zabalí spúšťač z natívneho buildu pre
daný systém, ONNX, oznámenia a označenie verzie. Obe aktualizácie vyžadujú
nainštalované Studio 0.9.0. Spúšťač sa zostavuje v rovnakom prostredí ako
verzia 0.9.0, aby použil jej runtime. Pri Windows treba pred inštaláciou
zavrieť Studio. Linuxový balík `quincy-studio-vision-update` presúva
starú verziu svojich štyroch súborov cez `dpkg-divert`. Odinštalovanie
aktualizácie ich vráti. Pred inštaláciou iného úplného balíka Quincy
Studio v Linuxe najprv odinštalujte túto aktualizáciu.

Úplné inštalátory sa lokálne zostavujú cez `scripts/package_quincy_offline.py`.


### Plné balíky 0.9.1 s prvotným nastavením knižníc

`scripts/package_quincy_fresh.py` balí Studio, modely a oznámenia. Runtime
sa pri inštalácii na Windows alebo prvom spustení na Linuxe pripraví z
verejných súborov upstream distribútorov. Stiahnuté súbory sa overujú cez
SHA-256 uvedené v `quincy_studio/packaging/fresh/runtime-lock.json`. Python
pre Windows príde z python.org a fonetické dáta z archívu Sherpa-ONNX.

EXE je pre Windows x64. DEB je pre Ubuntu 24.04 amd64 so systémovým
Pythonom 3.12. Pri vydaní ponechajte názvy aktualizačných balíkov 0.9.0.
Balíky na čistú inštaláciu majú samostatné názvy s označením `Full`.
