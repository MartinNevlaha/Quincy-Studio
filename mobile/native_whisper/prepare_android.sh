#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 4 ]]; then
    printf 'Usage: bash mobile/native_whisper/prepare_android.sh ANDROID_NDK WHISPER_SOURCE GGML_MODEL BUILD_OUTPUT\n' >&2
    exit 2
fi

ndk=$(realpath "$1")
whisper=$(realpath "$2")
model=$(realpath "$3")
mkdir -p "$4"
output=$(realpath "$4")
source_dir=$(dirname "$(realpath "$0")")
android_main="$source_dir/../quincy_mobile/android/app/src/main"
expected=a654d3ee73836b72b324a0cf1bc6b5ec8b6d1eefd0f5c46243a3ad4215746f8a
printf '%s  %s\n' "$expected" "$model" | sha256sum --check --status

for abi in arm64-v8a x86_64; do
    mkdir -p "$android_main/jniLibs/$abi"
    cmake -S "$source_dir" -B "$output/$abi" -G Ninja \
        -DCMAKE_TOOLCHAIN_FILE="$ndk/build/cmake/android.toolchain.cmake" \
        -DANDROID_ABI="$abi" -DANDROID_PLATFORM=android-26 \
        -DANDROID_SUPPORT_FLEXIBLE_PAGE_SIZES=ON -DANDROID_STL=c++_static \
        -DQUINCY_WHISPER_SOURCE="$whisper" -DCMAKE_BUILD_TYPE=Release
    cmake --build "$output/$abi" --target quincy_whisper --parallel 6
    cp "$output/$abi/libquincy_whisper.so" "$android_main/jniLibs/$abi/"
done

mkdir -p "$android_main/assets/models"
cp "$model" "$android_main/assets/models/whisper-tiny-sk-q5_1.bin"
