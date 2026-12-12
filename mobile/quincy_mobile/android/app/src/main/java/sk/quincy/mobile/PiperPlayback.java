package sk.quincy.mobile;

import android.content.Context;
import android.content.res.AssetManager;
import android.media.AudioAttributes;
import android.media.AudioFocusRequest;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioTrack;
import android.os.SystemClock;

import com.k2fsa.sherpa.onnx.GeneratedAudio;
import com.k2fsa.sherpa.onnx.OfflineTts;
import com.k2fsa.sherpa.onnx.OfflineTtsConfig;
import com.k2fsa.sherpa.onnx.OfflineTtsVitsModelConfig;

import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;

final class PiperPlayback {
    private static final String VOICE = "piper-sk-lili-0ca208af";
    private static final String MODEL = "sk_SK-lili-medium.onnx";
    private static final long MODEL_SIZE = 63222111;
    private static final int MAX_TEXT_LENGTH = 600;
    private static final int MAX_PLAYBACK_SECONDS = 60;

    private volatile boolean stopped;

    void stop() {
        stopped = true;
    }

    void read(Context context, String text) throws IOException {
        if (text == null || text.trim().isEmpty()) throw new IllegalArgumentException("empty_text");
        if (text.length() > MAX_TEXT_LENGTH) throw new IllegalArgumentException("text_too_long");
        if (stopped) return;

        File voice = prepareVoice(context);
        if (stopped) return;
        OfflineTtsConfig config = new OfflineTtsConfig();
        OfflineTtsVitsModelConfig vits = config.getModel().getVits();
        vits.setModel(new File(voice, MODEL).getPath());
        vits.setTokens(new File(voice, "tokens.txt").getPath());
        vits.setDataDir(new File(voice, "espeak-ng-data").getPath());
        vits.setNoiseScale(0.5f);
        vits.setNoiseScaleW(0.333f);
        config.getModel().setNumThreads(1);
        config.getModel().setProvider("cpu");
        OfflineTts engine = new OfflineTts(null, config);
        GeneratedAudio generated;
        try {
            generated = engine.generate(text, 0, 1.0f);
        } finally {
            engine.release();
        }
        if (!stopped) play(context, generated);
    }

    private void play(Context context, GeneratedAudio generated) {
        float[] samples = generated.getSamples();
        int rate = generated.getSampleRate();
        if (rate < 8000 || rate > 48000 || samples.length == 0
                || samples.length > rate * MAX_PLAYBACK_SECONDS) {
            throw new IllegalStateException("playback_failed");
        }
        AudioAttributes attributes = new AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_MEDIA)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                .build();
        AudioFormat format = new AudioFormat.Builder()
                .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                .setSampleRate(rate)
                .setEncoding(AudioFormat.ENCODING_PCM_FLOAT)
                .build();
        AudioManager audio = context.getSystemService(AudioManager.class);
        AudioFocusRequest focus = new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT)
                .setAudioAttributes(attributes)
                .setOnAudioFocusChangeListener(change -> {
                    if (change < 0) stop();
                })
                .build();
        if (audio == null || audio.requestAudioFocus(focus) != AudioManager.AUDIOFOCUS_REQUEST_GRANTED) {
            throw new IllegalStateException("playback_failed");
        }
        try {
            playSamples(attributes, format, samples, rate);
        } finally {
            audio.abandonAudioFocusRequest(focus);
        }
    }

    private void playSamples(AudioAttributes attributes, AudioFormat format, float[] samples, int rate) {
        AudioTrack track = new AudioTrack.Builder()
                .setAudioAttributes(attributes)
                .setAudioFormat(format)
                .setTransferMode(AudioTrack.MODE_STATIC)
                .setBufferSizeInBytes(samples.length * Float.BYTES)
                .build();
        try {
            if (track.write(samples, 0, samples.length, AudioTrack.WRITE_BLOCKING) != samples.length) {
                throw new IllegalStateException("playback_failed");
            }
            if (stopped) return;
            track.play();
            long deadline = SystemClock.elapsedRealtime() + 2000 + 1000L * samples.length / rate;
            while (!stopped && track.getPlaybackHeadPosition() < samples.length) {
                if (SystemClock.elapsedRealtime() >= deadline) {
                    throw new IllegalStateException("playback_failed");
                }
                SystemClock.sleep(25);
            }
        } finally {
            track.release();
        }
    }

    private static synchronized File prepareVoice(Context context) throws IOException {
        File destination = new File(context.getNoBackupFilesDir(), VOICE);
        File ready = new File(destination, ".ready");
        if (ready.isFile() && new File(destination, MODEL).length() == MODEL_SIZE) return destination;
        Files.deleteIfExists(ready.toPath());
        copyAssets(context.getAssets(), "voices/" + VOICE, destination);
        if (new File(destination, MODEL).length() != MODEL_SIZE) throw new IOException("bad_voice");
        Files.createFile(ready.toPath());
        return destination;
    }

    private static void copyAssets(AssetManager assets, String path, File destination) throws IOException {
        String[] children = assets.list(path);
        if (children != null && children.length > 0) {
            Files.createDirectories(destination.toPath());
            for (String child : children) {
                copyAssets(assets, path + "/" + child, new File(destination, child));
            }
            return;
        }
        try (InputStream input = assets.open(path)) {
            Files.copy(input, destination.toPath(), StandardCopyOption.REPLACE_EXISTING);
        }
    }
}
