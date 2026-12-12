package quincy.benchmark;

import ai.onnxruntime.OnnxTensor;
import ai.onnxruntime.OrtEnvironment;
import ai.onnxruntime.OrtSession;
import android.os.Debug;
import android.os.SystemClock;
import com.google.ai.edge.litert.Accelerator;
import com.google.ai.edge.litert.CompiledModel;
import com.google.ai.edge.litert.TensorBuffer;
import java.io.ByteArrayOutputStream;
import java.io.FileInputStream;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.FloatBuffer;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.Map;

public final class VisionBench {
    private static final int INPUT_ELEMENTS = 3 * 32 * 32;
    private static final long[] INPUT_SHAPE = {1, 3, 32, 32};
    private static final int OUTPUT_ELEMENTS = 345;
    private static final int WARMUP = 25;

    private interface Inference extends AutoCloseable {
        void run(int index) throws Exception;
        float[] readOutput() throws Exception;
    }

    private static final class Onnx implements Inference {
        private final OrtEnvironment environment = OrtEnvironment.getEnvironment();
        private final OrtSession session;
        private final List<Map<String, OnnxTensor>> prepared = new ArrayList<>();
        private final FloatBuffer scores = directFloats(OUTPUT_ELEMENTS);
        private final OnnxTensor output;
        private final Map<String, OnnxTensor> pinned;

        Onnx(String file, int threads, float[][] samples) throws Exception {
            try (OrtSession.SessionOptions options = new OrtSession.SessionOptions()) {
                options.setIntraOpNumThreads(threads);
                options.setInterOpNumThreads(1);
                session = environment.createSession(file, options);
            }
            for (float[] sample : samples) {
                FloatBuffer data = directFloats(INPUT_ELEMENTS);
                data.put(sample);
                data.rewind();
                prepared.add(Collections.singletonMap("rgb_ink", OnnxTensor.createTensor(environment, data, INPUT_SHAPE)));
            }
            output = OnnxTensor.createTensor(environment, scores, new long[]{1, OUTPUT_ELEMENTS});
            pinned = Collections.singletonMap("logits", output);
        }

        public void run(int index) throws Exception {
            session.run(prepared.get(index), pinned).close();
        }

        public float[] readOutput() {
            float[] data = new float[OUTPUT_ELEMENTS];
            scores.duplicate().get(data);
            return data;
        }

        public void close() throws Exception {
            output.close();
            for (Map<String, OnnxTensor> input : prepared) input.get("rgb_ink").close();
            session.close();
        }
    }

    private static final class Lite implements Inference {
        private final CompiledModel model;
        private final List<List<TensorBuffer>> prepared = new ArrayList<>();
        private final List<TensorBuffer> outputs;

        Lite(String file, int threads, float[][] samples) throws Exception {
            CompiledModel.Options options = new CompiledModel.Options(Accelerator.CPU);
            options.setCpuOptions(new CompiledModel.CpuOptions(threads, null, null));
            model = CompiledModel.create(file, options);
            for (float[] sample : samples) {
                List<TensorBuffer> inputs = model.createInputBuffers();
                inputs.get(0).writeFloat(sample);
                prepared.add(inputs);
            }
            outputs = model.createOutputBuffers();
        }

        public void run(int index) throws Exception {
            model.run(prepared.get(index), outputs);
        }

        public float[] readOutput() throws Exception {
            return outputs.get(0).readFloat();
        }

        public void close() {
            for (TensorBuffer buffer : outputs) buffer.close();
            for (List<TensorBuffer> inputs : prepared) {
                for (TensorBuffer buffer : inputs) buffer.close();
            }
            model.close();
        }
    }

    private static FloatBuffer directFloats(int count) {
        return ByteBuffer.allocateDirect(count * Float.BYTES).order(ByteOrder.nativeOrder()).asFloatBuffer();
    }

    private static float[][] readInputs(String path) throws Exception {
        byte[] raw;
        try (FileInputStream file = new FileInputStream(path);
             ByteArrayOutputStream contents = new ByteArrayOutputStream()) {
            byte[] chunk = new byte[16384];
            int count;
            while ((count = file.read(chunk)) != -1) contents.write(chunk, 0, count);
            raw = contents.toByteArray();
        }
        if (raw.length == 0 || raw.length % (INPUT_ELEMENTS * 4) != 0) {
            throw new IllegalArgumentException("Expected packed float32 [N,3,32,32] inputs");
        }
        FloatBuffer source = ByteBuffer.wrap(raw).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer();
        float[][] samples = new float[source.remaining() / INPUT_ELEMENTS][INPUT_ELEMENTS];
        for (float[] sample : samples) source.get(sample);
        return samples;
    }

    private static int top(float[] values) {
        int best = 0;
        for (int i = 0; i < values.length; i++) {
            if (!Float.isFinite(values[i])) throw new IllegalStateException("Non-finite model output");
            if (values[i] > values[best]) best = i;
        }
        return best;
    }

    private static double millis(long started) {
        return (SystemClock.elapsedRealtimeNanos() - started) / 1e6;
    }

    private static double percentile(double[] values, double fraction) {
        return values[(int) Math.ceil(fraction * values.length) - 1];
    }

    public static void main(String[] args) throws Exception {
        String engine = args[0];
        if (!(engine.equals("onnx") || engine.equals("litert"))) throw new IllegalArgumentException("Unknown runtime");
        String model = args[1];
        float[][] inputs = readInputs(args[2]);
        int threads = Integer.parseInt(args[3]);
        int iterations = Integer.parseInt(args[4]);
        long baseline = Debug.getPss();
        double load, first, median, p95;
        long loaded, running;
        int[] predictions = new int[inputs.length];
        long started = SystemClock.elapsedRealtimeNanos();
        try (Inference runtime = engine.equals("onnx") ? new Onnx(model, threads, inputs) : new Lite(model, threads, inputs)) {
            load = millis(started);
            loaded = Debug.getPss();
            started = SystemClock.elapsedRealtimeNanos();
            runtime.run(0);
            first = millis(started);
            for (int i = 0; i < WARMUP; i++) runtime.run(i % inputs.length);
            double[] times = new double[iterations];
            for (int i = 0; i < times.length; i++) {
                started = SystemClock.elapsedRealtimeNanos();
                runtime.run(i % inputs.length);
                times[i] = millis(started);
            }
            running = Debug.getPss();
            for (int i = 0; i < inputs.length; i++) {
                runtime.run(i);
                predictions[i] = top(runtime.readOutput());
            }
            Arrays.sort(times);
            median = percentile(times, 0.50);
            p95 = percentile(times, 0.95);
        }
        System.out.printf(Locale.US,
            "{\"load_ms\":%.5f,\"first_ms\":%.5f,\"median_ms\":%.5f,\"p95_ms\":%.5f," +
            "\"base_pss_kib\":%d,\"loaded_pss_kib\":%d,\"active_pss_kib\":%d,\"top1\":%s}%n",
            load, first, median, p95, baseline, loaded, running, Arrays.toString(predictions));
    }
}
