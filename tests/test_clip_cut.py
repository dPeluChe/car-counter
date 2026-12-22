import shutil

import cv2
import numpy as np
import pytest

from carcounter.clip_cut import check_alignment, cut_clip

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="requiere ffmpeg")


@pytest.fixture
def video(tmp_path):
    path = tmp_path / "origen.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 30, (160, 96))
    for step in range(30):
        image = np.full((96, 160, 3), 60, np.uint8)
        cv2.rectangle(image, (4 * step, 30), (4 * step + 24, 60), (255, 255, 255), -1)
        writer.write(image)
    writer.release()
    return path


def test_cut_keeps_every_frame_in_place(video, tmp_path):
    cut_clip(video, 11, 12, tmp_path / "tramo.mp4")
    check_alignment(video, tmp_path / "tramo.mp4", 11, 12)
    for start, frames in ((12, 12), (11, 13)):
        with pytest.raises(ValueError):
            check_alignment(video, tmp_path / "tramo.mp4", start, frames)
