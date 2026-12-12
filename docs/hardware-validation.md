# Overenie na hardvéri — Landzo Quincy + Quincy Studio SK

**Stav:** `HARDWARE_VALIDATION_PENDING` pre každý test nižšie.
**Vytvorené:** 2026-11-27 · **Workflow:** `spec-quincy-studio-sk` · **Úloha:** Task 8
**Východisko:** `docs/plans/quincy-studio-sk-design.md §13`, ADR-003, ADR-006, `README.md`.

Tento dokument je **postup fyzického testu na robote**, nie vyhlásenie, že niečo
funguje. Robot v čase písania nie je k dispozícii — všetky tvrdenia o správaní
firmvéru sú preto označené `HARDWARE_VALIDATION_PENDING` a musia byť nahradené
konkrétnym dôkazom (foto/video, hash karty, dátum, osoba), až kým test prebehne.
Kód ani dokumentácia nesmú prezentovať odhad ako overený fakt.

---

## 0. Bezpečnostné upozornenie (čítať pred prvým zápisom)

> **NEZAPISUJTE na pôvodnú kartu dodanú s robotom.** Je to jediná známa kópia
> originálneho obsahu (5 jazykov, zdroj QR kariet, neznáma licencia obsahu) a
> dá sa nenávratne zničiť. Všetky testy vykonávajte na **náhradnej carte**
> (napr. nová 4–16 GB karta FAT32), ktorú môžete bez obáv prepísať.

Pravidlá pre každý zápis:

1. **Záloha najprv:** `scan → backup (SHA-256 manifest) → validate → dry-run → verified write`.
   Záloha musí byť overená (`verify_manifest` musí byť `OK`) a uložená mimo karty.
2. **Predvolený je suchý beh:** `build_sd_image(..., dry_run=True)` nič nezapisuje.
   Reálny zápis vyžaduje explicitné `dry_run=False` **a** overenú zálohu; bez nej
   `write_content_set` odmietne zápis. Nikdy nepoužívajte `allow_unverified=True`
   na fyzickej karte (je to iba úniková cesta pre testy).
3. **Žiadne mazanie:** nástroj prepisuje/opravuje súbory z manifestu, ale nikdy
   neodstraňuje cudzie súbory na karte. Po zápise znova overte hash.
4. **Odpojiť bezpečne:** po každom zápise použiť „Bezpečne odpojiť", až potom
   vložiť kartu do robota; pred ďalším zápisom znova pripojiť a skenovať.
5. **Jeden faktor naraz:** nemeniť obsah, QR karty a firmware súčasne. Firmware
   sa v tomto projekte nemení vôbec.

---

## 1. Postupný rollout (staged rollout checklist)

| # | Krok |Čo sa overuje | Kritérium na pokračovanie |
|---|------|--------------|---------------------------|
| 1 | Urobte byte-for-byte zálohu náhradnej karty (vrátane `manifest.json`) a overte ju. | `backup_sd_image` + `verify_manifest` | `manifest_ok == True`; záloha je na inom disku ako karta |
| 2 | Vytvorte **jednu** testovaciu kartu s novým 7-znakovým ID (`!Atest000`) a krátkym `.snd` (< 5 s). | Test HV-1, HV-2, HV-4 | Robot kartu rozpozná a prehrá zvuk bez chyby |
| 3 | Rozšírte na **malú sadu** 3–5 kariet s `!A` aj `!B` QR (test HV-5) a jednou kresbou (test HV-8). | HV-3, HV-5, HV-8 | Všetky karty sa spustia, žiadne zaseknutie, kresba zostáva v plátne |
| 4 | Na zálohovanú kartu nahrajte **celú SK sadu** vygenerovanú cez `build_sd_image`. | HV-1…HV-8 | Žiadna chyba validácie; po zápise `verify_manifest` = OK |
| 5 | Vymeňte kartu za **EN obraz** (`SD_en`) a overte, že ide o úplne iný obraz, nie o prepínač. | ADR-003 | Robot reaguje na EN karty podľa EN hlasu; SK karty fungujú po opätovnom vložení `SD_sk` |
| 6 | Zaznamenajte výsledky do tabuľky nižšie a až potom vyhláste sadu za použiteľnú. | audit | Každý test má dôkaz a status už nie je `HARDWARE_VALIDATION_PENDING` |

Ak ktorýkoľvek krok zlyhá: **zastavte**, obnovte kartu zo zálohy
(`restore_sd_image`), preskočte ďalšie testy a riešte fallback v príslušnej
sekcii. Neopakujte zápis na rovnakú kartu bez novej zálohy.

