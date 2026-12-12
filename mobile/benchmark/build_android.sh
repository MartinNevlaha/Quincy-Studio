#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 3 ]]; then
    printf 'Usage: bash mobile/benchmark/build_android.sh ANDROID_SDK WORKSPACE KOTLIN_STDLIB_JAR\n' >&2
    exit 2
fi

sdk=$(realpath "$1")
workspace=$(realpath "$2")
kotlin=$(realpath "$3")
source_dir=$(dirname "$(realpath "$0")")
deps="$workspace/deps"
java="$workspace/java"
sdk_jar="$sdk/platforms/android-35/android.jar"
ndk="$sdk/ndk/27.1.12297006/build/cmake/android.toolchain.cmake"

mkdir -p "$java/classes"
unzip -p "$deps/onnxruntime-android-1.26.0.aar" classes.jar > "$java/onnxruntime.jar"
unzip -p "$deps/litert-2.1.4.aar" classes.jar > "$java/litert.jar"
javac --release 8 -classpath "$sdk_jar:$java/onnxruntime.jar:$java/litert.jar:$kotlin" \
    -d "$java/classes" "$source_dir/VisionBench.java"
jar cf "$java/bench-classes.jar" -C "$java/classes" quincy
"$sdk/build-tools/36.1.0/d8" --lib "$sdk_jar" --min-api 26 --output "$java/vision-bench.jar" \
    "$java/bench-classes.jar" "$java/onnxruntime.jar" "$java/litert.jar" "$kotlin" \
    > "$workspace/d8.log" 2>&1

for abi in x86_64 arm64-v8a; do
    mkdir -p "$java/jni-$abi"
    for lib in libonnxruntime.so libonnxruntime4j_jni.so; do
        unzip -p "$deps/onnxruntime-android-1.26.0.aar" "jni/$abi/$lib" > "$java/jni-$abi/$lib"
    done
    unzip -p "$deps/litert-2.1.4.aar" "jni/$abi/libLiteRt.so" > "$java/jni-$abi/libLiteRt.so"
    flags=()
    if [[ $abi == arm64-v8a ]]; then
        flags+=(-DANDROID_SUPPORT_FLEXIBLE_PAGE_SIZES=ON '-DCMAKE_EXE_LINKER_FLAGS=-Wl,-z,max-page-size=16384 -Wl,-z,common-page-size=16384')
    fi
    cmake -S "$deps/whisper.cpp-1.8.2" -B "$workspace/whisper-$abi" -G Ninja \
        -DCMAKE_TOOLCHAIN_FILE="$ndk" -DANDROID_ABI="$abi" -DANDROID_PLATFORM=android-24 \
        -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DGGML_NATIVE=OFF \
        -DGGML_OPENMP=OFF -DWHISPER_BUILD_TESTS=OFF "${flags[@]}"
    cmake --build "$workspace/whisper-$abi" --target whisper-cli
done
