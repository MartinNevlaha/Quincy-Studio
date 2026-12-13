package sk.quincy.mobile;

import android.app.Activity;
import android.content.ContentResolver;
import android.content.Intent;
import android.net.Uri;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import io.flutter.plugin.common.BinaryMessenger;
import io.flutter.plugin.common.MethodChannel;

final class QuincyLibraryChannel {
    private static final int IMPORT_PACKAGE = 1004;
    private static final int EXPORT_PACKAGE = 1005;
    private static final String EXTENSION = ".quincy";
    private final Activity activity;
    private final ContentResolver resolver;
    private final MethodChannel channel;
    private final File directory;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private Pick pending;
    private PcmPlayback recording;
    private boolean closed;

    private record Pick(int request, String id, MethodChannel.Result result) {}

    QuincyLibraryChannel(Activity activity, BinaryMessenger messenger) {
        this.activity = activity;
        resolver = activity.getContentResolver();
        directory = new File(activity.getNoBackupFilesDir(), "quincy-library");
        channel = new MethodChannel(messenger, "sk.quincy.mobile/library");
        channel.setMethodCallHandler((call, result) -> {
            switch (call.method) {
                case "list" -> run(result, this::list);
                case "import" -> pick(IMPORT_PACKAGE, null, null, result);
                case "export" -> pick(EXPORT_PACKAGE, call.argument("id"), call.argument("title"), result);
                case "preview" -> run(result, () -> QuincyArchive.preview(packageFile(call.argument("id")),
                        call.argument("name")));
                case "playSound" -> {
                    stopSound();
                    PcmPlayback player = new PcmPlayback();
                    recording = player;
                    run(result, () -> {
                        if (!player.stopped()) {
                            byte[] pcm = QuincyArchive.sound(packageFile(call.argument("id")), call.argument("name"));
                            player.playRecording(activity, pcm);
                        }
                        return null;
                    });
                }
                case "stopSound" -> {
                    stopSound();
                    result.success(null);
                }
                default -> result.notImplemented();
            }
        });
    }

    private List<Map<String, Object>> list() {
        File[] files = directory.listFiles(file -> file.getName().endsWith(EXTENSION) && file.isFile());
        List<QuincyArchive.Lesson> lessons = new ArrayList<>();
        if (files != null) {
            for (File file : files) {
                try {
                    QuincyArchive.Lesson lesson = QuincyArchive.readStored(file);
                    if (file.getName().equals(lesson.id() + EXTENSION)) lessons.add(lesson);
                } catch (IOException ignored) {
                    // A corrupt saved archive cannot prevent other lessons from opening.
                }
            }
        }
        lessons.sort(Comparator.comparing(QuincyArchive.Lesson::title, String.CASE_INSENSITIVE_ORDER)
                .thenComparing(QuincyArchive.Lesson::id));
        List<Map<String, Object>> result = new ArrayList<>();
        for (QuincyArchive.Lesson lesson : lessons) result.add(lesson.message());
        return result;
    }

    private void pick(int request, String id, String title, MethodChannel.Result result) {
        if (pending != null) {
            result.error("library_busy", null, null);
            return;
        }
        if (request == EXPORT_PACKAGE && (id == null || !packageId(id) || !packageFile(id).isFile())) {
            result.error("invalid_package", null, null);
            return;
        }
        Intent picker = new Intent(request == IMPORT_PACKAGE ? Intent.ACTION_OPEN_DOCUMENT : Intent.ACTION_CREATE_DOCUMENT);
        picker.addCategory(Intent.CATEGORY_OPENABLE);
        picker.setType(request == IMPORT_PACKAGE ? "*/*" : "application/octet-stream");
        if (request == EXPORT_PACKAGE) {
            String base = title == null ? "" : title.replaceAll("[\\\\/:*?\"<>|\\p{Cntrl}]", "_").trim();
            if (base.isEmpty()) base = id;
            if (base.length() > 80) base = base.substring(0, 80);
            picker.putExtra(Intent.EXTRA_TITLE, base + EXTENSION);
        }
        pending = new Pick(request, id, result);
        try {
            activity.startActivityForResult(picker, request);
        } catch (RuntimeException error) {
            pending = null;
            result.error("picker_unavailable", null, null);
        }
    }

