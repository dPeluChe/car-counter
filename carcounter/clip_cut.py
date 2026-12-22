"""Recorta un tramo del video original sin perder ni desplazar cuadros."""
import shutil
import subprocess

import cv2
import numpy as np


def _frames(path, numbers):
    capture, found = cv2.VideoCapture(str(path)), {}
    try:
        for number in sorted(numbers):
            capture.set(cv2.CAP_PROP_POS_FRAMES, number - 1)
            ok, image = capture.read()
            if ok:
                found[number] = image.astype(np.int16)
        return found, int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
    finally:
        capture.release()


def check_alignment(video, clip, start, frames):
    """Los cuadros inicial, medio y final deben parecerse más a su original que a los vecinos."""
    samples = sorted({1, (frames + 1) // 2, frames})
    cut, total = _frames(clip, samples)
    if total != frames or len(cut) != len(samples):
        raise ValueError(f"el recorte tiene {total} cuadros y el tramo {frames}")
    near = {start + number - 1 + shift for number in samples for shift in (-1, 0, 1)}
    source, _ = _frames(video, {number for number in near if number > 0})
    for number in samples:
        gaps = {shift: float(np.abs(cut[number] - source[start + number - 1 + shift]).mean())
                for shift in (-1, 0, 1) if start + number - 1 + shift in source}
        if 0 not in gaps or gaps[0] > min(gaps.values()):
            raise ValueError(f"el cuadro {number} del recorte no corresponde al del video original")


def cut_clip(video, start, frames, target, run=subprocess.run):
    if shutil.which("ffmpeg") is None:
        raise ValueError("falta ffmpeg para recortar el video (brew install ffmpeg)")
    run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-an",
         "-vf", f"select=between(n\\,{start - 1}\\,{start + frames - 2})", "-fps_mode", "passthrough",
         "-frames:v", str(frames), "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
         "-pix_fmt", "yuv420p", str(target)], check=True)
    check_alignment(video, target, start, frames)
