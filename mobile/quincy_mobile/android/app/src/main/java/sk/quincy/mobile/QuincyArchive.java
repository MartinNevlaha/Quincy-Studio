package sk.quincy.mobile;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

final class QuincyArchive {
    static final long MAX_ARCHIVE_BYTES = 64L * 1024 * 1024;
    private static final long MAX_TOTAL_BYTES = 128L * 1024 * 1024;
    private static final int MAX_MEMBER_BYTES = 32 * 1024 * 1024;
    private static final int MAX_PMD_BYTES = 512 * 1024;
    static final int SAMPLE_RATE = 16000;
    private static final int MAX_SOUND_BYTES = 120 * SAMPLE_RATE * Short.BYTES;
    private static final int MAX_ENTRIES = 4000;
    private static final int MAX_METADATA_BYTES = 1024 * 1024;
    private static final String MANIFEST = "manifest.json";
    private static final String LICENSE = "license.json";
    private static final String INTEGRITY = "integrity.sha256";
    private static final Set<String> METADATA = new HashSet<>(Arrays.asList(MANIFEST, LICENSE, INTEGRITY));

    private QuincyArchive() {}

    record Lesson(String id, String title, String language, List<String> drawings, List<String> sounds,
                  Map<String, List<Map<String, String>>> spelling) {
        Map<String, Object> message() {
            Map<String, Object> values = new HashMap<>();
            values.put("id", id);
            values.put("title", title);
            values.put("language", language);
            values.put("drawings", drawings);
            values.put("sounds", sounds);
            values.put("spelling", spelling);
            return values;
        }
    }

    static Lesson verify(File path) throws IOException {
        return readLesson(path, true);
    }

    static Lesson readStored(File path) throws IOException {
        return readLesson(path, false);
    }

    private static Lesson readLesson(File path, boolean verifyBytes) throws IOException {
        if (path.length() > MAX_ARCHIVE_BYTES) throw invalid("package_too_large");
        try (ZipFile zip = new ZipFile(path)) {
            if (zip.size() > MAX_ENTRIES) throw invalid("package_too_large");
            Set<String> names = new HashSet<>();
            long total = 0;
            var entries = zip.entries();
            while (entries.hasMoreElements()) {
                ZipEntry entry = entries.nextElement();
                String name = entry.getName();
                if (entry.isDirectory() || !safeName(name) || !names.add(name)) {
                    throw invalid("invalid_package");
                }
                long size = entry.getSize();
                if (size < 0 || size > MAX_MEMBER_BYTES || (total += size) > MAX_TOTAL_BYTES) {
                    throw invalid("package_too_large");
                }
            }
            if (!names.containsAll(METADATA)) throw invalid("invalid_package");
            names.removeAll(METADATA);
            JSONObject manifest = readMetadata(zip, MANIFEST);
            if (!"1.0".equals(manifest.getString("format_version"))) throw invalid("unsupported_package");
            String id = manifest.getString("id");
            String title = manifest.getString("title").trim();
            String language = manifest.getString("language");
            if (!id.matches("[0-9a-f]{12}") || title.isEmpty() || title.length() > 256
                    || !language.matches("[a-zA-Z0-9_-]{1,16}")
                    || manifest.getInt("file_count") != names.size() || names.isEmpty()) {
                throw invalid("invalid_package");
            }
            readMetadata(zip, LICENSE);
            JSONObject expected = readMetadata(zip, INTEGRITY);
            if (expected.length() != names.size()) throw invalid("invalid_package");
            List<String> drawings = new ArrayList<>();
            List<String> sounds = new ArrayList<>();
            for (String name : names) {
                String hash = expected.getString(name);
                if (!hash.matches("[0-9a-f]{64}")) throw invalid("invalid_package");
                ZipEntry entry = zip.getEntry(name);
                if (verifyBytes && !hash.equals(hashEntry(zip, entry))) throw invalid("invalid_package");
                if (name.toLowerCase(Locale.ROOT).endsWith(".pmd") && entry.getSize() <= MAX_PMD_BYTES) {
                    drawings.add(name);
                }
                if (name.toLowerCase(Locale.ROOT).endsWith(".snd")) sounds.add(name);
            }
            Collections.sort(drawings);
            Collections.sort(sounds);
            return new Lesson(id, title, language, Collections.unmodifiableList(drawings),
                    Collections.unmodifiableList(sounds), spelling(zip, names));
        } catch (JSONException error) {
            throw new IOException("invalid_package", error);
        }
    }

