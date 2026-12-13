package sk.quincy.mobile;

import android.Manifest;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;

import java.io.IOException;
import java.io.InputStream;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import io.flutter.embedding.android.FlutterActivity;
import io.flutter.embedding.engine.FlutterEngine;
import io.flutter.plugin.common.MethodChannel;

public final class MainActivity extends FlutterActivity {
    private static final String CHANNEL = "sk.quincy.mobile/voice";
    private static final int MICROPHONE_PERMISSION = 1001;
    private static final int CHOOSE_WAV = 1002;

    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private MethodChannel channel;
    private VisionChannel vision;
    private QuincyLibraryChannel library;
    private ProgressChannel progress;
    private MethodChannel.Result awaitingPermission;
    private MethodChannel.Result awaitingFile;
    private MicrophoneCapture microphone;
    private PiperPlayback playback;
    private boolean busy;
    private boolean destroyed;

    @Override
    public void configureFlutterEngine(FlutterEngine engine) {
        super.configureFlutterEngine(engine);
        var messenger = engine.getDartExecutor().getBinaryMessenger();
        vision = new VisionChannel(this, messenger, worker);
        library = new QuincyLibraryChannel(this, messenger);
        progress = new ProgressChannel(this, messenger);
        channel = new MethodChannel(messenger, CHANNEL);
        channel.setMethodCallHandler((call, result) -> {
            switch (call.method) {
                case "startRecording" -> requestRecording(result);
                case "stopAndTranscribe" -> finishRecording(result, true);
                case "cancelRecording" -> finishRecording(result, false);
                case "importWav" -> chooseWav(result);
                case "speak" -> readText(call.argument("text"), result);
                case "stopSpeaking" -> {
                    stopSpeaking();
                    result.success(null);
                }
                default -> result.notImplemented();
            }
        });
    }

    private void requestRecording(MethodChannel.Result result) {
        if (inputInUse()) {
            result.error("busy", null, null);
        } else if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            awaitingPermission = result;
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, MICROPHONE_PERMISSION);
        } else {
            openMicrophone(result);
        }
    }

    private boolean inputInUse() {
        return busy || microphone != null || awaitingPermission != null || awaitingFile != null;
    }

    private void openMicrophone(MethodChannel.Result result) {
        try {
            microphone = new MicrophoneCapture();
            result.success(null);
        } catch (SecurityException error) {
            result.error("mic_permission", null, null);
        } catch (RuntimeException error) {
            result.error("mic_unavailable", null, null);
        }
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] permissions, int[] grants) {
        super.onRequestPermissionsResult(code, permissions, grants);
        if (code != MICROPHONE_PERMISSION || awaitingPermission == null) return;
        MethodChannel.Result result = awaitingPermission;
        awaitingPermission = null;
        if (grants.length == 1 && grants[0] == PackageManager.PERMISSION_GRANTED) {
            openMicrophone(result);
        } else {
            result.error("mic_permission", null, null);
        }
    }

    private void finishRecording(MethodChannel.Result result, boolean transcribe) {
        MicrophoneCapture recording = microphone;
        if (recording == null) {
            if (transcribe) result.error("mic_unavailable", null, null);
            else result.success(null);
            return;
        }
        microphone = null;
        recording.requestStop();
        runVoiceTask(result, () -> {
            short[] samples = recording.stop(transcribe);
            return transcribe ? SpeechEngine.transcribe(getApplicationContext(), samples) : null;
        });
    }

    private void chooseWav(MethodChannel.Result result) {
        if (inputInUse()) {
            result.error("busy", null, null);
            return;
        }
        Intent picker = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        picker.addCategory(Intent.CATEGORY_OPENABLE);
        picker.setType("audio/*");
        awaitingFile = result;
        try {
            startActivityForResult(picker, CHOOSE_WAV);
        } catch (ActivityNotFoundException error) {
            awaitingFile = null;
            result.error("bad_wav", null, null);
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (vision != null && vision.onActivityResult(requestCode, resultCode, data)) return;
        if (library != null && library.onActivityResult(requestCode, resultCode, data)) return;
        if (requestCode != CHOOSE_WAV || awaitingFile == null) return;
        MethodChannel.Result result = awaitingFile;
        awaitingFile = null;
        Uri uri = resultCode == RESULT_OK && data != null ? data.getData() : null;
        if (uri == null) {
            result.success(null);
            return;
        }
        runVoiceTask(result, () -> {
            short[] samples;
            try (InputStream input = getContentResolver().openInputStream(uri)) {
                samples = WavPcm.read(input);
            } catch (IOException | SecurityException error) {
                throw new IllegalArgumentException("bad_wav", error);
            }
            return SpeechEngine.transcribe(getApplicationContext(), samples);
        });
    }

    private void readText(String text, MethodChannel.Result result) {
        if (inputInUse()) {
            result.error("busy", null, null);
            return;
        }
        PiperPlayback request = new PiperPlayback();
        playback = request;
        runVoiceTask(result, () -> {
            request.read(getApplicationContext(), text);
            return null;
        });
    }

    private void stopSpeaking() {
        if (playback != null) playback.stop();
    }

    private void runVoiceTask(MethodChannel.Result result, Callable<String> task) {
        busy = true;
        worker.execute(() -> {
            String transcript = null;
            String errorCode = null;
            try {
                transcript = task.call();
            } catch (Exception | LinkageError error) {
                String message = error.getMessage();
                errorCode = message == null ? "inference_failed" : switch (message) {
                    case "bad_wav", "bad_duration", "no_speech", "mic_unavailable", "bad_model",
                            "text_too_long", "empty_text", "playback_failed", "bad_voice" -> message;
                    default -> "inference_failed";
                };
            }
            String finalTranscript = transcript;
            String finalError = errorCode;
            runOnUiThread(() -> {
                busy = false;
                playback = null;
                if (destroyed) return;
                if (finalError == null) result.success(finalTranscript);
                else result.error(finalError, null, null);
            });
        });
    }

    @Override
    protected void onPause() {
        if (library != null) library.stopSound();
        stopSpeaking();
        super.onPause();
    }

    @Override
    protected void onStop() {
        if (microphone != null) {
            microphone.requestStop();
            microphone = null;
        }
        super.onStop();
    }

    @Override
    protected void onDestroy() {
        destroyed = true;
        stopSpeaking();
        if (channel != null) channel.setMethodCallHandler(null);
        if (vision != null) vision.close();
        if (library != null) library.close();
        if (progress != null) progress.close();
        worker.shutdown();
        super.onDestroy();
    }
}
