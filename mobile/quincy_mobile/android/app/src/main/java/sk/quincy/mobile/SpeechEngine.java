package sk.quincy.mobile;

import android.content.Context;

import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;

final class SpeechEngine {
    private static final String MODEL_ASSET = "models/whisper-tiny-sk-q5_1.bin";
    private static final String MODEL_FILE = "whisper-tiny-sk-a654d3ee.bin";
    private static final long MODEL_SIZE = 32152690;

    static {
        System.loadLibrary("quincy_whisper");
    }

    private SpeechEngine() {}

    static String transcribe(Context context, short[] samples) throws IOException {
        if (samples.length < WavPcm.SAMPLE_RATE / 4 || samples.length > WavPcm.MAX_SAMPLES) {
            throw new IllegalArgumentException("bad_duration");
        }
        String transcript = new String(nativeTranscribe(modelPath(context), samples),
                StandardCharsets.UTF_8).trim();
        if (transcript.isEmpty()) throw new IllegalArgumentException("no_speech");
        return transcript;
    }

    private static String modelPath(Context context) throws IOException {
        File directory = context.getNoBackupFilesDir();
        File model = new File(directory, MODEL_FILE);
        if (model.isFile() && model.length() == MODEL_SIZE) return model.getAbsolutePath();

        File temporary = File.createTempFile("whisper-", ".tmp", directory);
        try (InputStream asset = context.getAssets().open(MODEL_ASSET)) {
            Files.copy(asset, temporary.toPath(), StandardCopyOption.REPLACE_EXISTING);
            if (temporary.length() != MODEL_SIZE) throw new IOException("bad_model");
            Files.move(temporary.toPath(), model.toPath(), StandardCopyOption.REPLACE_EXISTING,
                    StandardCopyOption.ATOMIC_MOVE);
        } finally {
            Files.deleteIfExists(temporary.toPath());
        }
        return model.getAbsolutePath();
    }

    private static native byte[] nativeTranscribe(String model, short[] samples);
}
