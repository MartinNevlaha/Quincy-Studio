# Quincy Studio SK a Quincy Mobile

<p align="center">
  <img src="mobile/quincy_mobile/assets/quincy_mascot.png" alt="Maskot Quincy Mobile kreslí hviezdu ceruzkou" width="300">
</p>

**Quincy Studio SK** je aplikácia pre Windows a Linux na tvorbu slovenských lekcií a kartičiek pre kresliaceho robota Landzo Quincy. **Quincy Mobile** je aplikácia pre Android, v ktorej deti vyfarbujú, hrajú sa s písmenami a číslami alebo skúšajú rozpoznávanie kresieb.

V úplných offline balíkoch sú hlas aj modely uložené v aplikácii. Po inštalácii stačí bežný procesor. Tvorba lekcie, slovenský hlas a rozpoznávanie kresieb fungujú bez účtu a internetu.

[Inštalácia](#inštalácia) · [Prvá lekcia](#prvá-lekcia-pre-robota) · [Slovenčina na SD karte](#inštalácia-slovenčiny-do-robota) · [Android](#quincy-mobile-na-androide) · [Pre vývojárov](#spustenie-zo-zdrojov)

## Inštalácia

**QuincyVision v1 je dostupný na GitHube.** Stiahnite si zdrojový ZIP Studia pre Windows alebo Linux s pribaleným modelom a opravou vykresľovania pôvodných PMD. Po rozbalení otvorte návod `QUINCYVISION.md`. [Vydanie a súbory na stiahnutie](https://github.com/MartinNevlaha/Quincy-Studio/releases/tag/quincyvision-345-v1) · [Návod na spustenie](QUINCYVISION.md)

### Lokálne testovacie inštalátory

| Platforma | Balík | Postup |
| --- | --- | --- |
| Windows x64 | `Quincy-Studio-Offline-Setup-x64.exe` | Otvorte inštalátor, dokončite inštaláciu a nájdite **Quincy Studio** v ponuke Štart. Miestna testovacia zostava je nepodpísaná, takže Windows môže zobraziť upozornenie. |
| Linux x86-64 | `Quincy-Studio-Offline-amd64.deb` | Otvorte súbor v správcovi balíkov a nainštalujte ho. Aplikáciu potom nájdete v ponuke aplikácií. Balík potrebuje glibc 2.39 alebo novšiu, napríklad Ubuntu 24.04. |
| Telefón alebo tablet ARM64 s Androidom 8.0 a novším | `Quincy-Mobile-arm64-v8a-test.apk` | Otvorte APK v telefóne a pri výzve povoľte inštaláciu z aplikácie, v ktorej ste súbor otvorili. |
| Emulátor Androidu x86_64 | `Quincy-Mobile-x86_64-test.apk` | Nainštalujte APK do emulátora, napríklad príkazom `adb install`. |

Androidové APK sú miestne testovacie zostavy s testovacím podpisom. Úplné desktopové balíky obsahujú slovenský hlas **Lili**, model kreslenia **QuincyDraw** a model rozpoznávania **QuincyVision**.

## Prvá lekcia pre robota

1. Na úvodnej obrazovke Studia kliknite na **Vytvoriť lekciu**. Zadajte tému, napríklad **Ovocie**, a nastavte vek a trvanie.
2. Kliknite na **Vytvoriť a uložiť lekciu…** a vyberte miesto v počítači. Pri bežnom exporte môžete pole **Pôvodná SD karta** nechať prázdne.
3. V priečinku lekcie nájdete `lekcia.quincy`, `pracovny-list.pdf` s QR kartičkami a `omalovanky.pdf`. Na prenos do robota vyberiete súbor `.quincy`. PDF si môžete vytlačiť.
4. Vložte SD kartu robota. Po jej pripojení v operačnom systéme ju Studio rozpozná podľa obsahu Quincy, skontroluje a uloží overenú zálohu do počítača. Cestu k zálohe zobrazí v časti **SD karta**.
5. Kliknite na **Vybrať lekciu…**, otvorte exportovaný súbor `.quincy` a potvrďte zápis. Po hlásení o dokončení vysuňte kartu cez operačný systém. V robote potom môžete použiť príslušnú QR kartičku.

V Studiu môžete vytvoriť aj samostatnú kartičku, upraviť kresbu, otvoriť editovateľný projekt `.quincy` alebo si pozrieť priebeh kartičky v simulátore. Na skúšanie zápisu použite náhradnú kartu s kópiou pôvodného obsahu.

## Inštalácia slovenčiny do robota

Miestna zostava `0.0.1-5` obsahuje slovenskú aktualizáciu pre **kompatibilnú anglickú SD kartu Quincy s obsahom verzie `117`**. Aktualizuje systémové hlášky, výučbové lekcie a 26 úloh hláskovania. Sada obsahuje 588 zvukových klipov hlasu Lili.

1. Vložte kartu a počkajte na kontrolu a overenú zálohu.
2. V časti **SD karta** kliknite na **Nainštalovať slovenčinu**. Studio overí verziu a súbory na karte.
3. Potvrďte zápis. Po dokončení bezpečne vysuňte kartu a vložte ju späť do robota.

Aktualizácia zachováva rozloženie pôvodných QR kartičiek aj súbor `Version.txt`. Pri písmenách s diakritikou sa v úlohách používa pôvodná QR kartička základného písmena. Pri **Č** dieťa napríklad priloží kartičku **C** a slovenská kresba písmena obsahuje mäkčeň. Skúška prehrávania a QR kartičiek na fyzickom robote zostáva otvorená.

## Správa SD karty a zálohy

| Situácia | Čo urobiť |
| --- | --- |
| Karta sa v Studiu nezobrazila | Skontrolujte, či ju vidí správca súborov operačného systému. Studio automaticky rozpoznáva pripojené FAT zväzky so štruktúrou Quincy. Priečinok s vlastnou kópiou môžete vybrať v časti **Ručná správa karty**. |
| Našlo sa viac kariet Quincy | Vyberte správnu kartu zo zoznamu a počkajte na jej zálohu. |
| Karta je chránená proti zápisu | Studio ju môže skontrolovať a zálohovať. Pred zápisom odpojte kartu, uvoľnite ochranu proti zápisu na adaptéri a pripojte ju znova. |
| Chcete sa vrátiť k obsahu zo zálohy | Otvorte **SD karta → Ručná správa karty → Obnoviť zo zálohy**. Vyberte cieľovú kartu a overenú zálohu. Obnova vráti súbory zo zálohy a ponechá súbory pridané neskôr. |
| Studio hlási, že slovenčina pre túto kartu nesedí | Skontrolujte vydanie obsahu. Sada je pripravená pre podporovanú anglickú kartu `117`. |

Pri bežnom zápise Studio zobrazí plán zmien a pred potvrdením skontroluje zálohu. Ručná správa umožňuje samostatnú kontrolu karty, zálohovanie, skúšobný zápis a obnovu. Záloha obsahuje manifest s kontrolnými súčtami SHA-256.

## Quincy Mobile na Androide

- **Vyfarbuj** otvorí omaľovánky priamo v aplikácii.
- **Zahraj sa** ponúka úlohy s písmenami a číslami. Hra prispôsobuje náročnosť veku a postup ukladá v zariadení.
- **Ukáž kresbu** skúsi pomenovať obrázok z fotoaparátu alebo súboru. Pri neistote to oznámi.
- **Pre dospelých** otvorí galériu a hlasové nástroje. V galérii môžete otvoriť a prezrieť kresby zo súboru `.quincy` aj uložiť pôvodný balík. Hlasové nástroje prepíšu slovenskú nahrávku do textu a Lili dokáže prepis prečítať.

Na presun lekcie do telefónu preneste súbor `.quincy` a otvorte ho v galérii Quincy Mobile. Správu SD karty robota nájdete v desktopovom Studiu.

[Návod Quincy Mobile](mobile/quincy_mobile/README.md)

## Lokálne modely a overenie

- **QuincyVision v1 pre desktop** spracúva sivý vstup 64 × 64 a rozlišuje 345 kategórií. Prvý odhad bol správny pri **83,68 %** z 56 156 odložených kresieb QuickDraw. Po oprave vykresľovania Studio správne rozpoznalo **12 z 19** motívov z pôvodnej anglickej SD karty.
- **QuincyVision pre Android** používa samostatnú ilustrátorskú verziu s rozlíšením 32 × 32 vo formáte INT8 pre LiteRT. **KInIT Whisper Tiny SK** prepisuje slovenskú reč priamo v zariadení.
- **Piper Lili** vytvára slovenský hlas lokálne. Studio ho pre robota ukladá ako mono PCM s frekvenciou 16 kHz.

Zápis lekcie a slovenskej aktualizácie bol overený bez siete na Linuxe s obrazom FAT32 a vo Windows Qt pod Wine so simulovanou kartou. Androidový hlas prešiel skúškou v emulátore x86_64 v režime lietadlo. Správanie na fyzickom robote a automatická detekcia fyzickej čítačky na natívnom Windows zostávajú na samostatné overenie. [Hardvérový protokol](docs/hardware-validation.md)

## Spustenie zo zdrojov

Na spustenie zo zdrojov použite **Python 3.11 alebo novší**. Grafické rozhranie používa PySide6. Modely a licenčné podklady pre konkrétne binárne zostavy sa pripravujú podľa distribučnej príručky.

**Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[gui,audio-cpu,dev]"
python -m quincy_studio.gui.app
```

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[gui,audio-cpu,dev]"
.\.venv\Scripts\python.exe -m quincy_studio.gui.app
```

Pre príkazový riadok môžete nainštalovať jadro bez voliteľných balíkov príkazom `python -m pip install -e .`. **Skúšobný zápis** vypíše plánované zmeny. Prepínač `--apply` spustí skutočný zápis po overení zálohy.

```bash
python -m quincy_studio.cli --help
python -m quincy_studio.cli validate "/cesta/ku/karte"
python -m quincy_studio.cli backup "/cesta/ku/karte" --dest "./zaloha-karty"
python -m quincy_studio.cli write "./pripraveny-obsah" --dest "/cesta/ku/karte" --backup "./zaloha-karty" --dry-run
```

Testy jadra a Studia spustíte príkazom `python -m pytest -q`. Testy simulátora spustíte príkazom `node --test tests/quincy_sd_simulator.test.cjs`. Referenčné testy SD kariet používajú súkromné kópie zadané v premennej `QUINCY_REFERENCE_SD_ROOTS`. Pre Flutter testy a prípravu Android APK použite návod Quincy Mobile.

[Príprava offline desktopových balíkov](docs/distribution.md) · [Zostavenie pre Android](mobile/quincy_mobile/README.md#zostavenie-pre-android)

## Formáty robota

| Formát | Rozloženie |
| --- | --- |
| `.ias` | ASCII program kartičky, typicky `01.ias` v priečinku kartičky. `P` prehrá zvuk, `D` vykoná kresbu, `C` očakáva odpoveď. Vetvy `a`, `b`, `c` a `e` nesú zvuk správnej odpovede, zvuk nesprávnej odpovede, kresbu odpovede a pomôcku. |
| `.snd` | Zvuk bez hlavičky, 16-bitové PCM so znamienkom v little-endian poradí, mono pri 16 000 Hz. |
| `.pmd` a `.PMD` | Úvodný bajt `0x01` a počet segmentov ako `int32`. Každý segment začína počtom bodov ako `int32`, za ktorým nasledujú dvojice uhlov ľavého a pravého motora ako `float32`. Čísla sú v little-endian poradí. |
| `.quincy` | Prenosný archív obsahu Studia s metadátami a kontrolnými súčtami. Editovateľný export môže obsahovať aj zdroj projektu. |

QR kód `!A<priečinok>` odkazuje na sedemznakový priečinok na karte, napríklad `!Azebra00`. Odpoveď používa tvar `!B<znak>000000`, napríklad `!Bc000000`. Karta môže obsahovať koreňový súbor `Version.txt`. Historické kópie môžu obsahovať text v kódovaní GB18030. Zachovávajte veľkosť písmen v názvoch súborov.

[Syntetické testovacie príklady](tests/fixtures/README.md)

## Štruktúra projektu

| Priečinok | Obsah |
| --- | --- |
| `quincy_formats/` | Čítanie a zápis formátov, validácia, manifesty, záloha a obnova SD obsahu |
| `quincy_studio/` | Desktopové GUI, CLI, tvorba lekcií, zvuk, kreslenie a balenie projektov |
| `mobile/quincy_mobile/` | Flutter aplikácia a natívne integrácie pre Android |
| `scripts/` | Príprava inštalátorov, modelov a lokálnych aktualizácií |
| `tests/` a `docs/` | Automatické testy, syntetické príklady a dokumentácia |

## Licencie a pôvod

Quincy Studio a Quincy Mobile nadväzujú na otvorenú špecifikáciu projektu AnykeyNL/Quincy od Richarda Garsthagena a ďalších prispievateľov. Kód projektu je pod licenciou Apache-2.0. Čistý zdrojový export používa syntetické príklady a pôvodné SD karty ostávajú súkromným referenčným materiálom.

Miestne binárne zostavy majú samostatné licenčné podklady pre modely a natívne knižnice. Verejné vydanie QuincyVision obsahuje oznámenia k modelu. Pred vydaním natívnych inštalátorov zostáva doložiť zodpovedajúce zdroje a podmienky distribúcie natívnych knižníc. Slovenská aktualizácia pôvodného obsahu je súčasťou súkromných testovacích balíkov.

[Licencia projektu](LICENSE) · [Licenčné oznámenia](THIRD_PARTY_NOTICES.md) · [Pôvodný projekt](https://github.com/AnykeyNL/Quincy)
