#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 2 ]]; then
    printf 'Usage: bash mobile/prepare_piper_android.sh PREPARED_VOICE SHERPA_ANDROID_AAR\n' >&2
    exit 2
fi

bundle=$(realpath "$1")
runtime=$(realpath "$2")
root=$(dirname "$(dirname "$(realpath "$0")")")
app="$root/mobile/quincy_mobile/android/app"
model_sha=13870791c6c9ac89e9e0f1ac9925d85aca9d9452fb35d5aea6f21b98a5ca1dad
runtime_sha=633c24321e06b1fe79feafa03ea16cbc0f8a286641e2da3559bac91bdb13bd96
printf '%s  %s\n' "$model_sha" "$bundle/sk_SK-lili-medium.onnx" \
    "$runtime_sha" "$runtime" | sha256sum --check
test -s "$bundle/espeak-ng-data/sk_dict"
test -s "$bundle/tokens.txt"

voice="$app/src/main/assets/voices/piper-sk-lili-0ca208af"
notices="$app/src/main/assets/licenses"
mkdir -p "$voice" "$notices" "$app/libs"
cp -r "$bundle/." "$voice/"
cp "$runtime" "$app/libs/sherpa-onnx-1.13.8.aar"
cp "$root"/LICENSES/*.txt "$notices/"
cp "$root/THIRD_PARTY_NOTICES.md" "$notices/"
