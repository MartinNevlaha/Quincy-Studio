# Zostavenie Quincy Mobile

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

Súbory `app-arm64-v8a-release.apk` a `app-x86_64-release.apk` nájdete v `build/app/outputs/flutter-apk`. Lokálny Flutter build používa testovací podpis. Verejné vydanie má samostatný produkčný podpis. Príprava rozpoznávania vyžaduje Python s `onnx` a overené modely, knižnicu a záznamy konverzie z Android benchmarku.

### Model verzie 1.0.0

Na reprodukciu verejného balíka použite model a kalibráciu z APK tejto
verzie. Skript `prepare_vision_android.py` zároveň pripravuje závislosť LiteRT.
Príkazy spustite z koreňa repozitára po príprave modelu a pred `flutter build`.

```bash
curl -fL https://github.com/MartinNevlaha/Quincy-Studio/releases/download/quincy-mobile-1.0.0/Quincy-Mobile-Android.apk -o /tmp/Quincy-Mobile-Android.apk
assets=mobile/quincy_mobile/android/app/src/main/assets/vision
unzip -p /tmp/Quincy-Mobile-Android.apk assets/vision/model.tflite > "$assets/model.tflite"
unzip -p /tmp/Quincy-Mobile-Android.apk assets/vision/calibration.json > "$assets/calibration.json"
```

[Zdrojové podklady natívnych knižníc](https://github.com/MartinNevlaha/Quincy-Studio/releases/download/quincy-mobile-1.0.0/Quincy-Mobile-Native-Sources.tar)

## Testy

V priečinku `mobile/quincy_mobile` spustite `flutter analyze` a `flutter test`. Čítačku WAV môžete overiť aj samostatne pomocou Javy.

```bash
javac -d /tmp/quincy-wav-test \
  android/app/src/main/java/sk/quincy/mobile/WavPcm.java \
  android/app/src/test/java/sk/quincy/mobile/WavPcmTest.java
java -cp /tmp/quincy-wav-test sk.quincy.mobile.WavPcmTest
```
