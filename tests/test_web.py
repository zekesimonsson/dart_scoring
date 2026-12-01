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
        assert get(server, "/api/detector") == {"status": "inactive"}
        assert post(server, "/api/detector/restart", {}) == {"status": "active"}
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
