package sk.quincy.mobile;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.graphics.Bitmap;
import android.net.Uri;
import android.provider.MediaStore;

import java.io.IOException;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Future;

import io.flutter.plugin.common.BinaryMessenger;
import io.flutter.plugin.common.MethodChannel;

/** Owns the system picker request and the reply to its Flutter caller. */
final class VisionChannel implements AutoCloseable {
    private static final String CHANNEL = "sk.quincy.mobile/vision";
    private static final int CHOOSE_IMAGE = 1003;
    private static final int CAPTURE_IMAGE = 1006;

    private final Activity activity;
    private final MethodChannel channel;
    private final VisionEngine engine;
    private final ExecutorService worker;
    private MethodChannel.Result pending;
    private Future<?> inference;
    private int awaitingRequest;
    private boolean closed;

    VisionChannel(Activity activity, BinaryMessenger messenger, ExecutorService worker) {
        this.activity = activity;
        this.worker = worker;
        engine = new VisionEngine(activity.getApplicationContext());
        channel = new MethodChannel(messenger, CHANNEL);
        channel.setMethodCallHandler((call, result) -> {
            if (call.method.equals("chooseImage")) chooseImage(result);
            else if (call.method.equals("captureImage")) launch(CAPTURE_IMAGE,
                    new Intent(MediaStore.ACTION_IMAGE_CAPTURE), result);
            else result.notImplemented();
        });
    }

    private void chooseImage(MethodChannel.Result result) {
        Intent picker = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        picker.setType("image/*");
        picker.addCategory(Intent.CATEGORY_OPENABLE);
        launch(CHOOSE_IMAGE, picker, result);
    }

    private void launch(int request, Intent intent, MethodChannel.Result result) {
        if (closed) {
            result.success(null);
            return;
        }
        if (pending != null) {
            result.error("busy", null, null);
            return;
        }

        pending = result;
        awaitingRequest = request;
        try {
            activity.startActivityForResult(intent, request);
        } catch (ActivityNotFoundException | SecurityException error) {
            finish(null, request == CAPTURE_IMAGE ? "camera_unavailable" : "picker_unavailable");
        }
    }

    boolean onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode != CHOOSE_IMAGE && requestCode != CAPTURE_IMAGE) return false;
        if (requestCode != awaitingRequest) return true;
        awaitingRequest = 0;
        if (resultCode != Activity.RESULT_OK) {
            finish(null, null);
            return true;
        }

        if (requestCode == CAPTURE_IMAGE) {
            Object value = data != null && data.getExtras() != null ? data.getExtras().get("data") : null;
            if (value instanceof Bitmap thumbnail) {
                recognizeAsync(() -> VisionEngine.readBitmap(thumbnail));
            } else {
                finish(null, "bad_image");
            }
            return true;
        }

        Uri image = data == null ? null : data.getData();
        if (image == null || !"content".equals(image.getScheme())) {
            finish(null, "bad_image");
            return true;
        }
        recognizeAsync(() -> engine.readImage(image));
        return true;
    }

    @FunctionalInterface
    private interface ImageInput {
        float[] read() throws IOException;
    }

    private void recognizeAsync(ImageInput input) {
        inference = worker.submit(() -> recognize(input));
    }

    private void recognize(ImageInput image) {
        float[] tensor;
        try {
            tensor = image.read();
        } catch (IOException | RuntimeException error) {
            activity.runOnUiThread(() -> finish(null, "bad_image"));
            return;
        }
        if (Thread.currentThread().isInterrupted()) return;

        try {
            Map<String, Object> prediction = engine.recognize(tensor);
            activity.runOnUiThread(() -> finish(prediction, null));
        } catch (Exception | LinkageError error) {
            activity.runOnUiThread(() -> finish(null, "inference_failed"));
        }
    }

    private void finish(Map<String, Object> prediction, String errorCode) {
        MethodChannel.Result result = pending;
        pending = null;
        inference = null;
        awaitingRequest = 0;
        if (result == null) return;
        if (errorCode == null) result.success(prediction);
        else result.error(errorCode, null, null);
    }

    @Override
    public void close() {
        if (closed) return;
        closed = true;
        channel.setMethodCallHandler(null);
        if (inference != null) inference.cancel(true);
        finish(null, null);
    }
}