    // Read only the observed contiguous letter questions. Other quizzes stay
    // independent. Use archive paths rather than inferring a word from its title.
    private static final String CLIP = "([a-zA-Z0-9_./-]{1,160}\\.snd)";
    private static final Pattern INTRO = Pattern.compile("\\{\\[P:/" + CLIP + "\\](?:\\[B:\\])?\\}", Pattern.CASE_INSENSITIVE);
    private static final Pattern TURN = Pattern.compile(
            "\\{\\[C:([A-Za-z])\\]\\[a:/" + CLIP + "\\]\\[b:/" + CLIP
            + "\\]\\[c:/([a-zA-Z0-9_./-]{1,160}\\.pmd)\\]\\[e:/" + CLIP + "\\]\\}", Pattern.CASE_INSENSITIVE);

    static List<Map<String, String>> spellingTurns(String program, String folder, Map<String, String> files) {
        List<Map<String, String>> turns = new ArrayList<>();
        String prompt = null;
        for (String line : program.split("\\r?\\n")) {
            line = line.trim();
            if (line.isEmpty()) continue;
            var question = TURN.matcher(line);
            if (!question.matches()) {
                if (!turns.isEmpty()) break;
                var intro = INTRO.matcher(line);
                prompt = intro.matches() ? files.get(intro.group(1).toLowerCase(Locale.ROOT)) : null;
                continue;
            }
            if (prompt == null || turns.size() == 32) return Collections.emptyList();
            Map<String, String> step = new HashMap<>();
            step.put("letter", question.group(1).toUpperCase(Locale.ROOT));
            step.put("prompt", prompt);
            int i = 2;
            for (String role : new String[]{"correct", "wrong", "drawing", "tip"}) {
                String path = files.get(question.group(i++).toLowerCase(Locale.ROOT));
                if (path == null) return Collections.emptyList();
                if (role.equals("drawing") && !path.startsWith(folder)) return Collections.emptyList();
                step.put(role, path);
            }
            turns.add(step);
        }
        return turns.size() >= 2 ? turns : Collections.emptyList();
    }

    private static Map<String, List<Map<String, String>>> spelling(ZipFile zip, Set<String> names) throws IOException {
        Map<String, String> files = new HashMap<>();
        for (String name : names) files.put(name.toLowerCase(Locale.ROOT), name);
        Map<String, List<Map<String, String>>> result = new HashMap<>();
        long remaining = MAX_METADATA_BYTES;
        for (String name : names) {
            if (!name.toLowerCase(Locale.ROOT).endsWith("/01.ias")) continue;
            ZipEntry entry = zip.getEntry(name);
            if (entry.getSize() > Math.min(65536, remaining)) continue;
            remaining -= entry.getSize();
            String folder = name.substring(0, name.lastIndexOf('/') + 1);
            String program = new String(readBytes(zip, entry, 65536, "bad_preview"), StandardCharsets.US_ASCII);
            var turns = spellingTurns(program, folder, files);
            if (!turns.isEmpty()) result.put(folder, turns);
        }
        return result;
    }

    static List<List<List<Double>>> preview(File path, String name) throws IOException {
        if (name == null || !safeName(name) || !name.toLowerCase(Locale.ROOT).endsWith(".pmd")) {
            throw invalid("bad_preview");
        }
        try (ZipFile zip = new ZipFile(path)) {
            return PmdPreview.parse(readBytes(zip, zip.getEntry(name), MAX_PMD_BYTES, "bad_preview"));
        }
    }

