package sk.quincy.mobile;

import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.MediaRecorder;
import android.os.Process;
import android.os.SystemClock;

import java.util.Arrays;

final class MicrophoneCapture {
    private final short[] samples = new short[WavPcm.MAX_SAMPLES];
    private final Thread worker;
    private volatile boolean recording = true;
    private int count;
    private boolean failed;

    MicrophoneCapture() {
        int channels = AudioFormat.CHANNEL_IN_MONO;
        int encoding = AudioFormat.ENCODING_PCM_16BIT;
        int minimumBuffer = AudioRecord.getMinBufferSize(WavPcm.SAMPLE_RATE, channels, encoding);
        if (minimumBuffer <= 0) throw unavailable();
        AudioRecord audio = new AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION,
                WavPcm.SAMPLE_RATE, channels, encoding, Math.max(minimumBuffer, 4096));
        worker = new Thread(() -> capture(audio), "quincy-microphone");
        try {
            if (audio.getState() != AudioRecord.STATE_INITIALIZED) throw unavailable();
            audio.startRecording();
            if (audio.getRecordingState() != AudioRecord.RECORDSTATE_RECORDING) throw unavailable();
            worker.start();
        } catch (RuntimeException error) {
            audio.release();
            throw error;
        }
    }

    private void capture(AudioRecord audio) {
        try {
            Process.setThreadPriority(Process.THREAD_PRIORITY_AUDIO);
            long deadline = SystemClock.elapsedRealtime() + 15000;
            while (count < samples.length) {
                int read = audio.read(samples, count, Math.min(1024, samples.length - count),
                        AudioRecord.READ_NON_BLOCKING);
                if (read < 0) {
                    failed = true;
                    break;
                }
                count += read;
                if (!recording || SystemClock.elapsedRealtime() >= deadline) break;
                if (read == 0) SystemClock.sleep(10);
            }
        } catch (RuntimeException error) {
            failed = true;
        } finally {
            audio.release();
        }
    }

    void requestStop() {
        recording = false;
    }

    short[] stop(boolean keepAudio) throws InterruptedException {
        requestStop();
        worker.join(1500);
        if (worker.isAlive()) throw unavailable();
        if (!keepAudio) return null;
        if (failed) throw unavailable();
        return Arrays.copyOf(samples, count);
    }

    private static IllegalStateException unavailable() {
        return new IllegalStateException("mic_unavailable");
    }
}
