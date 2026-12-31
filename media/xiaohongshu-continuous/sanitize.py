"""Prepare the recorded browser window for the public repository."""
import json
from pathlib import Path
import subprocess
import sys

if len(sys.argv) != 3:
    raise SystemExit("Usage: python3 sanitize.py RAW_MOV OUTPUT_MP4")
source, target = map(Path, sys.argv[1:])
if source.resolve() == target.resolve():
    raise SystemExit("Input and output must be different files.")
probe = subprocess.check_output([
    "ffprobe", "-v", "error", "-select_streams", "v:0",
    "-show_entries", "stream=width,height,duration", "-of", "json", str(source),
])
stream = json.loads(probe)["streams"][0]
if (stream["width"], stream["height"]) != (4064, 2158) or float(stream["duration"]) < 49:
    raise SystemExit("Unexpected recording size or duration. Review the mask coordinates.")
mask = (
    "fps=30,"
    "drawbox=x=0:y=0:w=iw:h=300:color=0x061c1a:t=fill,"
    "drawbox=x=2950:y=425:w=720:h=105:color=0x075148:t=fill:"
    "enable='between(t,7,24)+gte(t,37)',"
    "drawbox=x=2950:y=605:w=720:h=65:color=0x075148:t=fill:"
    "enable='between(t,7,24)+gte(t,37)'"
)
target.parent.mkdir(parents=True, exist_ok=True)
subprocess.run([
    "ffmpeg", "-v", "error", "-n", "-i", str(source), "-vf", mask, "-t", "49",
    "-an", "-map_metadata", "-1", "-c:v", "libx264", "-threads", "4",
    "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
    "-movflags", "+faststart", str(target),
], check=True)
print("Review the entire result before sharing. Masks are specific to this recording.")
