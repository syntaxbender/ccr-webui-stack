import io
import os
import subprocess
import sys
import tempfile
import threading
import wave
from functools import lru_cache
from pathlib import Path


VOICE_ROOT = Path(os.environ.get("CCR_TTS_VOICE_DIR", "/opt/ccr-voices"))
VOICE_LOCK = threading.Lock()


def available_voices():
    return {path.stem: path for path in VOICE_ROOT.glob("*.onnx") if path.with_suffix(".onnx.json").is_file()}


def prepare_voices():
    configured = os.environ.get("CCR_TTS_VOICES", "").split()
    missing = [name for name in dict.fromkeys(configured) if name not in available_voices()]
    if not missing:
        return
    try:
        VOICE_ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".piper-", dir=VOICE_ROOT) as download_dir:
            subprocess.run(
                [sys.executable, "-m", "piper.download_voices", "--data-dir", download_dir, "--", *missing],
                check=True, timeout=180,
            )
            directory = Path(download_dir)
            for path in directory.glob("*.onnx"):
                config = path.with_suffix(".onnx.json")
                if config.is_file():
                    path.replace(VOICE_ROOT / path.name)
                    config.replace(VOICE_ROOT / config.name)
    except (OSError, subprocess.SubprocessError) as error:
        print(f"Could not prepare Piper voices: {type(error).__name__}", flush=True)


@lru_cache(maxsize=2)
def load_voice(path):
    from piper import PiperVoice

    return PiperVoice.load(path)


def speak(text, voice_path, speed, output_format):
    from piper import SynthesisConfig

    output = io.BytesIO()
    with VOICE_LOCK, wave.open(output, "wb") as wav:
        load_voice(voice_path).synthesize_wav(text, wav, SynthesisConfig(length_scale=1 / speed))
    if output_format == "mp3":
        return subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", "pipe:0", "-f", "mp3", "pipe:1"],
            input=output.getvalue(), capture_output=True, check=True, timeout=15,
        ).stdout, "audio/mpeg"
    return output.getvalue(), "audio/wav"