Referenčná sada Ovocie
obsahuje tri karty vytvorené pomocou FLUX a Piper, tlačiteľné QR kódy a
SHA-256 manifest. Jej kompletný lokálny obraz prešiel suchým behom, zápisom
do dočasného priečinka a kontrolou všetkých 124 súborov. Fyzické overenie
ostáva otvorené pre všetky testy HV-1 až HV-8.

Na virtuálnom FAT32 obraze prešiel aj celý postup HV-6 pre zabalené Linux CLI.
Suchý beh a pokus bez zálohy zachovali odtlačok celého obrazu. Po overenom
zápise a obnove sa zhodoval obsah všetkých 125 súborov vrátane používateľskej
poznámky. Laboratórny protokol HV-6

Pre HV-1, HV-3, HV-4 a HV-8 je pripravená samostatná sada 12 diagnostických
kariet. Obsahuje krátky úvod, štyri presné dĺžky audio klipov, porovnateľné
varianty `B:` a jedno- a viacsegmentovú kresbu. Laboratórna skúška
zostavenia spoločného SD obrazu so sadou Ovocie overila všetkých 150 súborov.
Diagnostické karty a priebeh skúšok

Pre krok 5 je pripravená dvojica SK/EN kariet s rovnakou kresbou a rozdielnym
hlasom. Zabalené CLI overilo samostatné obrazy `SD_sk` a `SD_en` v lokálnych
priečinkoch. Výmenu náhradných kariet na robote ešte treba vykonať.
Podklady ku skúške výmeny

---

## 2. Register testov (design §13)

### HV-1 — Nové 7-znakové názvy priečinkov a generované sady kariet

- **Prerekvizita:** náhradná karta so zálohou; `build_sd_image` vygeneroval sadu s
  priečinkom `skalph0` (7 znakov) a súborom `01.ias`; overený manifest.
- **Kroky:**
  1. Skontrolujte na PC, že `SD_sk/skalph0/01.ias` existuje a prejde `validate_content_set`.
  2. Suchý zápis (`dry_run=True`) → skontrolujte hlásenie; potom zápis so zálohou.
  3. Vložte kartu do robota, zapnite ho a nahrajte kartu `!Askalph0` (vytlačenú z QR payloadu).
  4. Spustite prvú lekciu a sledujte, či sa spustí hlas a kresba.
  5. Skúste nové ID `!Atest000` s krátkym úvodom a samostatné `!Abtnsolo`
     s minimálnym programom `{[B:]}`.
- **Očakávaný výsledok:** robot obe karty nájde, rozpozná ako karty a spustí ich
  program; žiadna chyba „card not found".
- **Kritériá úspechu / zlyhania:** pass = kartu rozpozná a program dobehne; fail =
  bez odozvy, chybové hlásenie, alebo robot kartu preskočí.
- **Fallback pri zlyhaní:** zvážte, že firmware má pevne daný zoznam ID. Skúste
  premenovať na ID existujúcej karty z originálnej sady (na náhradnej karte!) a
  otestujte znova. Ak ani to nepomôže, generované karty nie sú podporované →
  zdokumentovať ako blokér a vrátiť sa k úprave obsahu existujúcich kariet.
- **Stav:** `HARDWARE_VALIDATION_PENDING`

### HV-2 — Význam `Version.txt` pre vlastný obsah

Päť laboratórnych variantov s kartou `!Atest000` má zhodných 80 ostatných
súborov. Zabalené CLI overilo zálohu, suchý beh aj výsledok zápisu pre každý
variant. Obrazy a kontrolné súčty

- **Prerekvizita:** známy originálny obsah (`original_sd_english/Version.txt`,
  `test_sd_files/version.english.txt`): prvé číslo `117`, poznámka *„The program
  will check the content version."*; na generovanej karte je `Version.txt` presne
  takýmto názvom (veľké `V`) s obsahom `quincy-studio-sk 0.1`.
- **Kroky:**
  1. Spustite robot s originálnym `Version.txt` a zaznamenajte správanie (referencia).
  2. Nahrajte generovanú kartu s `Version.txt` a spustite ju.
  3. Opakujte s hodnotou `117` (zhodnou s originálom).
  4. Opakujte s odstráneným `Version.txt` (iba na náhradnej karte!) a s malým
     číslom (napr. `1`).
  5. Skontrolujte, či robot nevyžaduje presne určitý formát/číslo verzie.
