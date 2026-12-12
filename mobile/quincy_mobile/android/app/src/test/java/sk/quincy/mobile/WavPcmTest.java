package sk.quincy.mobile;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.Arrays;

public final class WavPcmTest {
    private static byte[] wav(int rate, int channels, int count) {
        ByteBuffer b = ByteBuffer.allocate(56 + 2 * count).order(ByteOrder.LITTLE_ENDIAN);
        b.put(new byte[]{'R', 'I', 'F', 'F'}).putInt(b.capacity() - 8);
        b.put(new byte[]{'W', 'A', 'V', 'E', 'J', 'U', 'N', 'K'}).putInt(3).putInt(0);
        b.put(new byte[]{'f', 'm', 't', ' '}).putInt(16).putShort((short) 1);
        b.putShort((short) channels).putInt(rate).putInt(rate * channels * 2);
        b.putShort((short) (channels * 2)).putShort((short) 16);
        b.put(new byte[]{'d', 'a', 't', 'a'}).putInt(2 * count);
        b.putShort((short) -1234);
        return b.array();
    }

    private static short[] read(byte[] bytes) throws IOException {
        return WavPcm.read(new ByteArrayInputStream(bytes));
    }

    private static void mustReject(byte[] bytes, String reason) throws IOException {
        try {
            read(bytes);
        } catch (IllegalArgumentException error) {
            if (reason.equals(error.getMessage())) return;
            throw error;
        }
        throw new AssertionError("Expected: " + reason);
    }

    public static void main(String[] args) throws IOException {
        byte[] valid = wav(16000, 1, 4000);
        short[] samples = read(valid);
        if (samples.length != 4000 || samples[0] != -1234 || samples[3999] != 0) {
            throw new AssertionError("PCM conversion failed");
        }
        mustReject(wav(44100, 1, 4000), "bad_wav");
        mustReject(wav(16000, 2, 4000), "bad_wav");
        mustReject(Arrays.copyOf(valid, valid.length - 1), "bad_wav");
        mustReject(wav(16000, 1, 3999), "bad_duration");
        mustReject(wav(16000, 1, 240001), "bad_duration");
        System.out.println("Six WAV parser cases passed");
    }
}
