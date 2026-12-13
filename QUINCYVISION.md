# QuincyVision pre Quincy Studio

Desktopový model rozpoznáva motívy z kresieb v editore. Podporuje 345 kategórií a beží lokálne na CPU cez ONNX Runtime. Dotrénovaný ResNet-18 používa vstup 64 × 64. Oprava v editore zachováva jemnejšie čiary hustých PMD z pôvodnej SD karty.

## Spustenie na PC

Rozbaľte `Quincy-Studio-QuincyVision.zip` a v jeho priečinku spustite príkazy. Vo Windows použite `py -3` na vytvorenie prostredia a aktivujte ho cez `.venv\Scripts\Activate.ps1`.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[gui]' onnxruntime
python -m quincy_studio.gui.app
```

V editore vložte kresbu z projektu alebo importujte obrázok a stlačte **Rozpoznať motív**. Model sa načíta z `models/quincyvision/quincyvision-345.onnx`. Ak spúšťate zdrojový kód bez pribalených váh, skopírujte do tohto umiestnenia samostatný súbor `quincyvision-345.onnx` z vydania.

## Výsledky

Model pre fotografované kresby je súčasťou plných inštalátorov vo vydaní 0.9.4. V editore ho spustíte cez **Rozpoznať fotku…**. Pri spustení zo zdrojov vložte samostatný súbor `quincyvision-photo.onnx` do `models/quincyvision/`. [Vydanie a model](https://github.com/MartinNevlaha/Quincy-Studio/releases/tag/v0.9.4)

Na nezávislom teste fotografií zobrazil správny názov pri 82 z 98 kresieb. Prípady neistoty, pôvod snímok a porovnanie s predchádzajúcim modelom uvádza testovací protokol. [Výsledky fotografií](docs/validation/quincyvision-photo-0.9.4/VYSLEDKY.md) · [Licencie a pôvod fotografického modelu](LICENSES/quincyvision-photo.txt)

Na 56 156 odložených kresbách QuickDraw bola prvá odpoveď modelu správna v 83,68 % prípadov. Na 19 motívoch z anglickej SD karty sa po oprave vykreslenia správne zobrazilo 12 názvov. Pri dvoch kresbách Studio zobrazilo chybný názov a pri piatich sa zdržalo odpovede.

[Pôvod a atribúcia modelu](LICENSES/quincyvision-training-data.txt) · [Licencia východiskových váh](LICENSES/torchvision-BSD-3-Clause.txt)