- **Očakávaný výsledok:** `Version.txt` je voliteľný alebo prijíma ľubovoľnú
  hodnotu; prípadne robot ohlási presnú požiadavku na verziu.
- **Kritériá úspechu / zlyhania:** pass = generovaný obsah funguje s našou
  verziou; fail = robot odmietne spustiť kartu kvôli verziu.
- **Fallback pri zlyhaní:** nastaviť v `Version.txt` prvé číslo na hodnotu z
  originálu (`117`) a ponechať zvyšok ako komentár; ak to nestačí, skopírovať
  presný formát originálu vrátane dátumových riadkov a znova otestovať. Zmenu
  zaviesť do generátora `build_content` a zaznamenať ako ADR.
- **Stav:** `HARDWARE_VALIDATION_PENDING`

### HV-3 — Maximálna dĺžka/veľkosť prehrateľného `.snd`

- **Prerekvizita:** známe maximum zo sd kariet: `original_sd_chinese/carouse/S04.snd`
  = 19 857 824 B ≈ **10,3 min** pri 16 kHz/mono/16-bit; formát je bez hlavičky.
- **Kroky:**
  1. Použite pripravené klipy 30 s, 5 min a 620,557 s, ktoré obsahujú časové
     značky. Na porovnanie môžete použiť najdlhší pôvodný klip z vlastnej
     miestnej kópie kariet.
  2. Ku každému pripravte kartu s `{[P:/<id>/testN.snd][B:]}`.
  3. Spustite postupne a merajte, či sa celý klip prehrá do konca a či nastane
     oneskorenie/preskokenie na konci.
  4. Skúste aj veľkosť tesne nad maximom (napr. 11 min), ak karta má miesto.
- **Očakávaný výsledok:** aspoň 10,3 minútový klip sa prehrá bez prerušenia.
- **Kritériá úspechu / zlyhania:** pass = celý klip odznie; fail = skrátenie,
  zaseknutie, šum alebo reset robota.
- **Fallback pri zlyhaní:** zaviesť v generátore limit dĺžky (napr. 60 s na
  klip) a rozdeliť dlhý hlas na viac `.snd` súborov spájaných `P:` krokmi;
  aktualizovať `validate_content_set` o kontrolu maximálnej dĺžky.
- **Stav:** `HARDWARE_VALIDATION_PENDING`

### HV-4 — Význam `B:` (odhad: čakanie na tlačidlo)

- **Prerekvizita:** karta s `{[P:/<id>/kratky.snd][B:]}` a karta bez `B:` na porovnanie.
- **Kroky:**
  1. Spustite kartu s `B:` a sledujte, či sa po prehraní hlasu zastaví a čaká.
  2. Stlačte každé tlačidlo na robote zvlášť a zaznamenajte, ktoré pokračuje.
  3. Skúste `B:` bez `P:` a viacero `B:` za sebou.
  4. Porovnajte s kartou bez `B:`.
