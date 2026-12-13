import base64
from io import BytesIO
import wave

from quincy_formats import PmdDrawing, PmdPoint, PmdSegment, write_pmd
from scripts.quincy_sd_simulator import collect


def test_collect_reads_ias_and_embeds_exact_pcm_and_decoded_pmd(tmp_path):
    root = tmp_path / "SD"
    card = root / "apple00"
    card.mkdir(parents=True)
    sample = b"\x18\x08" * 160
    (card / "s.snd").write_bytes(sample)
    (card / "01.ias").write_text("{[P:/apple00/s.snd][D:/apple00/d.pmd][B:]}\n")
    write_pmd(card / "d.pmd", PmdDrawing(None, (
        PmdSegment((PmdPoint(45.0, 100.0), PmdPoint(46.0, 101.0))),
    )))

    data = collect(root, ["apple00"], audio=True)
    assert data["cards"]["apple00"]["lines"] == [[
        ["P", "/apple00/s.snd"], ["D", "/apple00/d.pmd"], ["B", ""],
    ]]
    media = data["assets"]["/apple00/s.snd"]
    assert media["durationMs"] == 10
    audio = base64.b64decode(media["wav"].split(",", 1)[1])
    with wave.open(BytesIO(audio)) as clip:
        assert clip.getframerate() == 16000
        assert clip.getnchannels() == 1
        assert clip.readframes(clip.getnframes()) == b"\x80\x01" * 160
    [line] = data["assets"]["/apple00/d.pmd"]["paths"]
    assert len(line) == 2 and line[0] != line[1]
    assert "wav" not in collect(root, ["apple00"], audio=False)["assets"]["/apple00/s.snd"]
