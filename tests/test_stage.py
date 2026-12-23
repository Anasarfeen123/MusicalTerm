import math

import pytest

from musicalterm import stage


@pytest.mark.parametrize("k", range(3))
def test_dancers_keep_a_foot_on_the_floor_and_their_limbs_whole(k):
    for step in range(130):
        for since in range(7):
            pose = stage.pose(step, since, k)
            j = stage.joints(pose, 10)
            assert abs(max(j["lfoot"][1], j["rfoot"][1]) + pose[-1] * 10) < 1e-6
            assert math.dist(j["hip"], j["lknee"]) == pytest.approx(2) and math.dist(j["neck"], j["relbow"]) == pytest.approx(1.65)


@pytest.mark.parametrize("w,h", [(22, 10), (34, 18), (66, 64)])
def test_stages_fill_their_space(w, h):
    levels = [0, 1, 0.5, 0.2, 0.9, 0.3]
    for px in (stage.solo(w, h, 3, 2, 1, False, (255, 0, 0), (255, 255, 255)), stage.party(w, h, 9, 3, 2, 1, False, levels), stage.alone(w, h, 3, 2, (255, 0, 0), (255, 255, 255))):
        assert len(px) == w * h and any(px)


def test_confetti_never_leaves_the_stage():
    for ticks in range(0, 400, 3):
        stage.party(40, 30, ticks, ticks // 8, 3, 0.4, False, [0.5] * 6)
