"""
Web scoreboard: a small HTTP server (standard library only) with a JSON API.

GET  /                 scoreboard page
GET  /api/state        current game as JSON (each dart of the turn with its detected position)
GET  /sounds/NAME.mp3   the caller's clips (make_sounds.py)
GET  /api/board        ring boundaries and segment order, for drawing the board
GET  /api/detector     {"status": "active" | "inactive" | "failed" | ..., "problems": {"3": "..."}}:
                       the detection service, and cameras it reports as knocked out of place
POST /api/detector/restart   (re)start the detection; the board must be empty
POST /api/detector/cameras   {"problems": {"3": "text"}}: from detect.py, replaces the list
POST /api/new-game     {"game": "x01", "players": [...], "start_score": 501, "double_out": true};
                       game is x01, cricket, around_the_clock, shanghai or killer ("lives": 3)
POST /api/throw        {"segment": 20, "multiplier": 3}  or  {"x": 0.0, "y": -0.6},
                       optionally with "capture": the detector's saved images of the dart
POST /api/correct      {"index": 1, "segment": 20, "multiplier": 1}: fix a dart of the
                       turn on display; for a detected dart the right value is saved as
                       truth.json in its capture folder
POST /api/unclear      {"guesses": [{"segment": 4, "multiplier": 2}, ...], "x", "y", "capture",
                       "detected": {"segment", "multiplier"}}: a dart the detector couldn't
                       place for sure, and what it would have scored without asking (absent:
                       it would not have counted it); shown in the state as "pending" until
                       the player picks a value or something else happens
POST /api/unclear/accept   {"index": 0} (one of the guesses) or {"segment", "multiplier"}:
                       register the pending dart; with a capture, saved as its truth.json
POST /api/unclear/dismiss  drop the pending dart (also sent by the detector for a pulled dart)
POST /api/takeout      darts pulled: fill the turn up with misses
POST /api/next         end the current turn
POST /api/undo         undo the last action
"""

import json
import logging
import re
import threading
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from dart_scoring.game import Game, TurnGame, make_dart
from dart_scoring.games import new_game
from dart_scoring import scoring
from dart_scoring.detector_service import DetectorService
from dart_scoring.display import Display
from dart_scoring.scoring import classify

# The board as the page draws it: this board's ring boundaries (normalized,
# as scored) and the segment order clockwise from the top.
BOARD = {"segments": list(scoring.SEGMENTS),
         "rings": {"bull": scoring.BULL_RADIUS, "outer_bull": scoring.OUTER_BULL_RADIUS,
                   "triple_inner": scoring.TRIPLE_INNER, "triple_outer": scoring.TRIPLE_OUTER,
                   "double_inner": scoring.DOUBLE_INNER, "double_outer": scoring.DOUBLE_OUTER}}

STATIC_DIR = Path(__file__).parent / "static"
CAPTURE_DIR = Path(__file__).resolve().parent.parent / "captures"
CAPTURE_NAME = re.compile(r"[0-9]{8}-[0-9]{6}-[0-9]{3,}-(dart|unclear)")
MAX_BODY = 64 * 1024
SOUND_NAME = re.compile(r"/sounds/([a-z0-9_]+)\.mp3")

log = logging.getLogger(__name__)


class DartServer(ThreadingHTTPServer):
    """HTTP server holding the shared game; all access goes through `lock`."""

    daemon_threads = True

    def __init__(self, address, game: TurnGame | None = None, capture_dir: Path = CAPTURE_DIR,
                 detector: DetectorService | None = None, display: Display | None = None):
        super().__init__(address, DartRequestHandler)
        self.lock = threading.Lock()
        self.game = game or Game(["Spelare 1", "Spelare 2"])
        self.capture_dir = capture_dir
        self.detector = detector or DetectorService()
        self.display = display   # the ESP32 display over MQTT, if any
        self.pending: dict | None = None    # an unclear dart waiting for the player
        self.camera_problems: dict[str, str] = {}
        self.show()

    def state(self) -> dict:
        """The game for the page, with the unclear dart waiting for a decision (if any)."""
        state = self.game.to_dict()
        if self.pending is not None and self.pending["slot"] != self.game.slot():
            self.pending = None  # its turn is over
        state["pending"] = None if self.pending is None else {
            "guesses": [{"segment": d.segment, "multiplier": d.multiplier, "label": d.label}
                        for d in self.pending["guesses"]],
            "position": self.pending["position"],
            "detected": None if self.pending["detected"] is None else self.pending["detected"].label}
        return state

    def show(self) -> None:
        """Send the game to the display (call with the game as it is now)."""
        if self.display is not None:
            try:
                self.display.update(self.game.to_dict())
            except Exception:  # pylint: disable=broad-except
                log.exception("Kunde inte skicka spelet till displayen")

    def handle_error(self, request, client_address):
        """Log unexpected exceptions from request handlers."""
        log.exception("Unhandled error while serving %s", client_address[0])