- **Očakávaný výsledok:** `B:` pozastaví program až do stlačenia tlačidla; ide
  o jedno tlačidlo (pravdepodobne „OK"/hlavné tlačidlo).
- **Kritériá úspechu / zlyhania:** pass = deterministické čakanie a pokračovanie;
  fail = program pokračuje sám, zasekne sa natrvalo alebo reaguje na iné tlačidlo.
- **Fallback pri zlyhaní:** ponechať `B:` iba na konci kroku (ako v generátore)
  a zdokumentovať presné tlačidlo; ak `B:` nefunguje vôbec, nahradiť ho
  predĺženým `.snd` (ticho na konci) a overiť, či to dáva rovnaký timing.
- **Stav:** `HARDWARE_VALIDATION_PENDING`

### HV-5 — Rozpoznanie vlastných tlačených QR kariet, `!B` slovník a SK diakritika

Scenár `!Aqrtest0` a hárok A4 obsahujú dve otázky a kódy v rozmeroch 30 a
50 mm. Na počítači sa dekódovali všetky kódy vrátane diagnostickej UTF-8 vzorky.
Scenár, tlač a záznam kontroly ·
Skúšobný balík ZIP

- **Prerekvizita:** vytlačené karty z `quincy_studio.qr.render` v reálnej veľkosti
  a kontraste; SK karta s `!Askalph0` a `!B` odpoveďami; romanizované odpovede
  (napr. `a` namiesto `á`) z `sk_answer_to_ascii`.
- **Kroky:**
  1. Načítajte `!A` kartu s novým ID a overte spustenie (pozri HV-1).
  2. Načítajte `!B` kartu s písmenom a s číslom z pôvodnej sady; potom s
     romanizovanou SK odpoveďou a s diakritikou priamo v payloade.
  3. Skúste rôzne veľkosti tlače (napr. 3 cm, 5 cm) a osvetlenie.
  4. Zaznamenajte, ktoré znaky `!B` prijíma (písmená, číslice, symboly).
- **Očakávaný výsledok:** `!A` aj `!B` karty sa rozpoznajú; SK diakritika sa v
  `!B` nevyžaduje (používa sa romanizácia).
- **Kritériá úspechu / zlyhania:** pass = spoľahlivé načítanie aspoň 3× za sebou;
  fail = nerozpoznanie, zámena odpovede, citlivé na veľkosť/osvetlenie.
- **Fallback pri zlyhaní:** zväčšiť QR kód a zvýšiť kontrast; použiť originálny
  tvar `!B<znak>000000`; ak diakritika funguje, zvážiť jej povolenie v
  `sk_answer_to_ascii`. Zmeny payloadu idú cez ADR-006.
- **Stav:** `HARDWARE_VALIDATION_PENDING`

### HV-6 — Zachovanie reálnej SD karty a správanie zápisu

- **Prerekvizita:** pôvodná karta **nebola** použitá; náhradná karta so zálohou;
  zaznamenané SHA-256 manifesty pred zápisom.
- **Kroky:**
  1. Skenujte kartu a porovnajte manifest s dôkazom o zálohe.
  2. Spustite suchý zápis a overte, že sa **nemení ani jeden bajt** na karte.
  3. Spustite zápis bez zálohy → očakávajte odmietnutie.
  4. Spustite zápis s overenou zálohou a overte hash po zápise.
  5. Obnovte zo zálohy a porovnajte bajty s pôvodným manifestom.
- **Očakávaný výsledok:** bez zálohy sa nepíše; so zálohou sa zapíše a overí;
  obnovenie vráti pôvodný obsah; pôvodná karta zostáva nedotknutá.
- **Kritériá úspechu / zlyhania:** pass = všetky kontroly zhody hashov; fail =
  akýkoľvek rozdiel, zmazaný cudzí súbor alebo zápis bez zálohy.
- **Fallback pri zlyhaní:** okamžite zastaviť, obnoviť zo zálohy, nechať kartu
  mimo robota a opraviť safety vrstvu (`write_content_set`) pred ďalším pokusom.
- **Stav:** `HARDWARE_VALIDATION_PENDING`

### HV-7 — Výslovnosť a kvalita reproduktora pri generovanom TTS

- **Prerekvizita:** klipy, ktoré prešli offline gate `SCHVÁLENÉ` (OmniVoice GPU
  primárny / Piper CPU fallback), vložené do sady; tichá miestnosť; nahrávanie
  zvuku z reproduktora telefónom.
- **Kroky:**
  1. Prehrajte Referenčný klip z originálnej sady a potom generovaný klip s
     rovnakým textom (napr. „Toto je jahoda.").
  2. Posúďte znateľnosť, výslovnosť diakritiky, rytmus a hlasitosť.
  3. Skontrolujte prevzorkovanie 24 kHz / 22,05 kHz → 16 kHz bez šumu.
  4. Otestujte hlas pri maximálnej a minimálnej hlasitosti robota.
- **Očakávaný výsledok:** slovenčina je zrozumiteľná, bez skreslenia a bez
  nechceného prízvuku; hlas znie primerane v detskom obsahu.
- **Kritériá úspechu / zlyhania:** pass = 3 nezávislí poslucháči rozumejú textu;
  fail = šum, skreslenie, nezrozumiteľné slovo alebo nevhodný hlas.
- **Fallback pri zlyhaní:** prepnúť na Piper `sk_SK-lili-medium`, prípadne
  nahradiť problematický klip ľudským nahrávaním + STT prepisom (kontroluje
  človek); regenerácia vždy vráti stav do `NESCHVÁLENÉ` a vyžaduje nové počúvanie.
- **Stav:** `HARDWARE_VALIDATION_PENDING`

### HV-8 — Sémantika segmentov PMD, „pen-down" a hranice plátna

- **Prerekvizita:** karta s jednossegmentovou kresbou (`PmdSegment` s 2–4
  bodmi), karta s viacerými segmentmi a kresba tesne pri okraji pracovnej
  plochy; uhly v pozorovanom rozsahu L 10–110°, R 70–170°.
- **Kroky:**
  1. Spustite jednossegmentovú kresbu a sledujte, či sa medzi bodmi kreslí
     spojitá čiara („pen-down") alebo sa ramena len presúvajú.
  2. Spustite viacsegmentovú kresbu a zistite, či sa medzi segmentami zdvíha
     pero („pen-up"), alebo vzniká nechcená čiara.
  3. Otestujte bod na okraji a bod tesne mimo rozsahu; sledujte limit/chybu.
  4. Porovnajte s referenčným `strawbe/S1.pmd` z originálnej sady.
- **Očakávaný výsledok:** segment = jedna súvislá čiara; medzi segmentami je
  zdvihnuté pero; mimo rozsahu sa robot nepoškodí a ohlási limit.
- **Kritériá úspechu / zlyhania:** pass = kresba zodpovedá simulátoru v
  `quincy_studio.gui`; fail = prerušované čiary, „divoké" ťahy preč z plátna,
  alebo mechanický doraz.
- **Fallback pri zlyhaní:** explicitne vkladať medzi segmenty „pen-up" bod (ak
  firmware taký mechanizmus má) alebo rozdeliť kresbu na viac kariet; doplniť
  `validate_pmd` o kontrolu okrajov; pri akomkoľvek náznaku dorazu **okamžite
  vypnúť** a kresbu na robote nespúšťať.
- **Stav:** `HARDWARE_VALIDATION_PENDING`

---

## 3. Záznam výsledkov

Kontrola dostupnosti 2026-12-10 cez `adb devices -l`, `lsblk -e 7` a
`lsusb` nenašla telefón, kartu SD ani pripojený robot. Výsledky emulátora
a samostatných ARM64 procesov sú uvedené pri mobilnej skúške.

| Test | Dátum | Karta / manifest hash | Dôkaz (foto/video) | Výsledok | Nový stav |
|------|-------|-----------------------|--------------------|----------|-----------|
| HV-1 | | | | PENDING | |
| HV-2 | | | | PENDING | |
| HV-3 | | | | PENDING | |
| HV-4 | | | | PENDING | |
| HV-5 | | | | PENDING | |
| HV-6 | | | | PENDING | |
| HV-7 | | | | PENDING | |
| HV-8 | | | | PENDING | |
| HV-9 | | | | PENDING | |
| Android ARM64 | | | | PENDING | |

Po úspešnom teste nahraďte `HARDWARE_VALIDATION_PENDING` v príslušnej sekcii
aj v kóde/ADR konkrétnym dôkazom (dátum, verzia firmvéru, hash karty). Ak test
zlyhá, ponechajte status `HARDWARE_VALIDATION_PENDING`, pridajte popis zlyhania
do „Fallback" a riešte zmenu cez nový ADR. **Až kým sa tak nestane, žiadny z
vyššie uvedených mechanizmov nie je považovaný za overený.**

## 4. Mobilný displej a referenčný telefón

**HV-9 · QR na displeji** má stav `HARDWARE_VALIDATION_PENDING`. Najskôr na
tom istom robote overte vytlačený kód z referenčnej sady. Potom otvorte rovnaký
kód na telefóne a porovnajte reakciu pri niekoľkých vzdialenostiach a úrovniach
jasu. Zaznamenajte model telefónu, jas, ID karty, počet úspešných snímaní a
krátky dôkaz. Zobrazenie kódov na snímanie robotom v mobilnej galérii čaká na
toto overenie.
Overené PNG s rovnakými kódmi ako na papieri

**Android ARM64** má stav `HARDWARE_VALIDATION_PENDING`. Na referenčnom telefóne
nainštalujte lokálne ARM64 APK, vypnite Wi-Fi aj mobilné dáta a otvorte aplikáciu
v režime lietadlo. Spravte skúšku s krátkou slovenskou vetou z mikrofónu,
prehrajte ju cez Piper a odfoťte známu testovaciu kresbu. Vyskúšajte aj
rozpoznávanie nezreteľnej kresby, galériu, export `.quincy` a uložený pokrok po
reštarte. Zaznamenajte model telefónu, Android API, RAM, čas prepisu a
rozpoznávania a pamäť podľa Android `dumpsys meminfo sk.quincy.mobile`.
Na obrazový a hlasový test použite verejnú ukážku alebo nahrávku dospelej osoby.
Výsledky laboratórnych skúšok Androidu

Na emulátore Android 15 x86_64 prešla slovenská nahrávka FLEURS aj cez
virtuálny mikrofón počas nahrávania v aplikácii. Zaznamenaný prepis dopĺňa
skúšky importu WAV. Laboratórny test mikrofónu
