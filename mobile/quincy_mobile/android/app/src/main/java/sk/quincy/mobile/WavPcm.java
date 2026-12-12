package sk.quincy.mobile;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;

final class WavPcm {
    static final int SAMPLE_RATE = 16000;
    static final int MAX_SAMPLES = 15 * SAMPLE_RATE;
    private static final int MAX_FILE_BYTES = 1024 * 1024;

    private WavPcm() {}

    static short[] read(InputStream input) throws IOException {
        if (input == null) throw new IllegalArgumentException("bad_wav");
        ByteArrayOutputStream wav = new ByteArrayOutputStream();
        byte[] buffer = new byte[8192];
        int count;
        while ((count = input.read(buffer)) != -1) {
            if (wav.size() + count > MAX_FILE_BYTES) {
                throw new IllegalArgumentException("bad_duration");
            }
            wav.write(buffer, 0, count);
        }
        return decode(ByteBuffer.wrap(wav.toByteArray()).order(ByteOrder.LITTLE_ENDIAN));
    }

    private static short[] decode(ByteBuffer b) {
        if (b.remaining() < 12 || b.getInt() != 0x46464952) throw badWav(); // RIFF
        long end = Integer.toUnsignedLong(b.getInt()) + 8;
        if (end < 12 || end > b.limit() || b.getInt() != 0x45564157) throw badWav(); // WAVE
        int dataOffset = -1;
        int samples = 0;
        boolean pcmFormat = false;
        while (b.position() + 8 <= end) {
            int type = b.getInt();
            long length = Integer.toUnsignedLong(b.getInt());
            long next = b.position() + length + (length & 1);
            if (next > end) throw badWav();
            if (type == 0x20746d66) { // fmt
                if (pcmFormat || length < 16 || b.getShort() != 1 || b.getShort() != 1
                        || b.getInt() != SAMPLE_RATE || b.getInt() != SAMPLE_RATE * 2
                        || b.getShort() != 2 || b.getShort() != 16) {
                    throw badWav();
                }
                pcmFormat = true;
            } else if (type == 0x61746164) { // data
                if (dataOffset != -1 || (length & 1) != 0) throw badWav();
                dataOffset = b.position();
                samples = (int) (length / 2);
            }
            b.position((int) next);
        }
        if (!pcmFormat || dataOffset < 0 || b.position() != end) throw badWav();
        if (samples < SAMPLE_RATE / 4 || samples > MAX_SAMPLES) {
            throw new IllegalArgumentException("bad_duration");
        }
        b.position(dataOffset);
        short[] pcm = new short[samples];
        b.asShortBuffer().get(pcm);
        return pcm;
    }

    private static IllegalArgumentException badWav() {
        return new IllegalArgumentException("bad_wav");
    }
}
