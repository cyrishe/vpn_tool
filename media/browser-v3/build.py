"""Offline render and validation. Never replace the archived MP4."""

import json
import os
from pathlib import Path
import subprocess
import sys

os.chdir(Path(__file__).resolve().parent)


def run(*args):
    subprocess.run(args, check=True)


def verify(movie):
    info = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_streams", "-of", "json", movie]
        )
    )
    video, audio = info["streams"]
    if (
        video["codec_name"],
        video["width"],
        video["height"],
        video["r_frame_rate"],
        video["nb_frames"],
        audio["codec_name"],
        audio["sample_rate"],
    ) != ("h264", 1080, 1920, "30/1", "945", "aac", "48000") or any(
        abs(float(s["duration"]) - 31.5) > 0.03 for s in (video, audio)
    ):
        raise ValueError(f"Unexpected stream format or duration in {movie}")
    run("ffmpeg", "-v", "error", "-xerror", "-i", movie, "-f", "null", "-")
    print(f"{movie} OK · 1080×1920 · 945 frames · 31.5 s · H.264 + AAC")


if __name__ == "__main__":
    if sys.argv[1:] == ["--verify"]:
        verify("jingwei-v3.mp4")
    elif sys.argv[1:]:
        raise SystemExit("Usage: python3 build.py [--verify]")
    else:
        Path("build").mkdir(exist_ok=True)
        run(sys.executable, "mix.py")
        run("node", "render.cjs")
        movie = "build/jingwei-v3.mp4"
        run(
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            "build/video.mp4",
            "-i",
            "build/mix.wav",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            movie,
        )
        verify(movie)
