import cv2
import numpy as np
import pytest

from module.dorm.portraits import match_floor, match_picker


@pytest.mark.parametrize('angle', [-6, 6])
def test_tilted_training_card(angle):
    rng = np.random.default_rng(42)
    portrait = rng.integers(0, 256, (80, 80, 3), dtype=np.uint8)
    card = np.zeros((257, 158, 3), dtype=np.uint8)
    card[50:138, 35:123] = cv2.resize(portrait, (88, 88))
    matrix = cv2.getRotationMatrix2D((79, 128.5), angle, 1)
    floor = np.zeros((720, 1280, 3), dtype=np.uint8)
    floor[218:475, 821:979] = cv2.warpAffine(card, matrix, (158, 257))
    hits = match_floor(floor, [portrait], strict=True)
    assert set(hits) == {4}


def test_large_picker_card():
    rng = np.random.default_rng(43)
    portrait = rng.integers(0, 256, (80, 80, 3), dtype=np.uint8)
    picker = np.zeros((720, 1280, 3), dtype=np.uint8)
    picker[323:427, 768:872] = cv2.resize(portrait, (104, 104))
    hit = match_picker(picker, portrait, strict=True)
    assert hit and abs(hit.x - 820) < 5 and abs(hit.y - 378) < 5
