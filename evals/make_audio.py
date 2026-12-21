"""Regenerate the spelled_email caller audio with macOS `say` (16 kHz mono). The wavs are committed."""

import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from evals.cases import SPELLED_EMAIL

AUDIO_DIR = Path(__file__).parent / "audio"


def render(voice: str, wav: str, line: str) -> None:
    subprocess.run(["say", "-v", voice, "-o", str(AUDIO_DIR / wav), "--data-format=LEI16@16000", line], check=True)
    print(wav, "|", line)


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        jobs = [pool.submit(render, c.voice, wav, line)
                for c in SPELLED_EMAIL for line, wav in zip(c.lines, c.audio, strict=True)]
        for job in jobs:
            job.result()