    static byte[] sound(File path, String name) throws IOException {
        if (name == null || !safeName(name) || !name.toLowerCase(Locale.ROOT).endsWith(".snd")) {
            throw invalid("bad_sound");
        }
        try (ZipFile zip = new ZipFile(path)) {
            ZipEntry entry = zip.getEntry(name);
            if (entry == null || entry.getSize() <= 0 || entry.getSize() % Short.BYTES != 0) {
                throw invalid("bad_sound");
            }
            if (entry.getSize() > MAX_SOUND_BYTES) throw invalid("sound_too_long");
            return playbackPcm(readBytes(zip, entry, MAX_SOUND_BYTES, "bad_sound"));
        }
    }

    // Quincy 117 stores unsigned 12-bit samples in little-endian words.
    // Earlier Studio archives already contain signed PCM16 for AudioTrack.
    static byte[] playbackPcm(byte[] bytes) {
        boolean nonzero = false;
        for (int i = 0; i < bytes.length; i += 2) {
            if ((bytes[i + 1] & 0xf0) != 0) return bytes;
            if (bytes[i] != 0 || bytes[i + 1] != 0) nonzero = true;
        }
        if (!nonzero) return bytes;
        for (int i = 0; i < bytes.length; i += 2) {
            int word = (bytes[i] & 0xff) | (bytes[i + 1] << 8);
            int sample = (word - 2048) << 4;
            bytes[i] = (byte) sample;
            bytes[i + 1] = (byte) (sample >> 8);
        }
        return bytes;
    }

    private static JSONObject readMetadata(ZipFile zip, String name) throws IOException, JSONException {
        byte[] contents = readBytes(zip, zip.getEntry(name), MAX_METADATA_BYTES, "invalid_package");
        return new JSONObject(new String(contents, StandardCharsets.UTF_8));
    }

    private static byte[] readBytes(ZipFile zip, ZipEntry entry, int limit, String code) throws IOException {
        if (entry == null || entry.getSize() < 0 || entry.getSize() > limit) throw invalid(code);
        try (InputStream input = zip.getInputStream(entry)) {
            ByteArrayOutputStream out = new ByteArrayOutputStream((int) entry.getSize());
            byte[] buffer = new byte[8192];
            int count;
            while ((count = input.read(buffer)) != -1) {
                if (out.size() + count > entry.getSize()) throw invalid(code);
                out.write(buffer, 0, count);
            }
            if (out.size() != entry.getSize()) throw invalid(code);
            return out.toByteArray();
        }
    }

    private static String hashEntry(ZipFile zip, ZipEntry entry) throws IOException {
        MessageDigest digest = sha256();
        try (InputStream input = zip.getInputStream(entry)) {
            byte[] buffer = new byte[8192];
            long bytes = 0;
            int count;
            while ((count = input.read(buffer)) != -1) {
                if ((bytes += count) > entry.getSize()) throw invalid("invalid_package");
                digest.update(buffer, 0, count);
            }
            if (bytes != entry.getSize()) throw invalid("invalid_package");
        }
        StringBuilder hash = new StringBuilder(64);
        for (byte value : digest.digest()) {
            hash.append(Character.forDigit((value & 0xF0) >>> 4, 16));
            hash.append(Character.forDigit(value & 0x0F, 16));
        }
        return hash.toString();
    }

    private static MessageDigest sha256() {
        try {
            return MessageDigest.getInstance("SHA-256");
        } catch (NoSuchAlgorithmException impossible) {
            throw new AssertionError(impossible);
        }
    }

    private static boolean safeName(String name) {
        if (name.length() > 240 || name.contains("\\") || name.contains(":")) return false;
        if (name.chars().anyMatch(Character::isISOControl)) return false;
        for (String part : name.split("/", -1)) {
            if (part.isEmpty() || part.equals(".") || part.equals("..")) return false;
        }
        return true;
    }

    private static IOException invalid(String code) {
        return new IOException(code);
    }
}
