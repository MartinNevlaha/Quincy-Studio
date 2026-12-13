# Licencie a pôvod komponentov Quincy

Quincy Studio a Quincy Mobile vychádzajú zo špecifikácie a nástrojov projektu
[AnykeyNL/Quincy](https://github.com/AnykeyNL/Quincy) od Richarda Garsthagena
a ďalších prispievateľov. Kód projektu je pod licenciou Apache-2.0 ([LICENSE](LICENSE)).
Quincy a Landzo sú označenia výrobku a jeho výrobcu. Quincy Studio je nezávislý projekt.

Zdrojový export obsahuje kód, vlastnú grafiku a syntetické testovacie dáta.
Baliace skripty berú natívne knižnice a modely zo samostatnej prípravy.
Licenčné texty sú v priečinku `LICENSES`. Desktop inštaluje oznámenia do
`_internal/licenses`, Android ich vkladá do `assets/licenses`.

| Komponent | Licencia, zdroj alebo atribúcia |
| --- | --- |
| Piper Lili medium (nové váhy) | Piper Voices deklaruje MIT. Slovenská sada OHF-Voice je CC0 podľa modelovej karty. Základ Hi-Fi TTS, čitateľka Cori Samuel, má atribúciu CC BY 4.0. [Podrobnosti](LICENSES/piper-voice.txt) |
| sherpa-onnx 1.13.8 | Kód Apache-2.0. Tento natívny runtime obsahuje eSpeak NG (GPL-3.0-or-later) a piper-phonemize. Licenciu kódu a podmienky distribúcie výsledného binárneho súboru treba posúdiť spoločne. [Zdroj a build](https://github.com/k2-fsa/sherpa-onnx/tree/v1.13.8) |
| eSpeak NG a piper-phonemize | Piny z receptu sherpa: [eSpeak NG](https://github.com/csukuangfj/espeak-ng/tree/ed530aa113046142eb5115cf2fc9157854d0ffe1), [piper-phonemize](https://github.com/csukuangfj/piper-phonemize/tree/f3ff95afc03640bc1399e113e83361192a2fafb4). Samotný zdroj piper-phonemize má MIT. |
| ONNX Runtime | MIT, vrátane oznámení o tranzitívnych knižniciach. [Zdroj](https://github.com/microsoft/onnxruntime) |
| Qt, PySide6 a Shiboken | Distribučná možnosť LGPL-3.0 pre použité moduly. Lokálne binárne zostavy používajú Qt/PySide 6.12.1 na Linuxe a 6.8.3 na Windows. Qt a FFmpeg sa načítavajú ako zdieľané knižnice. [Podmienky Qt](https://www.qt.io/development/open-source-lgpl-obligations) |
| FFmpeg | Qt multimédiá obsahujú zdieľaný FFmpeg pod LGPL-2.1-or-later. OpenCV môže navyše obsahovať vlastnú zostavu FFmpeg. [Podmienky FFmpeg](https://ffmpeg.org/legal.html) |
| Python, NumPy, SciPy, Pillow, OpenCV, qrcode, ReportLab a ďalšie | Texty z konkrétnych balíkov a natívny inventár patria do priečinka `desktop-runtime` v inštalovaných oznámeniach. |
| PyInstaller a NSIS | PyInstaller GPL s výnimkou pre generované aplikácie. NSIS používa zlib a ďalšie licencie podľa komponentu. [PyInstaller](https://pyinstaller.org/en/stable/license.html), [NSIS](https://nsis.sourceforge.io/License) |
| Microsoft Visual C++ Runtime (Windows) | Redist DLL sú súčasťou lokálnej zostavy. Zodpovedajúce oprávnenie na redistribúciu koncovým používateľom treba overiť. [Podmienky Microsoftu](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files) |
| QuincyVision 64 × 64 | Google Quick, Draw! CC BY 4.0, generované ilustrácie FLUX, Openclipart CC0 a inicializácia TorchVision ResNet-18 ImageNet-1K V1 ([BSD-3-Clause](LICENSES/torchvision-BSD-3-Clause.txt)). [Pôvod a úpravy](LICENSES/quincyvision-training-data.txt) |
| QuincyVision pre fotografie 224 × 224 | Google SigLIP 2 Base Apache-2.0, Meta Amateur Drawings MIT, doplnkové fotografie s pôvodnými licenciami a Quick, Draw! CC BY 4.0. [Pôvod váh, atribúcia a úpravy](LICENSES/quincyvision-photo.txt) |
| FLUX.2 Klein 4B Q4 | [Black Forest Labs](https://huggingface.co/black-forest-labs/FLUX.2-klein-4B), [kvantizovaný model, Qwen3 4B a VAE](https://huggingface.co/manishdashsharma/flux2-klein-4b-gguf/tree/37899b123f28719962abcbd2a259eef6fd28c787). Inštalátor sťahuje tri súbory z Hugging Face. |
| stable-diffusion.cpp | [Vydanie 786ac39](https://github.com/leejet/stable-diffusion.cpp/releases/tag/master-1239-786ac39). Texty licencií komponentov ostávajú pri programe v priečinku `flux-klein-4b/bin`. |
| QuincyDraw | Google Quick, Draw! CC BY 4.0 a ilustrácie generované FLUX. [Pôvod a úpravy](LICENSES/quincydraw-training-data.txt) |
| QuincyVision Mobile 32 × 32 | Samostatný INT8 model. Testy zahŕňali obrázky od OpenMoji a generované ilustrácie. [Atribúcia testovacích dát](LICENSES/quincyvision-mobile.txt) |
| Android Whisper | KInIT Whisper Tiny SK Apache-2.0. Konverzia na GGML a kvantizácia Q5_1 cez whisper.cpp (MIT). [Pôvod a úpravy](LICENSES/speech-model.txt) |
| Android Flutter a LiteRT | Flutter BSD-3-Clause, LiteRT Apache-2.0. Flutter pripája oznámenia balíkov v zostave `NOTICES.Z`. [Flutter](https://github.com/flutter/flutter/blob/master/LICENSE), [LiteRT](https://github.com/google-ai-edge/LiteRT) |
| Gradle Wrapper | Gradle 9.5.0, Apache-2.0. [Zdroj](https://github.com/gradle/gradle/tree/v9.5.0) |

Lokálne testovacie inštalátory nemajú pridelené povolenie na verejnú distribúciu.
Pred zverejnením natívnych inštalátorov treba doložiť zodpovedajúce zdroje,
konfigurácie a podmienky redistribúcie presných natívnych knižníc.

## Verejné balíky Studio 0.9.8

Balíky vytvorené cez `scripts/package_quincy_fresh.py` inštalujú potrebné knižnice z ich distribučných zdrojov pri prvom nastavení. Používajú slovenský hlas [Lili](LICENSES/piper-voice.txt). Sada pre obsah verzie 117 pridáva nové syntetické pokyny v slovenčine a písmená Studia. Kresby a programy dodané s robotom sa čítajú z miestnej zálohy používateľa.

Pribalený [Quincy Mobile 0.3.3](https://github.com/MartinNevlaha/Quincy-Studio/releases/tag/quincy-mobile-0.3.3) je verejný podpísaný súbor APK pre ARM64. Oznámenia obsahuje aj samotná aplikácia. K dispozícii sú [zdroje natívnych komponentov](https://github.com/MartinNevlaha/Quincy-Studio/releases/download/quincy-mobile-0.3.3/Quincy-Mobile-Native-Sources.tar) a [zdrojový kód verzie 0.3.3](https://github.com/MartinNevlaha/Quincy-Studio/tree/quincy-mobile-0.3.3/mobile/quincy_mobile).
