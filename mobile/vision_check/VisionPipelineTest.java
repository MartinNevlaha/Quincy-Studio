package sk.quincy.mobile;

import java.awt.image.BufferedImage;
import java.io.BufferedOutputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;

import javax.imageio.ImageIO;

/** Host-side regression test for the pixel and confidence pipeline. */
public final class VisionPipelineTest {
    public static void main(String[] args) throws IOException {
        if (args.length == 2) {
            exportFixtureTensors(Path.of(args[0]), Path.of(args[1]));
            return;
        }
        whiteOrTransparentIsBlank();
        transparentPaperAndForegroundThreshold();
        aspectAndRgbChannelOrder();
        temperatureAndThreshold();
        System.out.println("QuincyVision pixel and confidence checks passed");
    }

    private static void exportFixtureTensors(Path manifest, Path output) throws IOException {
        try (var stream = new DataOutputStream(new BufferedOutputStream(Files.newOutputStream(output)))) {
            for (String line : Files.readAllLines(manifest)) {
                BufferedImage image = ImageIO.read(Path.of(line).toFile());
                int width = image.getWidth();
                int height = image.getHeight();
                int[] pixels = image.getRGB(0, 0, width, height, null, 0, width);
                float[] tensor = VisionPipeline.tensor(pixels, width, height);
                if (tensor == null) throw new AssertionError("Unexpected blank fixture: " + line);
                for (float sample : tensor) stream.writeInt(Integer.reverseBytes(Float.floatToIntBits(sample)));
            }
        }
    }

    private static void whiteOrTransparentIsBlank() {
        if (VisionPipeline.tensor(new int[]{0xffffffff, 0x00ff0000}, 2, 1) != null) {
            throw new AssertionError("White and fully transparent pixels should be blank");
        }
    }

    private static void transparentPaperAndForegroundThreshold() {
        if (VisionPipeline.tensor(new int[]{0x3b000000}, 1, 1) != null) {
            throw new AssertionError("Ink below the crop cutoff should be blank");
        }
        float[] tensor = VisionPipeline.tensor(new int[]{0x800000ff}, 1, 1);
        close(pixel(tensor, 0, 16, 16), 128 / 255.0);
        close(pixel(tensor, 1, 16, 16), 128 / 255.0);
        close(pixel(tensor, 2, 16, 16), 0);
    }

    private static void aspectAndRgbChannelOrder() {
        int[] pixels = new int[24];
        Arrays.fill(pixels, 0xffffffff);
        for (int y = 1; y < 3; y++) {
            for (int x = 1; x < 5; x++) pixels[y * 6 + x] = 0xffff0000;
        }
        float[] tensor = VisionPipeline.tensor(pixels, 6, 4);
        close(pixel(tensor, 0, 16, 16), 0);
        close(pixel(tensor, 1, 16, 16), 1);
        close(pixel(tensor, 2, 16, 16), 1);
        close(pixel(tensor, 1, 2, 16), 0);
        close(pixel(tensor, 1, 3, 16), 1);
        close(pixel(tensor, 1, 16, 8), 0);
        close(pixel(tensor, 1, 16, 9), 128 / 255.0);
        close(pixel(tensor, 1, 16, 10), 1);
    }

    private static void temperatureAndThreshold() {
        float[] logits = {-1, 3, 0};
        var accepted = VisionPipeline.decide(logits, 1, 0.7);
        if (accepted.index() != 1) throw new AssertionError("Expected the best class");
        close(accepted.confidence(), 1 / (1 + Math.exp(-4) + Math.exp(-3)));
        var uncertain = VisionPipeline.decide(logits, 4, 0.7);
        if (uncertain.index() != -1) throw new AssertionError("Expected abstention");
        close(uncertain.confidence(), 1 / (1 + Math.exp(-1) + Math.exp(-0.75)));
    }

    private static float pixel(float[] tensor, int channel, int x, int y) {
        return tensor[channel * 32 * 32 + y * 32 + x];
    }

    private static void close(double actual, double expected) {
        if (Math.abs(actual - expected) > 1e-6) {
            throw new AssertionError("Expected " + expected + ", got " + actual);
        }
    }
}
