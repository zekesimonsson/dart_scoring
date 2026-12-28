"""Tests for the scoreboard server's JSON API (dart_scoring.web)."""
# Test names describe the behaviour under test.
# pylint: disable=missing-function-docstring

import json
import threading
import urllib.error
import urllib.request

import pytest

from dart_scoring.game import Game
from dart_scoring.web import DartServer

CAPTURE = "20261113-213827-026-dart"


@pytest.fixture(name="server")
def fixture_server(tmp_path):
    (tmp_path / CAPTURE).mkdir()
    server = DartServer(("127.0.0.1", 0), Game(["A", "B"]), capture_dir=tmp_path, detector=FakeDetector())
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


def post(server, path, body):
    request = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}{path}",
                                     json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=3) as response:
        return json.loads(response.read())


def test_correcting_a_detected_dart_saves_the_truth(server):
    post(server, "/api/throw", {"x": 0.1, "y": -0.62, "capture": CAPTURE})  # T1
    state = post(server, "/api/correct", {"index": 0, "segment": 20, "multiplier": 1})
    assert state["turn"][0]["label"] == "20"
    assert state["turn"][0]["corrected"]
    assert state["players"][0]["remaining"] == 481
    truth = json.loads((server.capture_dir / CAPTURE / "truth.json").read_text())
    assert (truth["segment"], truth["multiplier"], truth["detected"]) == (20, 1, "T1")


def test_correcting_twice_keeps_what_the_detector_said(server):
    post(server, "/api/throw", {"x": 0.1, "y": -0.62, "capture": CAPTURE})
    post(server, "/api/correct", {"index": 0, "segment": 20, "multiplier": 3})
    post(server, "/api/correct", {"index": 0, "segment": 20, "multiplier": 1})
    truth = json.loads((server.capture_dir / CAPTURE / "truth.json").read_text())
    assert (truth["label"], truth["detected"]) == ("20", "T1")


def test_correcting_a_manual_dart_saves_nothing(server):
    post(server, "/api/throw", {"segment": 1, "multiplier": 3})
    state = post(server, "/api/correct", {"index": 0, "segment": 1, "multiplier": 1})
    assert state["turn"][0]["label"] == "1"
    assert not (server.capture_dir / CAPTURE / "truth.json").exists()


def test_a_capture_name_cannot_point_outside_the_capture_folder(server):
    with pytest.raises(urllib.error.HTTPError) as error:
        post(server, "/api/throw", {"segment": 20, "multiplier": 1, "capture": "../../etc"})
    assert error.value.code == 400


def get(server, path):
    with urllib.request.urlopen(f"http://127.0.0.1:{server.server_address[1]}{path}", timeout=3) as response:
        return json.loads(response.read())


def test_a_detected_dart_keeps_its_position_for_the_board_drawing(server):
    state = post(server, "/api/throw", {"x": 0.1, "y": -0.62, "capture": CAPTURE})
    assert state["turn"][0]["position"] == [0.1, -0.62]
    state = post(server, "/api/throw", {"segment": 20, "multiplier": 1})
    assert state["turn"][1]["position"] is None


def test_a_corrected_dart_loses_the_position_the_detector_got_wrong(server):
    post(server, "/api/throw", {"x": 0.1, "y": -0.62, "capture": CAPTURE})
    state = post(server, "/api/correct", {"index": 0, "segment": 20, "multiplier": 3})
    assert state["turn"][0]["position"] is None


def test_board_geometry_is_served_for_the_page(server):
    board = get(server, "/api/board")
    assert board["segments"][0] == 20
    assert board["rings"]["triple_inner"] < board["rings"]["triple_outer"] < board["rings"]["double_inner"]


class FakeDetector:
    """Stands in for the systemd detection service."""

    def __init__(self):
        self.running = False

    def status(self):
        return "active" if self.running else "inactive"

    def restart(self):
        self.running = True


def test_the_page_can_see_and_restart_the_detection(tmp_path):
    detector = FakeDetector()
    server = DartServer(("127.0.0.1", 0), Game(["A"]), capture_dir=tmp_path, detector=detector)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        assert get(server, "/api/detector") == {"status": "inactive", "problems": {}}
        assert post(server, "/api/detector/restart", {}) == {"status": "active", "problems": {}}
    finally:
        server.shutdown()
        server.server_close()


