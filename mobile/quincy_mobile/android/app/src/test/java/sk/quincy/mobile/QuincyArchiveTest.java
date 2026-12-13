package sk.quincy.mobile;

import java.io.File;
import java.io.IOException;
import java.util.List;
import java.util.Arrays;
import java.util.zip.ZipFile;

public final class QuincyArchiveTest {
    private static void reject(String path) throws Exception {
        try {
            QuincyArchive.verify(new File(path));
        } catch (IOException expected) {
            return;
        }
        throw new AssertionError("Accepted invalid package: " + path);
    }

    public static void main(String[] args) throws Exception {
        String prompt = "{[P:/cat0000/K00.snd]}\n";
        String turn = "{[C:c][a:/cat0000/K01.snd][b:/Effects/WS.snd][c:/cat0000/K01.pmd][e:/Effects/Tips/U10C.snd]}\n";
        var files = new java.util.HashMap<String,String>();
        for (String file : List.of("cat0000/K00.snd", "cat0000/K01.snd", "cat0000/K01.PMD", "Effects/WS.snd", "Effects/Tips/U10C.snd")) {
            files.put(file.toLowerCase(java.util.Locale.ROOT), file);
        }
        var turns = QuincyArchive.spellingTurns(prompt + turn + turn, "cat0000/", files);
        if (turns.size() != 2 || !turns.get(0).get("letter").equals("C")
                || !turns.get(1).get("drawing").equals("cat0000/K01.PMD")
                || !QuincyArchive.spellingTurns(prompt + turn + prompt + turn, "cat0000/", files).isEmpty()) {
            throw new AssertionError("Spelling order, case or quiz isolation");
        }
        byte[] rawCard = {0, 0, -1, 7, 0, 8, 1, 8, -1, 15};
        byte[] pcm = {0, -128, -16, -1, 0, 0, 16, 0, -16, 127};
        if (!Arrays.equals(QuincyArchive.playbackPcm(rawCard), pcm)
                || !Arrays.equals(QuincyArchive.playbackPcm(pcm.clone()), pcm)) {
            throw new AssertionError("Quincy 117 and legacy Studio playback");
        }
        File fixture = new File(args[0]);
        QuincyArchive.Lesson lesson = QuincyArchive.verify(fixture);
        if (!"Ovocie".equals(lesson.title()) || lesson.drawings().isEmpty()) {
            throw new AssertionError("Studio manifest or drawings missing: " + lesson);
        }
        List<?> strokes = QuincyArchive.preview(fixture, lesson.drawings().get(0));
        if (strokes.isEmpty()) throw new AssertionError("Studio PMD preview is empty");
        if (lesson.sounds().isEmpty() || !lesson.equals(QuincyArchive.readStored(fixture))) {
            throw new AssertionError("Missing or inconsistent stored recordings");
        }
        try (ZipFile zip = new ZipFile(fixture)) {
            for (String name : lesson.sounds()) {
                byte[] samples = QuincyArchive.sound(fixture, name);
                if (samples.length == 0 || samples.length % 2 != 0
                        || !Arrays.equals(samples, QuincyArchive.playbackPcm(zip.getInputStream(zip.getEntry(name)).readAllBytes()))) {
                    throw new AssertionError("Incorrect PCM for " + name);
                }
            }
        }
        for (String name : List.of("../invalid.snd", "missing.snd", lesson.drawings().get(0))) {
            try {
                QuincyArchive.sound(fixture, name);
                throw new AssertionError("Expected audio rejection");
            } catch (IOException expected) {
                if (!"bad_sound".equals(expected.getMessage())) throw expected;
            }
        }
        for (int i = 1; i < args.length; i++) reject(args[i]);
        System.out.println("Studio metadata, PMD preview and " + (args.length - 1) + " malformed archives verified");
    }
}
