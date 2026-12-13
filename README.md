# Quincy Studio SK a Quincy Mobile

<p align="center">
  <img src="mobile/quincy_mobile/assets/quincy_mascot.png" alt="Maskot Quincy Mobile kreslí hviezdu ceruzkou" width="300">
</p>

**Quincy Studio SK** je aplikácia pre Windows a Linux na tvorbu slovenských lekcií a kartičiek pre kresliaceho robota Landzo Quincy. **Quincy Mobile** je aplikácia pre Android, v ktorej deti vyfarbujú, hrajú sa s písmenami a číslami alebo skúšajú rozpoznávanie kresieb.

Po dokončení inštalácie fungujú lekcie, kartičky, slovenský hlas a rozpoznávanie kresieb priamo v počítači bez účtu a internetu. Plné balíky 1.0.1 potrebujú počas inštalácie pripojenie na stiahnutie modelov pre samostatné kartičky.

[Inštalácia](#inštalácia) · [Aktualizácie](#aktualizácie-studia) · [Kartičky](#kartičky-vo-verzii-101) · [Prvá lekcia](#prvá-lekcia-pre-robota) · [Slovenčina na SD karte](#inštalácia-slovenčiny-do-robota) · [Android](#quincy-mobile-na-androide) · [Pre vývojárov](#spustenie-zo-zdrojov)

## Inštalácia

V **Quincy Studio 1.0.1** sú na úvode aj v ponuke **Inštalácia** voľby **Nainštalovať slovenčinu** a **Nainštalovať Quincy Mobile**. Oba balíky obsahujú slovenskú sadu pre robota, podpísaný Quincy Mobile 1.0.1, modely na kreslenie a rozpoznávanie aj hlas Lili.

- **Windows x64** · [Stiahnuť plný EXE](https://github.com/MartinNevlaha/Quincy-Studio/releases/download/v1.0.1/Quincy-Studio-1.0.1-Full-Setup-x64.exe). Spustite inštalátor. Pri inštalácii si stiahne Python a knižnice.
- **Ubuntu 24.04 amd64** · [Stiahnuť plný DEB](https://github.com/MartinNevlaha/Quincy-Studio/releases/download/v1.0.1/Quincy-Studio-1.0.1-Full-amd64.deb). Nainštalujte ho správcom balíkov a spustite Quincy Studio z ponuky aplikácií. Pri prvom spustení sa stiahnu knižnice.

Po úvodnom nastavení funguje rozpoznávanie, kreslenie a hlas aj bez internetu.
[Všetky súbory vydania](https://github.com/MartinNevlaha/Quincy-Studio/releases/tag/v1.0.1) · [Spustenie zo zdrojov](QUINCYVISION.md)

## Aktualizácie Studia

V Studiu zvoľte **Pomocník → Skontrolovať aktualizácie…** alebo počkajte na automatickú kontrolu pri spustení. Po stiahnutí zatvorte Studio a spustite EXE vo Windows alebo nainštalujte DEB v Ubuntu. [Vydanie 1.0.1](https://github.com/MartinNevlaha/Quincy-Studio/releases/tag/v1.0.1)

### Oprava šumu v slovenskej sade

Studio 1.0.1 opravuje zvuk pri nabíjaní, zapnutí, kreslení a hláskovaní. Inštalácia aplikácie sama obsah SD karty nemení.

1. Pripojte podporovanú kartu Quincy 117 a počkajte, kým Studio overí zálohu. Pri staršej slovenskej sade môže kontrola označiť až 588 súborov kódom `SND_SAMPLE_RANGE`.
2. Vyberte **Pamäťová karta → Nainštalovať slovenčinu**. Skontrolujte cieľ a počet zmien. Pri prechode z verejnej sady 1.0.0 sa vymenia iba zvuky. Ak Studio hlási, že slovenčina je aktuálna, ďalší zápis netreba.
3. Po dokončení kartu bezpečne vysuňte. Pri nabíjaní má robot povedať „Spúšťam režim nabíjania.“

Vlastné staršie lekcie a kartičky preneste z pôvodného súboru `.quincy` cez **Vybrať lekciu…**. Studio pri prenose prevedie nahrávky pre robota a ponechá zdrojový balík bez zmien.

## Kartičky vo verzii 1.0.1

Plný inštalátor 1.0.1 stiahne z [Hugging Face](https://huggingface.co/manishdashsharma/flux2-klein-4b-gguf/tree/37899b123f28719962abcbd2a259eef6fd28c787) FLUX.2 Klein 4B Q4, textový model Qwen3 a VAE. Spolu majú 4,98 GB. Program na generovanie sa stiahne z [vydania stable-diffusion.cpp](https://github.com/leejet/stable-diffusion.cpp/releases/tag/master-1239-786ac39). Staršie balíky 0.9.7 výber zo štyroch návrhov neobsahujú.

1. Na úvode kliknite na **Vytvoriť kartičku**. Zadajte napríklad **Mikuláš**.
2. V poli **Načítať FLUX na** vyberte CPU alebo dostupnú grafickú kartu s podporou Vulkan. Kliknite na **Vygenerovať 4 návrhy**. Náhľady ukazujú skutočné ťahy robota.
3. Vyberte návrh. V časti **Slovenský hlas · Lili** si cez **Prehrať** môžete vypočuť všetky nahrávky vybraného návrhu. Tlačidlom **Vygenerovať nové návrhy** získate ďalšiu štvoricu.
4. Zvoľte priečinok v počítači a kliknite na **Uložiť kartičku**. Vznikne balík `karticka.quincy` s QR kódmi v priečinku kartičky. Pôvodnú SD kartu na vytvorenie kartičky nepotrebujete.

Studio rozdelí nové kresby na najviac desať krokov. Každý krok má vlastný slovenský pokyn, kresbu a čakanie na tlačidlo robota. Dlhý obrys môže pokračovať v ďalšom kroku.

## Hláskovanie na kartičkách

Po kreslení priložte písmená v poradí. Pri názve **had** priložte postupne **H → A → D**. Po každom správnom písmene robot prehrá pokyn a napíše písmeno pod obrázok. Po chybnej odpovedi alebo pomôcke zostane pri tom istom písmene. Pri slove **mačka** použite **M → A → C → K → A**. Na papieri vznikne **MAČKA**. Kartičku A použite dvakrát. Medzery sa nevyžadujú.

Vytlačte `qr.svg` z priečinka novej kartičky. Má jeden kód na spustenie a samostatný kód pre každé potrebné písmeno bez diakritiky. V simulátore Studia použite **Tlačidlo robota**, potom vyberte písmeno v časti **Kartička s odpoveďou** a stlačte **Priložiť kartičku**. Dostupná je aj **Pomôcka**.

Pri lekcii otvorte pracovný list. QR kód **Spusti lekciu** zachováva otázky k obrázkom. Na hláskovanie použite QR konkrétneho obrázka a kartičky s písmenami z posledných strán pracovného listu.

Staršie balíky si zachovajú pôvodný priebeh. Ak sa celá kresba prehráva naraz alebo sa píše iba prvé písmeno, vytvorte novú kartičku alebo lekciu, preneste ju na pracovnú kópiu SD karty a použite nový QR kód.

V Quincy Mobile 1.0.1 otvorte **Pre dospelých → Otvoriť galériu → Importovať .quincy**. Klepnite na **Simulovať ťahy** a po každom pokyne na **Ďalší krok**. Hláskovanie spustíte cez **Hláskovať názov obrázka**. [Návod pre Android](mobile/quincy_mobile/README.md)

## Prvá lekcia pre robota

1. Na úvodnej obrazovke Studia kliknite na **Vytvoriť lekciu**. Zadajte tému, napríklad **Ovocie**, a nastavte vek a trvanie.
2. Kliknite na **Vytvoriť a uložiť lekciu…** a vyberte miesto v počítači. Pri bežnom exporte môžete pole **Pôvodná SD karta** nechať prázdne.
3. Studio hneď otvorí náhľad kresieb a zvukov. V náhľade otvoríte aj **Pracovný list** s QR kartičkami a **Omaľovánky**. Na prenos do robota použite súbor `lekcia.quincy` z priečinka lekcie.
4. Vložte SD kartu robota. Po jej pripojení v operačnom systéme ju Studio rozpozná podľa obsahu Quincy, skontroluje a uloží overenú zálohu do počítača. V časti **Pamäťová karta** nájdete tlačidlá **Otvoriť zálohu** a **Pracovať na kópii…**.
5. Kliknite na **Vybrať lekciu…**, otvorte exportovaný súbor `.quincy` a potvrďte zápis. Po hlásení o dokončení vysuňte kartu cez operačný systém. V robote potom môžete použiť príslušnú QR kartičku.

Samostatné kartičky Studio exportuje do nového podpriečinka a otvorí ich v rovnakom náhľade. Každý zvuk si môžete prehrať zvlášť. Tlačidlom **Spustiť simuláciu** spustíte celý scenár s otázkami a odpoveďami. Na skúšanie zápisu použite náhradnú kartu s kópiou pôvodného obsahu.

## Inštalácia slovenčiny do robota

Miestna slovenská sada podporuje **kompatibilnú anglickú SD kartu Quincy s obsahom verzie `117`**. Aktualizuje systémové hlášky, výučbové lekcie a 26 úloh hláskovania. Obsahuje 588 zvukových klipov hlasu Lili.

1. Otvorte **Pamäťová karta** a počkajte na dokončenie kontroly a zálohy. Pri práci s originálom odporúčame vybrať **Pracovať na kópii…**.
2. Na úvode alebo na stránke pamäťovej karty kliknite na **Nainštalovať slovenčinu**. Studio overí verziu a obsah konkrétnej karty alebo kópie.
3. V okne pred zápisom skontrolujte cieľ, počet pridaných a prepísaných súborov a cestu k zálohe. Ak skúšate inštaláciu v počítači, cieľ má byť **Priečinok**. Potvrďte iba zamýšľaný cieľ.
4. Po úspešnom zápise na fyzickú kartu ju bezpečne vysuňte a vložte do robota. Zmeny v pracovnej kópii zostávajú v počítači.

Aktualizácia zachováva rozloženie pôvodných QR kartičiek aj súbor `Version.txt`. Pri písmenách s diakritikou sa v úlohách používa pôvodná QR kartička základného písmena. Pri **Č** dieťa napríklad priloží kartičku **C** a slovenská kresba písmena obsahuje mäkčeň. Skúška prehrávania a QR kartičiek na fyzickom robote zostáva otvorená.

## Správa SD karty a zálohy

Ak je v Linuxe pripojená jediná fyzická karta Quincy, Studio ju vyberie automaticky. Pripojený obraz karty sa v zozname zobrazí samostatne a môžete ho vybrať ručne. Výsledok kontroly obsahuje cestu ku karte aj k overenej zálohe.

Pri vytváraní kópie môže Studio rozpoznať nesprávne vnorené priečinky kartičiek jablka a včely aj chýbajúcu zátvorku v programe ZOO. Opravu ponúkne len pre novú pracovnú kópiu. Po oprave vytvorí aj jej overenú zálohu.

| Situácia | Čo urobiť |
| --- | --- |
| Karta sa v Studiu nezobrazila | Skontrolujte, či ju vidí správca súborov operačného systému. Studio automaticky rozpoznáva pripojené FAT zväzky so štruktúrou Quincy. Vlastnú kópiu otvoríte cez **Pamäťová karta → Vybrať priečinok…**. |
| Našlo sa viac kariet Quincy | Vyberte správnu kartu zo zoznamu a počkajte na jej zálohu. |
| Karta je chránená proti zápisu | Studio ju môže skontrolovať a zálohovať. Pred zápisom odpojte kartu, uvoľnite ochranu proti zápisu na adaptéri a pripojte ju znova. |
| Chcete sa vrátiť k obsahu zo zálohy | Vyberte cieľovú kartu a overenú zálohu. Otvorte **Pamäťová karta → Ručná správa karty → Obnoviť zo zálohy**. Studio najskôr zálohuje aktuálny stav. Potom vráti súbory zo zvolenej zálohy a ponechá súbory pridané neskôr. |
| Studio hlási, že slovenčina pre túto kartu nesedí | Skontrolujte vydanie obsahu. Sada je pripravená pre podporovanú anglickú kartu `117`. |

Pri bežnom zápise Studio zobrazí plán zmien a pred potvrdením skontroluje zálohu. Ručná správa umožňuje samostatnú kontrolu karty, zálohovanie, skúšobný zápis a obnovu. Záloha obsahuje manifest s kontrolnými súčtami SHA-256.

## Quincy Mobile na Androide

V Studiu kliknite na **Úvod → Nainštalovať Quincy Mobile**. Počítač a telefón pripojte k rovnakej miestnej sieti a kliknite na **Zobraziť QR kód**. Naskenujte ho telefónom a nechajte okno otvorené až do skončenia prenosu. Zdieľanie vypnete zatvorením okna. Na prenos káblom použite **Uložiť APK…**. Podporované sú zariadenia ARM64 s Androidom 8 alebo novším.

V telefóne otvorte **[Stiahnuť Quincy Mobile pre Android](https://github.com/MartinNevlaha/Quincy-Studio/releases/download/quincy-mobile-1.0.1/Quincy-Mobile-Android.apk)** a nainštalujte stiahnutý súbor. Ak ste na PC, naskenujte QR kód fotoaparátom telefónu. [Návod pre telefón a tablet](mobile/quincy_mobile/README.md#inštalácia-do-telefónu-alebo-tabletu)

<img src="docs/media/quincy-mobile-android-qr.png" alt="QR kód na stiahnutie Quincy Mobile" width="220">

- **Vyfarbuj** otvorí omaľovánky priamo v aplikácii.
- **Zahraj sa** ponúka úlohy s písmenami a číslami. Hra prispôsobuje náročnosť veku a postup ukladá v zariadení.
- **Ukáž kresbu** skúsi pomenovať obrázok z fotoaparátu alebo súboru. Pri neistote to oznámi.
- **Pre dospelých** otvorí galériu a hlasové nástroje. V galérii môžete simulovať kreslenie, prehrávať zvuky zo súboru `.quincy` aj uložiť pôvodný balík. Hlasové nástroje prepíšu slovenskú nahrávku do textu a Lili dokáže prepis prečítať.

Aktualizujte iba aplikáciou s rovnakým podpisom. Verejná APK 1.0.1 aktualizuje verejné verzie 0.3.2, 0.3.3 a 1.0.0. Ak máte testovaciu verziu, použite aktualizáciu s rovnakým testovacím podpisom. Odinštalovaním by ste mohli stratiť galériu aj postup v hrách.

Na presun lekcie do telefónu preneste súbor `.quincy` a otvorte ho v galérii Quincy Mobile. Správu SD karty robota nájdete v desktopovom Studiu.

[Návod Quincy Mobile](mobile/quincy_mobile/README.md)

## Lokálne modely a overenie

- **QuincyVision v1 pre desktop** spracúva sivý vstup 64 × 64 a rozlišuje 345 kategórií. Prvý odhad bol správny pri **83,68 %** z 56 156 odložených kresieb QuickDraw. Po oprave vykresľovania Studio správne rozpoznalo **12 z 19** motívov z pôvodnej anglickej SD karty.
- **QuincyVision pre fotografie** sa dotrénoval na 10 268 reálnych snímkach. V nezávislej skúške desktop zobrazil správny názov pri **82 z 98 odfotených kresieb (83,7 %)**. [Výsledky, rozdelenie dát a neistota](docs/validation/quincyvision-photo-0.9.4/VYSLEDKY.md)
- **QuincyVision pre Android** používa samostatnú ilustrátorskú verziu s rozlíšením 32 × 32 vo formáte INT8 pre LiteRT. **KInIT Whisper Tiny SK** prepisuje slovenskú reč priamo v zariadení.
- **Piper Lili** vytvára slovenský hlas lokálne. Studio ho pre robota ukladá ako mono PCM s frekvenciou 16 kHz.

Zápis lekcie a slovenskej aktualizácie bol overený bez siete na Linuxe s obrazom FAT32 a vo Windows Qt pod Wine so simulovanou kartou. Androidový hlas prešiel skúškou v emulátore x86_64 v režime lietadlo. Správanie na fyzickom robote a automatická detekcia fyzickej čítačky na natívnom Windows zostávajú na samostatné overenie. [Hardvérový protokol](docs/hardware-validation.md)

## Spustenie zo zdrojov

Pri spustení zo zdrojov uložte [sadu pre obsah verzie 117](https://github.com/MartinNevlaha/Quincy-Studio/releases/download/v1.0.1/Quincy-Slovak.quincy) do `models/sd-localization/Quincy-Slovak.quincy`. Pre miestne zdieľanie uložte [podpísanú APK](https://github.com/MartinNevlaha/Quincy-Studio/releases/download/quincy-mobile-1.0.1/Quincy-Mobile-Android.apk) do `mobile/Quincy-Mobile-arm64.apk`. Plné inštalátory už obsahujú obidva súbory.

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

[Príprava offline desktopových balíkov](docs/distribution.md) · [Zostavenie pre Android](mobile/quincy_mobile/BUILD.md)

## Formáty robota

| Formát | Rozloženie |
| --- | --- |
| `.ias` | ASCII program kartičky, typicky `01.ias` v priečinku kartičky. `P` prehrá zvuk, `D` vykoná kresbu, `C` očakáva odpoveď. Vetvy `a`, `b`, `c` a `e` nesú zvuk správnej odpovede, zvuk nesprávnej odpovede, kresbu odpovede a pomôcku. |
| `.snd` | Zvuk bez hlavičky, mono pri 16 000 Hz. Quincy 117 používa 12-bitové vzorky bez znamienka (0 až 4095, ticho 2048) v 16-bitových slovách little-endian. Priamy zápis bežného PCM16 so znamienkom spôsobuje šum. |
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

Verejná jazyková sada obsahuje nové nahrávky hlasu Lili, písmená Studia a údaje na kontrolu kompatibility. Pôvodné programy aj kresby robota zostávajú v počítači používateľa.

[Licencia projektu](LICENSE) · [Licenčné oznámenia](THIRD_PARTY_NOTICES.md) · [Pôvodný projekt](https://github.com/AnykeyNL/Quincy)