class DartRequestHandler(BaseHTTPRequestHandler):
    """Routes scoreboard and API requests."""

    server: DartServer

    def do_GET(self):  # pylint: disable=invalid-name
        """Serve the page or the game state."""
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            self._send_file(STATIC_DIR / "index.html", "text/html; charset=utf-8")
        elif path == "/api/state":
            with self.server.lock:
                state = self.server.state()
            self._send_json(state)
        elif SOUND_NAME.fullmatch(path):
            clip = STATIC_DIR / "sounds" / f"{SOUND_NAME.fullmatch(path).group(1)}.mp3"
            if clip.is_file():
                self._send_file(clip, "audio/mpeg", cache=True)
            else:
                self._send_json({"error": "Hittades inte"}, HTTPStatus.NOT_FOUND)
        elif path == "/api/board":
            self._send_json(BOARD)
        elif path == "/api/detector":
            with self.server.lock:
                problems = dict(self.server.camera_problems)
            self._send_json({"status": self.server.detector.status(), "problems": problems})
        else:
            self._send_json({"error": "Hittades inte"}, HTTPStatus.NOT_FOUND)

    def do_POST(self):  # pylint: disable=invalid-name
        """Handle game actions."""
        actions = {
            "/api/new-game": self._new_game,
            "/api/throw": self._throw,
            "/api/correct": self._correct,
            "/api/takeout": lambda _body: self.server.game.takeout(),
            "/api/next": lambda _body: self.server.game.next_player(),
            "/api/undo": lambda _body: self.server.game.undo(),
            "/api/unclear": self._unclear,
            "/api/unclear/accept": self._accept_unclear,
            "/api/unclear/dismiss": self._dismiss_unclear,
        }
        path = self.path.split("?", 1)[0]
        if path == "/api/detector/restart":
            try:
                self.server.detector.restart()
            except ValueError as error:
                self._send_json({"error": str(error)}, HTTPStatus.INTERNAL_SERVER_ERROR)
                return
            with self.server.lock:
                self.server.camera_problems = {}  # the new run reports again
            self._send_json({"status": self.server.detector.status(), "problems": {}})
            return
        if path == "/api/detector/cameras":
            try:
                problems = self._read_json().get("problems", {})
                if not isinstance(problems, dict):
                    raise ValueError("problems måste vara ett objekt")
            except ValueError as error:
                self._send_json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
                return
            with self.server.lock:
                self.server.camera_problems = {str(k): str(v) for k, v in problems.items()}
            self._send_json({"problems": problems})
            return
        action = actions.get(path)
        if action is None:
            self._send_json({"error": "Hittades inte"}, HTTPStatus.NOT_FOUND)
            return

        try:
            body = self._read_json()
            with self.server.lock:
                action(body)
                state = self.server.state()
                self.server.show()
        except (ValueError, TypeError, KeyError) as error:
            self._send_json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
            return
        self._send_json(state)

    def _new_game(self, body: dict) -> None:
        players = body.get("players", [])
        if not isinstance(players, list):
            raise ValueError("players måste vara en lista")
        self.server.game = new_game(str(body.get("game", "x01")),
                                    [str(name) for name in players], body)
        self.server.pending = None

    def _throw(self, body: dict) -> None:
        position = None
        if "x" in body and "y" in body:
            position = (float(body["x"]), float(body["y"]))
            segment, multiplier = classify(*position)
        else:
            segment = int(body["segment"])
            multiplier = int(body.get("multiplier", 1))
            # Entered by hand: that is the unclear dart, if one was waiting
            self.server.pending = None
        capture = body.get("capture")
        if capture is not None and not CAPTURE_NAME.fullmatch(str(capture)):
            raise ValueError("Ogiltigt namn på bildmapp")
        self.server.game.throw(segment, multiplier, capture, position)

    def _unclear(self, body: dict) -> None:
        guesses = [make_dart(int(g["segment"]), int(g.get("multiplier", 1)))
                   for g in body.get("guesses", [])]
        if not guesses:
            raise ValueError("Inga gissningar")
        capture = body.get("capture")
        if capture is not None and not CAPTURE_NAME.fullmatch(str(capture)):
            raise ValueError("Ogiltigt namn på bildmapp")
        slot = self.server.game.slot()
        if slot is None:
            return  # game over: nothing to add the dart to
        position = (float(body["x"]), float(body["y"])) if "x" in body and "y" in body else None
        detected = body.get("detected")
        if detected is not None:
            detected = make_dart(int(detected["segment"]), int(detected.get("multiplier", 1)))
        self.server.pending = {"guesses": guesses, "position": position, "capture": capture,
                               "slot": slot, "detected": detected}
        log.info("Osäker pil, gissning %s (%s)", " / ".join(d.label for d in guesses),
                 capture or "utan bilder")

    def _accept_unclear(self, body: dict) -> None:
        pending = self.server.pending
        if pending is None or pending["slot"] != self.server.game.slot():
            self.server.pending = None
            raise ValueError("Ingen osäker pil att godkänna")
        if "index" in body:
            index = int(body["index"])
            if not 0 <= index < len(pending["guesses"]):
                raise ValueError("Ingen sådan gissning")
            chosen = pending["guesses"][index]
        else:
            chosen = make_dart(int(body["segment"]), int(body.get("multiplier", 1)))
        # Drawn where the detector saw it when that is where the chosen bed is
        position = pending["position"]
        if position is not None and classify(*position) != (chosen.segment, chosen.multiplier):
            position = None
        self.server.game.throw(chosen.segment, chosen.multiplier, pending["capture"], position)
        self.server.pending = None
        log.info("Osäker pil godkänd som %s (%s)", chosen.label, pending["capture"] or "utan bilder")
        if pending["capture"] is not None:
            detected = pending["detected"].label if pending["detected"] else "unclear"
            self._write_truth(pending["capture"], chosen, detected)

    def _dismiss_unclear(self, _body: dict) -> None:
        self.server.pending = None

    def _write_truth(self, capture: str, dart, detected: str | None) -> None:
        """Save the right value of a detected dart next to its images."""
        folder = self.server.capture_dir / capture
        if not folder.is_dir():
            log.warning("Hittar inte bildmappen %s, sparar inget facit", folder)
            return
        truth = {"segment": dart.segment, "multiplier": dart.multiplier, "label": dart.label,
                 "detected": detected, "time": datetime.now().isoformat(timespec="seconds")}
        (folder / "truth.json").write_text(json.dumps(truth, indent=2), encoding="utf-8")

    def _correct(self, body: dict) -> None:
        old, new = self.server.game.correct(int(body["index"]), int(body["segment"]),
                                            int(body.get("multiplier", 1)))
        log.info("Rättade pil %s -> %s (%s)", old.label, new.label, old.capture or "manuell")
        if old.capture is None:
            return
        detected = old.label
        if old.corrected:  # corrected twice: keep what the detector said the first time
            try:
                previous = json.loads((self.server.capture_dir / old.capture / "truth.json")
                                      .read_text(encoding="utf-8"))
                detected = previous.get("detected")
            except (OSError, ValueError):
                detected = None
        self._write_truth(old.capture, new, detected)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise ValueError("För stor förfrågan")
        if length == 0:
            return {}
        body = json.loads(self.rfile.read(length))
        if not isinstance(body, dict):
            raise ValueError("Förväntade ett JSON-objekt")
        return body

    def _send_json(self, data, status=HTTPStatus.OK):
        payload = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _send_file(self, path: Path, content_type: str, cache: bool = False):
        payload = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        if cache:
            self.send_header("Cache-Control", "max-age=86400")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format, *args):  # pylint: disable=redefined-builtin
        """Log everything except the once-a-second state polling."""
        if not self.path.startswith("/api/state"):
            log.info("%s %s", self.address_string(), format % args)


def serve(host: str = "0.0.0.0", port: int = 8000, mqtt_host: str | None = None) -> None:
    """Run the scoreboard server until interrupted; with mqtt_host, also feed the display."""
    display = Display(mqtt_host) if mqtt_host else None
    with DartServer((host, port), display=display) as server:
        log.info("Resultattavla på http://%s:%d/", host, port)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        log.info("Servern stoppad")
    if display is not None:
        display.close()
