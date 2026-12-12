package sk.quincy.mobile;

/** Image and score processing shared by the Android runner and host fixtures. */
final class VisionPipeline {
    private static final int CANVAS_SIZE = 64;
    private static final int INK_SIZE = 52;
    private static final int TENSOR_SIZE = 32;
    private static final int FOREGROUND_INK = 60;

    private VisionPipeline() {}

    record Decision(int index, double confidence) {}

    static Decision decide(float[] logits, double temperature, double threshold) {
        if (logits.length == 0) throw new IllegalArgumentException("Empty scores");
        int best = 0;
        for (int index = 0; index < logits.length; index++) {
            if (!Float.isFinite(logits[index])) throw new IllegalArgumentException("Invalid score");
            if (logits[index] > logits[best]) best = index;
        }
        double weight = 0;
        for (float logit : logits) weight += Math.exp(((double) logit - logits[best]) / temperature);
        double confidence = 1 / weight;
        return new Decision(confidence >= threshold ? best : -1, confidence);
    }

    /** Match the image-pilot training contract. Pixels are unpremultiplied sRGB ARGB. */
    static float[] tensor(int[] pixels, int width, int height) {
        int left = width;
        int right = -1;
        int top = height;
        int bottom = -1;
        for (int y = 0; y < height; y++) {
            for (int x = 0; x < width; x++) {
                int pixel = pixels[y * width + x];
                int strongestInk = 255 - Math.min((pixel >> 16) & 255, Math.min((pixel >> 8) & 255, pixel & 255));
                if (compositeInk(strongestInk, pixel >>> 24) >= FOREGROUND_INK) {
                    left = Math.min(left, x);
                    right = Math.max(right, x);
                    top = Math.min(top, y);
                    bottom = Math.max(bottom, y);
                }
            }
        }
        if (right < 0) return null;

        int cropWidth = right - left + 1;
        int cropHeight = bottom - top + 1;
        double scale = (double) INK_SIZE / Math.max(cropWidth, cropHeight);
        int fittedWidth = Math.max(1, (int) Math.rint(cropWidth * scale));
        int fittedHeight = Math.max(1, (int) Math.rint(cropHeight * scale));
        int padX = (CANVAS_SIZE - fittedWidth) / 2;
        int padY = (CANVAS_SIZE - fittedHeight) / 2;
        int[] canvas = new int[CANVAS_SIZE * CANVAS_SIZE];
        double stepX = (double) cropWidth / fittedWidth;
        double stepY = (double) cropHeight / fittedHeight;
        for (int y = 0; y < fittedHeight; y++) {
            for (int x = 0; x < fittedWidth; x++) {
                int position = (y + padY) * CANVAS_SIZE + x + padX;
                canvas[position] = sampleInk(pixels, width,
                        left + x * stepX, top + y * stepY,
                        Math.min(right + 1, left + (x + 1) * stepX),
                        Math.min(bottom + 1, top + (y + 1) * stepY));
            }
        }

        int planeSize = TENSOR_SIZE * TENSOR_SIZE;
        float[] tensor = new float[3 * planeSize];
        for (int y = 0; y < TENSOR_SIZE; y++) {
            for (int x = 0; x < TENSOR_SIZE; x++) {
                int source = y * 2 * CANVAS_SIZE + x * 2;
                int position = y * TENSOR_SIZE + x;
                for (int channel = 0; channel < 3; channel++) {
                    int shift = (2 - channel) * 8;
                    int sum = ((canvas[source] >> shift) & 255) + ((canvas[source + 1] >> shift) & 255)
                            + ((canvas[source + CANVAS_SIZE] >> shift) & 255)
                            + ((canvas[source + CANVAS_SIZE + 1] >> shift) & 255);
                    tensor[channel * planeSize + position] = ((sum + 2) / 4) / 255.0f;
                }
            }
        }
        return tensor;
    }

    private static int compositeInk(int ink, int alpha) {
        return (ink * alpha + 127) / 255;
    }

    private static int sampleInk(int[] pixels, int width, double x0, double y0, double x1, double y1) {
        double red = 0;
        double green = 0;
        double blue = 0;
        int endX = (int) Math.ceil(x1);
        int endY = (int) Math.ceil(y1);
        for (int y = (int) y0; y < endY; y++) {
            double vertical = Math.min(y + 1, y1) - Math.max(y, y0);
            for (int x = (int) x0; x < endX; x++) {
                double area = vertical * (Math.min(x + 1, x1) - Math.max(x, x0));
                int pixel = pixels[y * width + x];
                int alpha = pixel >>> 24;
                red += area * compositeInk(255 - ((pixel >> 16) & 255), alpha);
                green += area * compositeInk(255 - ((pixel >> 8) & 255), alpha);
                blue += area * compositeInk(255 - (pixel & 255), alpha);
            }
        }
        double area = (x1 - x0) * (y1 - y0);
        return ((int) Math.rint(red / area) << 16)
                | ((int) Math.rint(green / area) << 8)
                | (int) Math.rint(blue / area);
    }
}