    boolean onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode != IMPORT_PACKAGE && requestCode != EXPORT_PACKAGE) return false;
        Pick pick = pending;
        pending = null;
        if (pick == null || pick.request() != requestCode) return true;
        Uri uri = resultCode == Activity.RESULT_OK && data != null ? data.getData() : null;
        if (uri == null) {
            pick.result().success(null);
        } else if (requestCode == IMPORT_PACKAGE) {
            run(pick.result(), () -> importFrom(uri).message());
        } else {
            run(pick.result(), () -> exportTo(pick.id(), uri));
        }
        return true;
    }

    private QuincyArchive.Lesson importFrom(Uri uri) throws IOException {
        Files.createDirectories(directory.toPath());
        File staged = File.createTempFile("import-", ".part", directory);
        try {
            try (InputStream input = resolver.openInputStream(uri);
                 OutputStream output = new FileOutputStream(staged)) {
                copy(input, output);
            }
            QuincyArchive.Lesson lesson = QuincyArchive.verify(staged);
            File target = packageFile(lesson.id());
            if (target.exists()) {
                if (!sameBytes(target, staged)) throw new IOException("package_conflict");
                return lesson;
            }
            Files.move(staged.toPath(), target.toPath(), StandardCopyOption.ATOMIC_MOVE);
            return lesson;
        } finally {
            Files.deleteIfExists(staged.toPath());
        }
    }

    private boolean exportTo(String id, Uri uri) throws IOException {
        File archive = packageFile(id);
        QuincyArchive.verify(archive);
        try (InputStream input = new FileInputStream(archive);
             OutputStream output = resolver.openOutputStream(uri, "wt")) {
            copy(input, output);
        }
        return true;
    }

    private static void copy(InputStream input, OutputStream output) throws IOException {
        if (input == null || output == null) throw new IOException("package_io");
        byte[] buffer = new byte[8192];
        long total = 0;
        int count;
        while ((count = input.read(buffer)) != -1) {
            if ((total += count) > QuincyArchive.MAX_ARCHIVE_BYTES) throw new IOException("package_too_large");
            output.write(buffer, 0, count);
        }
    }

    private static boolean sameBytes(File first, File second) throws IOException {
        if (first.length() != second.length()) return false;
        try (InputStream a = new FileInputStream(first); InputStream b = new FileInputStream(second)) {
            byte[] left = new byte[8192];
            byte[] right = new byte[8192];
            int count;
            while ((count = a.read(left)) != -1) {
                if (b.read(right) != count) return false;
                for (int i = 0; i < count; i++) {
                    if (left[i] != right[i]) return false;
                }
            }
            return b.read() == -1;
        }
    }

    private static boolean packageId(String id) {
        return id != null && id.matches("[0-9a-f]{12}");
    }

    private File packageFile(String id) {
        if (!packageId(id)) throw new IllegalArgumentException("invalid_package");
        return new File(directory, id + EXTENSION);
    }

    private void run(MethodChannel.Result result, Callable<Object> action) {
        worker.execute(() -> {
            Object value = null;
            String code = null;
            try {
                value = action.call();
            } catch (Exception error) {
                String message = error.getMessage();
                code = message == null ? "package_io" : switch (message) {
                    case "invalid_package", "unsupported_package", "package_too_large", "package_conflict",
                            "bad_preview", "package_io", "bad_sound", "sound_too_long", "playback_failed" -> message;
                    default -> error instanceof java.util.zip.ZipException ? "invalid_package" : "package_io";
                };
            }
            Object reply = value;
            String failure = code;
            activity.runOnUiThread(() -> {
                if (closed) return;
                if (failure == null) result.success(reply);
                else result.error(failure, null, null);
            });
        });
    }

    void stopSound() {
        if (recording != null) recording.stop();
        recording = null;
    }

    void close() {
        stopSound();
        closed = true;
        pending = null;
        channel.setMethodCallHandler(null);
        worker.shutdown();
    }
}
