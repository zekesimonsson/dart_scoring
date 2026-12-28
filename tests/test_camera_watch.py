"""Tests for noticing a knocked camera from the board checks (detect.CameraWatch)."""
# pylint: disable=missing-function-docstring

from detect import CameraWatch
from dart_scoring.tracking import Result

OK = Result(matched=True, reason="oförändrad (0.5 px)")
LOST = Result(reason="för få matchningar (40)")
FAR = Result(misplaced=True, reason="för långt från kalibreringen (355 px)")


def test_a_camera_far_from_its_calibration_is_reported_at_once():
    watch = CameraWatch(None)
    watch.update({1: OK, 2: OK, 3: FAR})
    assert list(watch.problems) == [3]
    watch.update({1: OK, 2: OK, 3: OK})
    assert watch.problems == {}


def test_a_camera_losing_the_board_is_reported_after_a_few_checks():
    watch = CameraWatch(None)
    for _ in range(CameraWatch.FAILS_BEFORE_ALARM - 1):
        watch.update({1: OK, 2: OK, 3: LOST})
    assert watch.problems == {}
    watch.update({1: OK, 2: OK, 3: LOST})
    assert list(watch.problems) == [3]


def test_no_camera_seeing_the_board_is_not_blamed_on_one():
    # Light off or someone in front of the board: every camera fails
    watch = CameraWatch(None)
    for _ in range(5):
        watch.update({1: LOST, 2: LOST, 3: LOST})
    assert watch.problems == {}
