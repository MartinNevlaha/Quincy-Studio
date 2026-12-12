# Quincy Mobile pre Android

Quincy Mobile je offline aplikácia s omaľovánkami, hrami a rozpoznávaním kresieb. Funguje na zariadeniach s Androidom 8.0 alebo novším. Balík ARM64 je určený pre kompatibilné telefóny a tablety. Variant x86_64 použite v emulátore.

[Návod pre Studio a SD kartu](../../README.md)

## Hry a kreslenie

- **Vyfarbuj** otvorí tri zabudované omaľovánky.
- **Zahraj sa** otvorí slovenské hry s číslami a písmenami. Náročnosť sa prispôsobuje veku a postup sa ukladá v zariadení.
- **Ukáž kresbu** otvorí obrázok zo súboru alebo z fotoaparátu. Pri neistom odhade aplikácia zobrazí stav neistoty.
- **Pre dospelých** otvorí galériu a hlasové nástroje.

Po cvičení s písmenom tlačidlo **Vypočuť** prečíta názov písmena a príklad slova. Pri **Š** zaznie napríklad *eš* a *šarkan*. [Názvy slovenských písmen](https://slovake.eu/grammar/pronunciation)

## Galéria a hlas

Preneste do telefónu lekciu `.quincy` exportovanú zo Studia. V galérii ju otvorte a vyberte kresbu, ktorú si chcete prezrieť. Galéria vie uložiť pôvodný balík cez systémový výber súborov.

- **Nahrať hlas** nahráva najviac 15 sekúnd a prepíše slovenskú reč priamo v zariadení.
- **Otvoriť zvukový súbor (WAV)** prijíma mono PCM16 pri 16 kHz a dĺžku od 0,25 do 15 sekúnd.
- **Prečítať prepis** prečíta text hlasom Lili. Text sa dá aj označiť a skopírovať.
- **Zastaviť čítanie** ukončí prehrávanie. Ukončí sa aj pri odchode z aplikácie.

Na nahrávanie aplikácia potrebuje povolenie mikrofónu. Zvuk nahrávky a syntézy spracúva v pamäti. Pri rozpoznávaní z fotoaparátu analyzuje náhľad a jeho pixely po analýze neuchováva. Manifest testovacej zostavy nemá povolenie na internet.

## Zostavenie pre Android

Použite Flutter 3.50.2, Android SDK 36, NDK 27.1.12297006, JDK 17, CMake a Ninja. Podľa návodu najprv pripravte overené závislosti Whisperu, hlasu Lili a modelu rozpoznávania. [Android benchmark](../benchmark/README.md) · [Príprava hlasu Lili](../../docs/distribution.md#príprava-nového-hlasu)

Z koreňa repozitára spustite prípravu natívnych knižníc a modelov. Skripty pri príprave overujú kontrolné súčty.

```bash
bash mobile/native_whisper/prepare_android.sh "$ANDROID_SDK_ROOT/ndk/27.1.12297006" \
  output/mobile-benchmark/deps/whisper.cpp-1.8.2 \
  output/mobile-benchmark/deps/ggml-kinit-tiny-sk-q5_1.bin \
  output/mobile-app/native
mkdir -p output/mobile-app/tts
curl -fL https://github.com/k2-fsa/sherpa-onnx/releases/download/v1.13.8/sherpa-onnx-1.13.8.aar \
  -o output/mobile-app/tts/sherpa-onnx-1.13.8.aar
bash mobile/prepare_piper_android.sh models/piper/sk_SK-lili-medium \
  output/mobile-app/tts/sherpa-onnx-1.13.8.aar
python3 mobile/prepare_vision_android.py
cd mobile/quincy_mobile
flutter pub get
flutter build apk --release --target-platform android-arm64,android-x64 --split-per-abi
```

Súbory `app-arm64-v8a-release.apk` a `app-x86_64-release.apk` nájdete v `build/app/outputs/flutter-apk`. Táto miestna zostava používa testovací podpis Androidu. Príprava rozpoznávania vyžaduje Python s `onnx` a overené modely, knižnicu a záznamy konverzie z Android benchmarku.

## Testy

V priečinku `mobile/quincy_mobile` spustite `flutter analyze` a `flutter test`. Čítačku WAV môžete overiť aj samostatne pomocou Javy.

```bash
javac -d /tmp/quincy-wav-test \
  android/app/src/main/java/sk/quincy/mobile/WavPcm.java \
  android/app/src/test/java/sk/quincy/mobile/WavPcmTest.java
java -cp /tmp/quincy-wav-test sk.quincy.mobile.WavPcmTest
```

## Modely a licencie

- Prepis používa **KInIT Whisper Tiny SK** v revízii `c37078505d84ae98246a277a8c410320ee4e8d19`. Váhy v GGML sú kvantizované na Q5_1 pre whisper.cpp v1.8.2. [Model Whisper](https://huggingface.co/kinit/whisper-tiny-sk) · [whisper.cpp](https://github.com/ggml-org/whisper.cpp/releases/tag/v1.8.2)
- Hlas **Piper Lili** používa sherpa-onnx 1.13.8 s eSpeak NG. Modelová karta uvádza pôvod slovenskej sady a základu Hi-Fi TTS. [Atribúcia hlasu](../../LICENSES/piper-voice.txt)
- **QuincyVision Mobile** používa ilustrátorský model 32 × 32 vo formáte INT8 pre LiteRT. Hlasové a obrazové modely sú súčasťou pripraveného APK.

Oznámenia k priloženým knižniciam a modelom sú v priečinku `assets/licenses` v zostave. [Licenčné podklady](../../THIRD_PARTY_NOTICES.md)
