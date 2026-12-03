"""Check that the transcripts are complete before using them.

usage: python3 -I controlla.py AUDIO_DIR TRANSCRIPTS_DIR
For every audio file it reports: missing transcript, last line more than 5 minutes before the end of the audio
(transcription cut short), silences longer than 3 minutes between lines (worth a look: a break, or a stretch
Whisper skipped), the same line repeated 3+ times in a row (a decoding loop). Prints the total word count.
"""
import re
import subprocess
import sys
from pathlib import Path

TS = re.compile(r"^\[(\d+):(\d\d)\] ?(.*)")


def problems(lines: list[str], audio_seconds: float) -> list[str]:
    out, times, texts = [], [], []
    for line in lines:
        if m := TS.match(line):
            times.append(int(m[1]) * 60 + int(m[2]))
            texts.append(m[3].strip())
    if not times:
        return ["nessuna riga trascritta"]
    if not audio_seconds:  # ffprobe failed: the check below would pass a transcript cut short
        out.append("durata dell'audio non letta (ffprobe): controlla a mano che la trascrizione arrivi alla fine")
    elif audio_seconds - times[-1] > 300:
        out.append(f"finisce a {times[-1] // 60} min su {audio_seconds / 60:.0f}")
    out += [f"silenzio di {(b - a) // 60} min dopo {a // 60}:{a % 60:02d}" for a, b in zip(times, times[1:]) if b - a > 180]
    out += [f"riga ripetuta a {times[i] // 60} min: {texts[i][:60]!r}" for i in range(len(texts) - 2)
            if texts[i] and texts[i] == texts[i + 1] == texts[i + 2] and (i == 0 or texts[i - 1] != texts[i])]
    return out


def demo() -> None:
    ok = ["[00:00] hello", "[01:10] world", "[03:30] bye"]
    assert problems(ok, 300) == []
    bad = ["[00:00] a", "[00:05] x", "[00:09] x", "[00:12] x", "[10:00] b"]
    assert problems(bad, 3600) == ["finisce a 10 min su 60", "silenzio di 9 min dopo 0:12", "riga ripetuta a 0 min: 'x'"]
    # ffprobe failed: the end of the transcript cannot be checked, so say so instead of passing it
    assert problems(ok, 0) == ["durata dell'audio non letta (ffprobe): controlla a mano che la trascrizione arrivi alla fine"]


if __name__ == "__main__":
    demo()
    audio_dir, tr_dir = map(Path, sys.argv[1:3])
    words = flagged = 0
    for audio in sorted(audio_dir.glob("*.m4a")):
        t = tr_dir / f"{audio.stem}.txt"
        if not t.exists():
            print(f"MANCA {t.name}")
            flagged += 1
            continue
        lines = t.read_text().splitlines()
        words += sum(len(line.split()) - 1 for line in lines)
        sec = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                    str(audio)], capture_output=True, text=True).stdout.strip() or 0)
        if found := problems(lines, sec):
            flagged += 1
            print(f"DA GUARDARE {t.name}: " + "; ".join(found))
    print(f"{len(list(audio_dir.glob('*.m4a')))} audio, {words} parole trascritte, da guardare: {flagged}")
