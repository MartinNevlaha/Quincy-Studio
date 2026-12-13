package sk.quincy.mobile;

import android.content.Context;
import android.media.AudioAttributes;
import android.media.AudioFocusRequest;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioTrack;
import android.os.SystemClock;

/** One cancellable clip. Playback and waiting for the last frame run off the UI thread. */
final class PcmPlayback {
    private volatile boolean stopped;

    void stop() { stopped = true; }
    boolean stopped() { return stopped; }

    private interface Writer {
        int write(AudioTrack track);
    }

    void playRecording(Context context, byte[] pcm) {
        play(context, QuincyArchive.SAMPLE_RATE, AudioFormat.ENCODING_PCM_16BIT,
                pcm.length, pcm.length / Short.BYTES,
                track -> track.write(pcm, 0, pcm.length, AudioTrack.WRITE_BLOCKING) / Short.BYTES);
    }

    void playSpeech(Context context, float[] samples, int rate) {
        play(context, rate, AudioFormat.ENCODING_PCM_FLOAT, samples.length * Float.BYTES,
                samples.length, track -> track.write(samples, 0, samples.length, AudioTrack.WRITE_BLOCKING));
    }

    private void play(Context context, int rate, int encoding, int bytes, int frames, Writer writer) {
        if (stopped) return;
        AudioAttributes attributes = new AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_MEDIA)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                .build();
        AudioFormat format = new AudioFormat.Builder()
                .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                .setSampleRate(rate)
                .setEncoding(encoding)
                .build();
        AudioManager audio = context.getSystemService(AudioManager.class);
        AudioFocusRequest focus = new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT)
                .setAudioAttributes(attributes)
                .setOnAudioFocusChangeListener(change -> {
                    if (change < 0) stop();
                }).build();
        if (audio == null || audio.requestAudioFocus(focus) != AudioManager.AUDIOFOCUS_REQUEST_GRANTED) {
            throw new IllegalStateException("playback_failed");
        }
        try {
            AudioTrack track = new AudioTrack.Builder()
                    .setAudioAttributes(attributes)
                    .setAudioFormat(format)
                    .setTransferMode(AudioTrack.MODE_STATIC)
                    .setBufferSizeInBytes(bytes)
                    .build();
            try {
                if (writer.write(track) != frames) throw new IllegalStateException("playback_failed");
                if (stopped) return;
                track.play();
                long deadline = SystemClock.elapsedRealtime() + 2000 + 1000L * frames / rate;
                while (!stopped && track.getPlaybackHeadPosition() < frames) {
                    if (SystemClock.elapsedRealtime() >= deadline) {
                        throw new IllegalStateException("playback_failed");
                    }
                    SystemClock.sleep(25);
                }
            } finally {
                track.release();
            }
        } catch (RuntimeException error) {
            throw new IllegalStateException("playback_failed", error);
        } finally {
            audio.abandonAudioFocusRequest(focus);
        }
    }
}
