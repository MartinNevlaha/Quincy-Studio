package sk.quincy.mobile;

import android.content.ContentResolver;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.ColorSpace;
import android.graphics.ImageDecoder;
import android.graphics.Matrix;
import android.media.ExifInterface;
import android.net.Uri;
import android.os.Build;

import com.google.ai.edge.litert.Accelerator;
import com.google.ai.edge.litert.CompiledModel;
import com.google.ai.edge.litert.TensorBuffer;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

final class VisionEngine {
    private static final String MODEL_ASSET = "vision/model.tflite";
    private static final String CALIBRATION_ASSET = "vision/calibration.json";
    private static final int CLASS_COUNT = 345;
    private static final int MAX_IMAGE_EDGE = 2048;
    private final Context context;

    VisionEngine(Context context) {
        this.context = context;
    }

    float[] readImage(Uri uri) throws IOException {
        return readBitmap(decode(context.getContentResolver(), uri));
    }

    static float[] readBitmap(Bitmap bitmap) throws IOException {
        try {
            int width = bitmap.getWidth();
            int height = bitmap.getHeight();
            if (width <= 0 || height <= 0 || Math.max(width, height) > MAX_IMAGE_EDGE) {
                throw new IOException("Invalid image dimensions");
            }
            int[] pixels = new int[width * height];
            bitmap.getPixels(pixels, 0, width, 0, 0, width, height);
            return VisionPipeline.tensor(pixels, width, height);
        } finally {
            bitmap.recycle();
        }
    }

    Map<String, Object> recognize(float[] tensor) throws Exception {
        Map<String, Object> prediction = new HashMap<>();
        prediction.put("label", null);
        prediction.put("uncertainty", 1.0);
        if (tensor == null) return prediction;

        Calibration calibration = readCalibration();
        float[] logits = infer(tensor);
        if (logits.length != CLASS_COUNT) throw new IOException("Unexpected QuincyVision output size");
        var decision = VisionPipeline.decide(logits, calibration.temperature(), calibration.threshold());
        if (decision.index() >= 0) prediction.put("label", calibration.labels()[decision.index()]);
        prediction.put("uncertainty", 1 - decision.confidence());
        return prediction;
    }

    private float[] infer(float[] tensor) throws Exception {
        var options = new CompiledModel.Options(Accelerator.CPU);
        options.setCpuOptions(new CompiledModel.CpuOptions(2, null, null));
        try (CompiledModel model = CompiledModel.create(context.getAssets(), MODEL_ASSET, options)) {
            List<TensorBuffer> inputs = model.createInputBuffers();
            try {
                List<TensorBuffer> outputs = model.createOutputBuffers();
                try {
                    inputs.get(0).writeFloat(tensor);
                    model.run(inputs, outputs);
                    return outputs.get(0).readFloat();
                } finally {
                    outputs.forEach(TensorBuffer::close);
                }
            } finally {
                inputs.forEach(TensorBuffer::close);
            }
        }
    }

    private record Calibration(String[] labels, double temperature, double threshold) {}

    private Calibration readCalibration() throws Exception {
        StringBuilder text = new StringBuilder();
        try (var reader = new BufferedReader(new InputStreamReader(context.getAssets().open(CALIBRATION_ASSET),
                StandardCharsets.UTF_8))) {
            String line;
            while ((line = reader.readLine()) != null) text.append(line);
        }
        JSONObject data = new JSONObject(text.toString());
        JSONArray values = data.getJSONArray("labels");
        double temperature = data.getDouble("temperature");
        double threshold = data.getDouble("threshold");
        if (values.length() != CLASS_COUNT || !Double.isFinite(temperature) || temperature <= 0
                || !(threshold > 0 && threshold <= 1)) {
            throw new IOException("Invalid QuincyVision calibration");
        }
        String[] labels = new String[CLASS_COUNT];
        for (int i = 0; i < labels.length; i++) labels[i] = values.getString(i);
        return new Calibration(labels, temperature, threshold);
    }

    private static Bitmap decode(ContentResolver resolver, Uri uri) throws IOException {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            return ImageDecoder.decodeBitmap(ImageDecoder.createSource(resolver, uri), (decoder, info, source) -> {
                decoder.setAllocator(ImageDecoder.ALLOCATOR_SOFTWARE);
                decoder.setTargetColorSpace(ColorSpace.get(ColorSpace.Named.SRGB));
                int width = info.getSize().getWidth();
                int height = info.getSize().getHeight();
                int longest = Math.max(width, height);
                if (longest > MAX_IMAGE_EDGE) {
                    double scale = (double) MAX_IMAGE_EDGE / longest;
                    decoder.setTargetSize(Math.max(1, (int) Math.round(width * scale)),
                            Math.max(1, (int) Math.round(height * scale)));
                }
            });
        }

        BitmapFactory.Options options = new BitmapFactory.Options();
        options.inJustDecodeBounds = true;
        try (InputStream input = open(resolver, uri)) {
            BitmapFactory.decodeStream(input, null, options);
        }
        if (options.outWidth <= 0 || options.outHeight <= 0) throw new IOException("Invalid image dimensions");
        int longest = Math.max(options.outWidth, options.outHeight);
        options.inJustDecodeBounds = false;
        options.inPreferredConfig = Bitmap.Config.ARGB_8888;
        options.inPreferredColorSpace = ColorSpace.get(ColorSpace.Named.SRGB);
        options.inSampleSize = 1;
        while (Math.ceil((double) longest / options.inSampleSize) > MAX_IMAGE_EDGE) options.inSampleSize *= 2;

        Bitmap bitmap;
        try (InputStream input = open(resolver, uri)) {
            bitmap = BitmapFactory.decodeStream(input, null, options);
        }
        if (bitmap == null) throw new IOException("Unable to decode image");
        return orient(resolver, uri, bitmap);
    }

    private static Bitmap orient(ContentResolver resolver, Uri uri, Bitmap bitmap) {
        int orientation;
        try (InputStream input = open(resolver, uri)) {
            orientation = new ExifInterface(input).getAttributeInt(ExifInterface.TAG_ORIENTATION, 1);
        } catch (IOException error) {
            return bitmap;
        }

        Matrix transform = new Matrix();
        switch (orientation) {
            case ExifInterface.ORIENTATION_FLIP_HORIZONTAL -> transform.setScale(-1, 1);
            case ExifInterface.ORIENTATION_ROTATE_180 -> transform.setRotate(180);
            case ExifInterface.ORIENTATION_FLIP_VERTICAL -> transform.setScale(1, -1);
            case ExifInterface.ORIENTATION_TRANSPOSE -> {
                transform.setRotate(90);
                transform.postScale(-1, 1);
            }
            case ExifInterface.ORIENTATION_ROTATE_90 -> transform.setRotate(90);
            case ExifInterface.ORIENTATION_TRANSVERSE -> {
                transform.setRotate(270);
                transform.postScale(-1, 1);
            }
            case ExifInterface.ORIENTATION_ROTATE_270 -> transform.setRotate(270);
            default -> { return bitmap; }
        }
        Bitmap adjusted = Bitmap.createBitmap(bitmap, 0, 0, bitmap.getWidth(), bitmap.getHeight(), transform, true);
        if (adjusted != bitmap) bitmap.recycle();
        return adjusted;
    }

    private static InputStream open(ContentResolver resolver, Uri uri) throws FileNotFoundException {
        InputStream input = resolver.openInputStream(uri);
        if (input == null) throw new FileNotFoundException("Image provider is unavailable");
        return input;
    }
}