def test_caller_clips_are_served_and_names_cannot_leave_the_folder(server):
    port = server.server_address[1]
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/sounds/bullseye.mp3", timeout=3) as response:
        assert response.headers["Content-Type"] == "audio/mpeg"
    for path in ("/sounds/nothing_here.mp3", "/sounds/..%2Fweb.mp3"):
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=3)


UNCLEAR = "20261228-194529-029-unclear"
D4_OR_MISS = {"guesses": [{"segment": 4, "multiplier": 2}, {"segment": 0, "multiplier": 0}],
              "x": 0.8827, "y": -0.4798, "capture": UNCLEAR}


def test_an_unclear_dart_waits_for_the_player_and_saves_the_pick(server):
    (server.capture_dir / UNCLEAR).mkdir()
    state = post(server, "/api/unclear", D4_OR_MISS)
    assert [g["label"] for g in state["pending"]["guesses"]] == ["D4", "Miss"]
    assert state["turn"] == []
    state = post(server, "/api/unclear/accept", {"index": 0})
    assert state["pending"] is None
    assert state["turn"][0]["label"] == "D4"
    assert state["players"][0]["remaining"] == 493
    truth = json.loads((server.capture_dir / UNCLEAR / "truth.json").read_text())
    assert (truth["label"], truth["detected"]) == ("D4", "unclear")


def test_an_unclear_dart_can_get_another_value_or_be_dropped(server):
    post(server, "/api/unclear", D4_OR_MISS)
    state = post(server, "/api/unclear/accept", {"segment": 13, "multiplier": 2})
    assert state["turn"][0]["label"] == "D13"
    assert state["turn"][0]["position"] is None  # not where the detector saw it
    post(server, "/api/unclear", D4_OR_MISS)
    state = post(server, "/api/unclear/dismiss", {})
    assert state["pending"] is None
    assert len(state["turn"]) == 1


def test_the_unclear_question_stays_through_the_turn_but_not_after_it(server):
    post(server, "/api/unclear", D4_OR_MISS)
    state = post(server, "/api/throw", {"x": 0.0, "y": -0.6})  # T20, detected
    assert state["pending"] is not None
    state = post(server, "/api/takeout", {})
    assert state["pending"] is None  # the turn is over: the dart counted as a miss
    with pytest.raises(urllib.error.HTTPError):
        post(server, "/api/unclear/accept", {"index": 0})


def test_a_dart_entered_by_hand_answers_the_unclear_question(server):
    post(server, "/api/unclear", D4_OR_MISS)
    state = post(server, "/api/throw", {"segment": 4, "multiplier": 2})
    assert state["pending"] is None
    assert [d["label"] for d in state["turn"]] == ["D4"]


def test_an_unclear_dart_after_a_full_turn_belongs_to_the_next_player(server):
    for _ in range(3):
        post(server, "/api/throw", {"segment": 20, "multiplier": 1})
    post(server, "/api/unclear", D4_OR_MISS)
    state = post(server, "/api/unclear/accept", {"index": 0})
    assert state["current"] == 1
    assert state["turn"][0]["label"] == "D4"


def test_camera_problems_from_the_detector_are_shown_until_it_restarts(server):
    text = "Kamera 3 pekar inte som vid kalibreringen"
    post(server, "/api/detector/cameras", {"problems": {"3": text}})
    assert get(server, "/api/detector")["problems"] == {"3": text}
    post(server, "/api/detector/cameras", {"problems": {}})
    assert get(server, "/api/detector")["problems"] == {}
    post(server, "/api/detector/cameras", {"problems": {"3": text}})
    post(server, "/api/detector/restart", {})
    assert get(server, "/api/detector")["problems"] == {}


def test_the_question_shows_what_the_detector_would_have_scored(server):
    (server.capture_dir / UNCLEAR).mkdir()
    state = post(server, "/api/unclear", {**D4_OR_MISS, "detected": {"segment": 0, "multiplier": 0}})
    assert state["pending"]["detected"] == "Miss"
    post(server, "/api/unclear/accept", {"index": 0})
    truth = json.loads((server.capture_dir / UNCLEAR / "truth.json").read_text())
    assert (truth["label"], truth["detected"]) == ("D4", "Miss")
    state = post(server, "/api/unclear", {k: v for k, v in D4_OR_MISS.items() if k != "capture"})
    assert state["pending"]["detected"] is None  # would not have counted it
