#include <jni.h>
#include <memory>
#include <string>
#include <vector>

#include "whisper.h"

namespace {

constexpr int sample_rate = 16000;
constexpr int max_seconds = 15;

jbyteArray fail(JNIEnv *env, const char *type, const char *message) {
    jclass exception = env->FindClass(type);
    if (exception != nullptr) env->ThrowNew(exception, message);
    return nullptr;
}

}

extern "C" JNIEXPORT jbyteArray JNICALL
Java_sk_quincy_mobile_SpeechEngine_nativeTranscribe(JNIEnv *env, jclass, jstring model_path, jshortArray pcm) {
    if (model_path == nullptr || pcm == nullptr) {
        return fail(env, "java/lang/IllegalArgumentException", "missing_audio");
    }
    const jsize count = env->GetArrayLength(pcm);
    if (count < sample_rate / 4 || count > max_seconds * sample_rate) {
        return fail(env, "java/lang/IllegalArgumentException", "bad_duration");
    }
    try {
        std::vector<jshort> recorded(count);
        env->GetShortArrayRegion(pcm, 0, count, recorded.data());
        if (env->ExceptionCheck()) return nullptr;
        std::vector<float> samples(count);
        double energy = 0;
        for (jsize i = 0; i < count; ++i) {
            samples[i] = recorded[i] / 32768.0f;
            energy += samples[i] * samples[i];
        }
        if (energy / count < 0.000002) {
            return fail(env, "java/lang/IllegalArgumentException", "no_speech");
        }

        auto configuration = whisper_context_default_params();
        configuration.use_gpu = false;
        const char *filename = env->GetStringUTFChars(model_path, nullptr);
        if (filename == nullptr) return nullptr;
        std::unique_ptr<whisper_context, decltype(&whisper_free)> context(
            whisper_init_from_file_with_params(filename, configuration), &whisper_free);
        env->ReleaseStringUTFChars(model_path, filename);
        if (!context) return fail(env, "java/lang/IllegalStateException", "bad_model");

        auto options = whisper_full_default_params(WHISPER_SAMPLING_GREEDY);
        options.language = "sk";
        options.n_threads = 2;
        options.audio_ctx = 768;
        options.greedy.best_of = 1;
        options.temperature_inc = 0.0f;
        options.no_context = true;
        options.no_timestamps = true;
        options.print_progress = false;
        options.print_realtime = false;
        options.print_timestamps = false;
        if (whisper_full(context.get(), options, samples.data(), count) != 0) {
            return fail(env, "java/lang/IllegalStateException", "inference_failed");
        }

        std::string text;
        const int segments = whisper_full_n_segments(context.get());
        for (int i = 0; i < segments; ++i) {
            const char *segment = whisper_full_get_segment_text(context.get(), i);
            if (segment != nullptr) text += segment;
        }
        const auto length = static_cast<jsize>(text.size());
        auto result = env->NewByteArray(length);
        if (result != nullptr && length > 0) {
            env->SetByteArrayRegion(result, 0, length, reinterpret_cast<const jbyte *>(text.data()));
        }
        return result;
    } catch (const std::exception &) {
        return fail(env, "java/lang/IllegalStateException", "inference_failed");
    }
}
