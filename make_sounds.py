"""
Generate the scoreboard caller's sound clips: ~/piper/bin/python make_sounds.py [--voice PATH].

Needs Piper (a neural text-to-speech that runs offline on the Pi) in its own
virtualenv, a voice model and ffmpeg:

    python3 -m venv ~/piper && ~/piper/bin/pip install piper-tts
    ~/piper/bin/python -m piper.download_voices --data-dir ~/piper/voices en_US-ryan-high

Writes one MP3 per call to dart_scoring/static/sounds/ (committed, so the Pi
doesn't need Piper to play them): every turn score 0-180 as score_N.mp3 and the
calls in CALLS. The page falls back to the browser's own voice for a missing clip.
"""

import argparse
import subprocess
import tempfile
import wave
from pathlib import Path

SOUND_DIR = Path(__file__).resolve().parent / "dart_scoring" / "static" / "sounds"
DEFAULT_VOICE = Path.home() / "piper" / "voices" / "en_US-ryan-high.onnx"
LENGTH_SCALE = 1.1   # a little slower than normal speech, like a caller

CALLS = {
    "game_on": "Game on!",
    "bullseye": "Bullseye!",
    "bust": "Bust!",
    "game_shot": "Game shot!",
    "score_0": "No score.",
    "score_180": "One hundred... and eighty!",
}

ONES = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
        "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
        "eighteen", "nineteen"]
TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def words(number: int) -> str:
    """1-199 in words, the way a darts caller says them: 'one hundred and forty'."""
    if number >= 100:
        rest = number - 100
        return "one hundred" + (f" and {words(rest)}" if rest else "")
    if number < 20:
        return ONES[number]
    return TENS[number // 10] + (f"-{ONES[number % 10]}" if number % 10 else "")


def phrases() -> dict[str, str]:
    """Every clip name and what it says."""
    calls = {f"score_{n}": words(n).capitalize() + "!" for n in range(1, 180)}
    calls.update(CALLS)
    return calls


def main():
    """Synthesize every phrase and save it as a loudness-normalized MP3."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("--voice", type=Path, default=DEFAULT_VOICE)
    args = parser.parse_args()

    from piper import PiperVoice, SynthesisConfig  # pylint: disable=import-outside-toplevel
    voice = PiperVoice.load(str(args.voice))
    config = SynthesisConfig(length_scale=LENGTH_SCALE)
    SOUND_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "raw.wav"
        for name, text in phrases().items():
            with wave.open(str(raw), "wb") as wav:
                voice.synthesize_wav(text, wav, syn_config=config)
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(raw),
                            "-af", "loudnorm=I=-14", "-ar", "44100", "-b:a", "64k",
                            str(SOUND_DIR / f"{name}.mp3")], check=True)
            print(name, text)


if __name__ == "__main__":
    main()
