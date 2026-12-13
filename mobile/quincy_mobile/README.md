# Quincy Mobile pre Android

Quincy Mobile je aplikácia na vyfarbovanie, hry a rozpoznávanie kresieb.
Funguje na telefónoch a tabletoch ARM64 s Androidom 8 alebo novším.

Verzia 1.0.1 pri prehrávaní v galérii rozpozná zvuk určený pre robota aj starší zvuk zo Studia. Už importované lekcie môžete používať ďalej.

## Inštalácia do telefónu alebo tabletu

1. V telefóne klepnite na **[Stiahnuť Quincy Mobile](https://github.com/MartinNevlaha/Quincy-Studio/releases/download/quincy-mobile-1.0.1/Quincy-Mobile-Android.apk)**. Ak čítate návod na počítači, otvorte v telefóne fotoaparát a namierte ho na QR kód.
2. Otvorte stiahnutý súbor `Quincy-Mobile-Android.apk` a klepnite na **Inštalovať**.
3. Ak si telefón vyžiada povolenie, klepnite na **Nastavenia** a pre tento prehliadač zapnite **Povoliť z tohto zdroja**. Vráťte sa na obrazovku inštalácie.

![QR kód na stiahnutie Quincy Mobile](../../docs/media/quincy-mobile-android-qr.png)

Po inštalácii otvorte aplikáciu **Quincy**. Vyfarbovanie, hry, hlas aj rozpoznávanie fungujú offline.
[Návod Androidu na inštaláciu aplikácie zo súboru](https://support.google.com/pixelphone/answer/7391672) · [Návod pre Studio a SD kartu](../../README.md)

## Hry a kreslenie

- **Vyfarbuj** otvorí tri zabudované omaľovánky.
- **Zahraj sa** otvorí slovenské hry s číslami a písmenami. Náročnosť sa prispôsobuje veku a postup sa ukladá v zariadení.
- **Ukáž kresbu** otvorí obrázok zo súboru alebo z fotoaparátu. Pri neistom odhade aplikácia zobrazí stav neistoty.
- **Pre dospelých** otvorí galériu a hlasové nástroje.

Po cvičení s písmenom tlačidlo **Vypočuť** prečíta názov písmena a príklad slova. Pri **Š** zaznie napríklad *eš* a *šarkan*. [Názvy slovenských písmen](https://slovake.eu/grammar/pronunciation)

## Galéria a hlas

V časti **Pre dospelých → Otvoriť galériu → Importovať .quincy** otvorte kartičku alebo lekciu zo Studia. Vyberte kresbu a klepnite na **Simulovať ťahy**. Pri kresbe rozdelenej do krokov sa prehrá príslušný pokyn a ceruzka sa na konci časti zastaví. Pokračujte cez **Ďalší krok**. Hotová časť zostane na papieri.

Simuláciu môžete pozastaviť, posunúť, zopakovať alebo zmeniť rýchlosť. Čas kreslenia je približný. V časti **Nahrávky** si môžete samostatne prehrať aj úvod, hádanku, pomôcku a odpoveď. Podporované sú zvuky Quincy do 120 sekúnd na nahrávku. Pri exporte zostáva pôvodný balík nedotknutý.

V **Galérii** vyberte obrázok z novej kartičky alebo lekcie zo Studia 1.0.1. Stlačte **Hláskovať názov obrázka**. Zo zobrazených písmen vyberajte ďalšie písmeno názvu. Tlačidlom **Pomôcka** si môžete nechať poradiť. Po každej správnej voľbe sa pod obrázkom dokreslí príslušné písmeno vrátane diakritiky. Pri **MAČKA** vyberte **M → A → C → K → A**. Staršie balíky s jedinou otázkou zachovajú pôvodný priebeh.

Aktualizujte iba aplikáciou s rovnakým podpisom. Verejná APK 1.0.1 aktualizuje verejné verzie 0.3.2, 0.3.3 a 1.0.0. Ak máte testovaciu verziu, použite aktualizáciu s rovnakým testovacím podpisom. Odinštalovaním by ste mohli stratiť galériu aj postup v hrách.

- **Nahrať hlas** nahráva najviac 15 sekúnd a prepíše slovenskú reč priamo v zariadení.
- **Otvoriť zvukový súbor (WAV)** prijíma mono PCM16 pri 16 kHz a dĺžku od 0,25 do 15 sekúnd.
- **Prečítať prepis** prečíta text hlasom Lili. Text sa dá aj označiť a skopírovať.
- **Zastaviť čítanie** ukončí prehrávanie. Ukončí sa aj pri odchode z aplikácie.

Na nahrávanie aplikácia potrebuje povolenie mikrofónu. Zvuk nahrávky a syntézy spracúva v pamäti. Pri rozpoznávaní z fotoaparátu analyzuje náhľad a jeho pixely po analýze neuchováva. Po inštalácii fungujú modely v zariadení.

## Modely a licencie

- Prepis používa **KInIT Whisper Tiny SK** v revízii `c37078505d84ae98246a277a8c410320ee4e8d19`. Váhy v GGML sú kvantizované na Q5_1 pre whisper.cpp v1.8.2. [Model Whisper](https://huggingface.co/kinit/whisper-tiny-sk) · [whisper.cpp](https://github.com/ggml-org/whisper.cpp/releases/tag/v1.8.2)
- Hlas **Piper Lili** používa sherpa-onnx 1.13.8 s eSpeak NG. Modelová karta uvádza pôvod slovenskej sady a základu Hi-Fi TTS. [Atribúcia hlasu](../../LICENSES/piper-voice.txt)
- **QuincyVision Mobile** používa ilustrátorský model 32 × 32 vo formáte INT8 pre LiteRT. Hlasové a obrazové modely sú súčasťou pripraveného APK.

Oznámenia k priloženým knižniciam a modelom sú v priečinku `assets/licenses` v zostave. [Licenčné podklady](../../THIRD_PARTY_NOTICES.md)

[Zostavenie a testy pre vývojárov](BUILD.md)
