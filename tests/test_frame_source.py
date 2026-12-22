"""Pruebas de la fuente de cuadros para la navegación de anotación."""

import cv2
import numpy as np

from carcounter.frame_source import FrameSource, PlaybackSource


def _write_clip(path, count=60, size=(64, 48)):
    width, height = size
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (width, height))
    for index in range(1, count + 1):
        frame = np.zeros((height, width, 3), dtype=np.uint8)
        for bit in range(6):  # número de cuadro en bits: bloques 8x8 robustos a compresión
            if index & (1 << bit):
                frame[0:8, bit * 10:bit * 10 + 8] = 255
        writer.write(frame)
    writer.release()


def _decode(frame):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    value = 0
    for bit in range(6):
        if gray[0:8, bit * 10:bit * 10 + 8].mean() > 100:
            value |= 1 << bit
    return value


def test_exact_alignment_in_mixed_navigation(tmp_path):
    clip = tmp_path / "clip.mp4"
    _write_clip(clip)
    with FrameSource(clip) as source:
        assert source.total_frames == 60
        # adelante de a uno, salto largo, atrás con caché, extremos
        for number in (10, 11, 12, 5, 50, 10, 1, 60, 30, 29, 2, 58):
            assert _decode(source.frame(number)) == number


def test_returned_frames_are_independent_copies(tmp_path):
    clip = tmp_path / "clip.mp4"
    _write_clip(clip)
    with FrameSource(clip) as source:
        frame = source.frame(10)
        frame[:] = 0
        assert _decode(source.frame(10)) == 10


def test_navigation_clamped_and_invalid_video_rejected(tmp_path):
    clip = tmp_path / "clip.mp4"
    _write_clip(clip)
    with FrameSource(clip) as source:
        assert _decode(source.frame(0)) == 1
        assert _decode(source.frame(999)) == 60
    import pytest
    with pytest.raises(ValueError, match="no se pudo abrir"):
        FrameSource(tmp_path / "no-existe.mp4")


def test_playback_source_lands_on_the_exact_frame(tmp_path):
    clip = tmp_path / "clip.mp4"
    _write_clip(clip)
    with PlaybackSource(clip, 10) as source:
        for number in (1, 14, 15, 16, 40, 39, 7, 60, 2, 59, 31):
            assert _decode(source.frame(number)) == number


def test_playback_source_falls_back_without_the_hardware_decoder(tmp_path, monkeypatch):
    monkeypatch.setattr("carcounter.frame_source.sys.platform", "linux")
    clip = tmp_path / "clip.mp4"
    _write_clip(clip)
    with PlaybackSource(clip, 10) as source:
        assert not source.hardware and _decode(source.frame(33)) == 33
