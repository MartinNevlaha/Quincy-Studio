package sk.quincy.mobile;

import android.app.Activity;
import android.content.Context;
import android.content.SharedPreferences;

import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import io.flutter.plugin.common.BinaryMessenger;
import io.flutter.plugin.common.MethodChannel;

final class ProgressChannel {
    private static final String[] TOPICS = {"numbers", "letters"};
    private final SharedPreferences preferences;
    private final MethodChannel channel;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private boolean closed;

    ProgressChannel(Activity activity, BinaryMessenger messenger) {
        preferences = activity.getSharedPreferences("quincy-progress-v1", Context.MODE_PRIVATE);
        channel = new MethodChannel(messenger, "sk.quincy.mobile/progress");
        channel.setMethodCallHandler((call, result) -> worker.execute(() -> {
            String failure = null;
            Map<String, Object> output = null;
            try {
                switch (call.method) {
                    case "load" -> { }
                    case "setAge" -> setAge(call.argument("age"));
                    case "record" -> record(call.argument("topic"), call.argument("correct"));
                    default -> throw new IllegalArgumentException();
                }
                output = snapshot();
            } catch (RuntimeException error) {
                failure = "progress_failed";
            }
            String code = failure;
            Map<String, Object> reply = output;
            activity.runOnUiThread(() -> {
                if (closed) return;
                if (code == null) result.success(reply);
                else result.error(code, null, null);
            });
        }));
    }

    private void setAge(Integer age) {
        if (age == null || age < 3 || age > 8) throw new IllegalArgumentException();
        if (!preferences.edit().putInt("age", age).commit()) throw new IllegalStateException();
    }

    private void record(String topic, Boolean correct) {
        if ((!"numbers".equals(topic) && !"letters".equals(topic)) || correct == null) {
            throw new IllegalArgumentException();
        }
        int attempts = preferences.getInt(topic + ".attempts", 0);
        int successes = preferences.getInt(topic + ".correct", 0);
        if (attempts == Integer.MAX_VALUE) return;
        if (!preferences.edit().putInt(topic + ".attempts", attempts + 1)
                .putInt(topic + ".correct", successes + (correct ? 1 : 0)).commit()) {
            throw new IllegalStateException();
        }
    }

    private Map<String, Object> snapshot() {
        Map<String, Object> progress = new HashMap<>();
        Map<String, Map<String, Integer>> topics = new HashMap<>();
        for (String topic : TOPICS) {
            Map<String, Integer> scores = new HashMap<>();
            scores.put("attempts", preferences.getInt(topic + ".attempts", 0));
            scores.put("correct", preferences.getInt(topic + ".correct", 0));
            topics.put(topic, scores);
        }
        progress.put("age", preferences.getInt("age", 5));
        progress.put("topics", topics);
        return progress;
    }

    void close() {
        closed = true;
        channel.setMethodCallHandler(null);
        worker.shutdown();
    }
}
