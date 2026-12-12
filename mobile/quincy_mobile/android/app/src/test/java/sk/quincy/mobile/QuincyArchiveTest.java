package sk.quincy.mobile;

import java.io.File;
import java.io.IOException;
import java.util.List;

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
        File fixture = new File(args[0]);
        QuincyArchive.Lesson lesson = QuincyArchive.verify(fixture);
        if (!"Ovocie".equals(lesson.title()) || lesson.drawings().isEmpty()) {
            throw new AssertionError("Studio manifest or drawings missing: " + lesson);
        }
        List<?> strokes = QuincyArchive.preview(fixture, lesson.drawings().get(0));
        if (strokes.isEmpty()) throw new AssertionError("Studio PMD preview is empty");
        for (int i = 1; i < args.length; i++) reject(args[i]);
        System.out.println("Studio metadata, PMD preview and " + (args.length - 1) + " malformed archives verified");
    }
}
