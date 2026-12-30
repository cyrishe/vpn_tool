import subprocess as sp

pieces = []


def part(idx, a, b, t, v, speed=1):
    pieces.append(
        f"[{idx}:a]atrim={a}:{b},asetpts=PTS-STARTPTS,afade=in:st=0:d=0.009,afade=out:st={b - a - 0.027}:d=0.026,asetrate={round(48000 * speed)},aresample=48000,volume={v}dB,adelay={round(t * 1000)}:all=1[x{len(pieces)}]"
    )


# Split the narration to leave room for the picker at 7.62s.
part(0, 0, 0.685, 0, 10)
part(0, 1.301, 2.63, 1.02, 10)
part(0, 2.63, 7.62, 2.63, 10)
part(0, 7.62, 27, 11.12, 10)
part(1, 0, 0.42, 8.54, -2)
part(1, 1.73, 2.72, 8.64, -9, 1.35)
part(1, 0, 0.42, 11.67, -2)
fx = [(0, 0.42), (1.73, 2.72), (3, 4.12), (4.53, 5.65)]
for i, t, db, s in [
    (1, 0, -9, 1.3),
    (0, 2.52, -8, 1.24),
    (0, 3.77, -3, 1),
    (2, 4.14, -6, 1.15),
    (1, 7.42, -9, 1.28),
    (0, 9.83, -2, 1),
    (2, 10.68, -3, 1),
    (1, 12.26, -10, 1.4),
    (0, 18.17, -3, 1),
    (3, 18.67, -5, 1),
    (1, 20.38, -10, 1.25),
    (1, 22.12, -6, 1.23),
    (0, 22.3, -8, 0.95),
    (0, 22.72, -8, 1.14),
    (0, 23.14, -8, 1.3),
    (2, 25.95, -7, 1.07),
]:
    part(1, *fx[i], t + (3.5 if t > 7.6 else 0), db, s)
filters = (
    ";".join(pieces)
    + ";"
    + "".join(f"[x{i}]" for i in range(len(pieces)))
    + f"amix=inputs={len(pieces)}:normalize=0,apad,atrim=end=31.5,alimiter=limit=0.92:level=0:latency=1[out]"
)
sp.run(
    [
        "ffmpeg",
        "-loglevel",
        "error",
        "-y",
        "-i",
        "assets/narration.wav",
        "-i",
        "assets/effects.wav",
        "-filter_complex",
        filters,
        "-map",
        "[out]",
        "build/mix.wav",
    ],
    check=True,
)
