# Offline Android benchmark

This Android command-line probe measures the same QuincyVision image model
through ONNX Runtime and LiteRT. It also measures Whisper.cpp on a fixed
subset of public Slovak speech. The tools use `adb` and run each model in a
separate Android process. They create a temporary directory on the selected
device and clean it up after the run.

## Run the prepared benchmark

The prepared artifacts are in `output/mobile-benchmark`. Both x86-64 and ARM64
runtimes are built. For the emulator run, start an x86-64 Android 15 AVD with
four virtual CPUs and 3 GiB of RAM. Use `adb devices -l` to find its serial
and turn on airplane mode. For a future phone run, connect and authorize the
physical device over USB and supply that serial explicitly. The benchmark
records airplane mode. It requires Android API 26 or higher.

```bash
python3 -m mobile.benchmark.run_android vision \
  --serial DEVICE_SERIAL --report output/mobile-benchmark/vision-phone.json

python3 -m mobile.benchmark.run_android speech \
  --serial DEVICE_SERIAL --report output/mobile-benchmark/speech-phone.json \
  --speech-model output/mobile-benchmark/deps/ggml-kinit-tiny-sk-q5_1.bin \
  --speech-model output/mobile-benchmark/deps/ggml-kinit-base-sk-q5_1.bin
```

Leave the phone idle during measurement. Vision reports session creation,
first call, median and 95th-percentile latency after warmup. Its input tensors
are prepared locally ahead of time, and both Java runtimes reuse preallocated
input and output buffers. INT8 models use float I/O, so the timed calls include
quantizing the input and dequantizing the output. Camera decoding, image
preparation and the Flutter UI are outside those timings. Vision memory
includes PSS before and after session creation and peak RSS for the Android
process. Speech reports wall-clock time from a cold process, model load time,
real-time factor and peak RSS. The same 12 clips are used with each speech model.
Use `--audio-context 768` to reproduce the short-clip Whisper comparison.

## Rebuild or prepare inputs

The build uses Android platform 35, build-tools 36.1.0, NDK 27.1.12297006,
JDK 17, CMake and Ninja. Place ONNX Runtime Android 1.26.0, LiteRT 2.1.4 and
the Whisper.cpp v1.8.2 source tree in `output/mobile-benchmark/deps` as named
in the script. Supply the Android SDK and the Kotlin standard library JAR
when running the build script.

```bash
bash mobile/benchmark/build_android.sh \
  "$ANDROID_HOME" output/mobile-benchmark /path/to/kotlin-stdlib.jar

python3 -m mobile.benchmark.prepare_vision fixtures output/mobile-benchmark/assets
python3 -m mobile.benchmark.prepare_vision onnx output/mobile-benchmark/assets

output/mobile-benchmark/tf-env/bin/python -m mobile.benchmark.prepare_vision \
  tflite output/mobile-benchmark/assets
output/mobile-benchmark/tf-env/bin/python -m mobile.benchmark.prepare_vision \
  verify output/mobile-benchmark/assets

python3 -m mobile.benchmark.prepare_audio \
  output/mobile-benchmark/deps/fleurs/test.tar.gz \
  output/mobile-benchmark/deps/fleurs/test.tsv \
  output/mobile-benchmark/assets/speech
```

The LiteRT converter was tested with TensorFlow CPU 2.20. The test corpus is
Google FLEURS `sk_sk` at revision `70bb2e84b976b7e960aa89f1c648e09c59f894dd`.
Its float WAV is converted to 16 kHz, mono, signed PCM. The clip manifest
retains the original sentence IDs and references. FLEURS is also a source in
KInIT's training corpus, and the model card does not identify which FLEURS
partitions were used. Treat WER here as a check of the Android transcription
pipeline. Use an independent speech set to estimate generalization.

[FLEURS dataset and license](https://huggingface.co/datasets/google/fleurs) ·
[KInIT Tiny SK model](https://huggingface.co/kinit/whisper-tiny-sk) ·
[KInIT Base SK model](https://huggingface.co/kinit/whisper-base-sk)
