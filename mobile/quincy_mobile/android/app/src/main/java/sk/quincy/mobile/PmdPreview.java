package sk.quincy.mobile;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

final class PmdPreview {
    private PmdPreview() {}

    static List<List<List<Double>>> parse(byte[] bytes) throws IOException {
        ByteBuffer data = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN);
        if (data.remaining() < 5 || data.get() != 1) throw invalid();
        int segments = data.getInt();
        if (segments < 1 || segments > data.remaining() / Integer.BYTES) throw invalid();
        List<List<List<Double>>> drawing = new ArrayList<>();
        for (int i = 0; i < segments; i++) {
            if (data.remaining() < Integer.BYTES) throw invalid();
            int points = data.getInt();
            if (points < 0 || points > data.remaining() / (2 * Float.BYTES)) throw invalid();
            List<List<Double>> stroke = new ArrayList<>();
            for (int point = 0; point < points; point++) {
                float left = data.getFloat();
                float right = data.getFloat();
                if (!Float.isFinite(left) || !Float.isFinite(right)) throw invalid();
                stroke.add(toPosition(left, right));
            }
            if (!stroke.isEmpty()) drawing.add(stroke);
        }
        if (data.hasRemaining() || drawing.isEmpty()) throw invalid();
        return drawing;
    }

    // Same forward kinematics as quincy_formats.kinematics. No motor control is performed.
    private static List<Double> toPosition(float left, float right) {
        double l = Math.toRadians(left);
        double r = Math.toRadians(180 - right);
        double leftX = -(Math.cos(l) * 11 + 1.25);
        double leftY = Math.sin(l) * 11;
        double rightX = Math.cos(r) * 11 + 1.25;
        double rightY = Math.sin(r) * 11;
        double half = Math.hypot(rightX - leftX, rightY - leftY) / 2;
        double height = Math.sqrt(Math.abs(121 - half * half));
        double x = (leftX + rightX) / 2;
        double y = (leftY + rightY) / 2;
        double angle = x == 0 && y == 0 ? 0 : Math.atan(x / y);
        // The motors face the child. Match Studio's paper view, including letters.
        return Arrays.asList(-(x + Math.sin(angle) * height), y + Math.cos(angle) * height);
    }

    private static IOException invalid() {
        return new IOException("bad_preview");
    }
}
