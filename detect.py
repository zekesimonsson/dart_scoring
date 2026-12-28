"""
Run dart detection: python3 detect.py [--dry-run] [--save] [--server URL].

The board must be empty when it starts. At start and after every event
that isn't a dart (takeout, dart pulled, someone at the board) the
calibration follows the board if it has turned or shifted a little (see
dart_scoring/tracking.py). Detected darts are sent to the web
scoreboard as {"x", "y"} on /api/throw, and a takeout to /api/takeout so
that darts which missed the board count as misses. An unclear dart that was
still located goes to /api/unclear with the beds it may be in, for the player
to pick; a pulled dart (/api/unclear/dismiss) clears that question again.
A camera that no longer recognizes the board, or points too far from its
calibration (knocked), is reported on /api/detector/cameras for the
scoreboard to show. --save writes before/after/debug images, a JSON summary
and the calibration models of every event to captures/ for tuning and for
evaluate_captures.py.
"""

import argparse
import json
import logging
import logging.handlers
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

import cv2

from dart_scoring import calibration, tracking
from dart_scoring.camera import CAMERA_PATHS, CameraManager
from dart_scoring.detection import Detector, Event, draw_event

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
CAPTURE_DIR = Path(__file__).resolve().parent / "captures"

log = logging.getLogger("detect")


def setup_logging(log_file: str | None) -> None:
    """Log to stderr, and also to a size-rotated file if log_file is given."""
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if log_file:
        path = Path(log_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.handlers.RotatingFileHandler(
            path, maxBytes=1_000_000, backupCount=3, encoding="utf-8"))
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT, handlers=handlers)


def load_models(path: Path) -> dict[int, dict]:
    """Calibration entry per camera; every camera must be calibrated."""
    cameras = calibration.load(path)["cameras"]
    models = {}
    for camera_id in CAMERA_PATHS:
        entry = cameras.get(str(camera_id), {})
        if "homography" not in entry:
            raise SystemExit(f"Kamera {camera_id} är inte kalibrerad, kör calibrate.py först")
        if "camera_matrix" not in entry:
            log.warning("Kamera %d är kalibrerad utan linsdistorsion (för få punkter)", camera_id)
        models[camera_id] = entry
    return models


def follow_board(models: dict[int, dict], frames: dict, calibration_file: Path,
                 watch: "CameraWatch | None" = None) -> bool:
    """
    With the board empty: update the calibration of every camera that sees the
    board moved since calibration (it turns when darts are pulled). Saves the
    calibration file and returns True when something changed. With `watch`,
    each camera's result is also checked for a camera that was knocked.
    """
    data = calibration.load(calibration_file)
    directory = tracking.reference_dir(calibration_file)
    changed = False
    results = {}
    for camera_id, frame in frames.items():
        entry = data["cameras"].get(str(camera_id))
        if not entry or "homography" not in entry:
            continue
        result = results[camera_id] = tracking.follow(entry, camera_id, frame, directory)
        if result.entry is None:
            log.info("Kamera %d: tavlan %s", camera_id, result.describe())
            continue
        log.info("Kamera %d: tavlan %s, kalibreringen uppdaterad", camera_id, result.describe())
        data["cameras"][str(camera_id)] = result.entry
        models[camera_id] = result.entry
        changed = True
    if changed:
        calibration.save(data, calibration_file)
    if watch is not None:
        watch.update(results)
    return changed


class CameraWatch:
    """
    Notices a camera that was knocked out of place, from the board checks
    (`follow_board`): it points too far from its calibration, or it fails to
    recognize the board FAILS_BEFORE_ALARM checks in a row while another
    camera does (when no camera does, the light is off or someone is in the
    way). Darts are then located wrongly or not at all, so the scoreboard
    shows a warning until the camera is aimed back or recalibrated.
    """

    FAILS_BEFORE_ALARM = 3

    def __init__(self, server: str | None):
        self.server = server
        self.fails: dict[int, int] = {}
        self.problems: dict[int, str] = {}
        self._send()  # clear what an earlier run reported

    def update(self, results: dict) -> None:
        """Take one round of `tracking.follow` results (camera id -> Result)."""
        anyone = any(r.matched for r in results.values())
        problems = dict(self.problems)
        for camera_id, result in results.items():
            if result.matched:
                self.fails[camera_id] = 0
                problems.pop(camera_id, None)
            elif result.misplaced:
                problems[camera_id] = (f"Kamera {camera_id} pekar inte som vid kalibreringen "
                                       f"({result.reason}). Rikta tillbaka den eller kalibrera om.")
            elif anyone:
                self.fails[camera_id] = self.fails.get(camera_id, 0) + 1
                if self.fails[camera_id] >= self.FAILS_BEFORE_ALARM:
                    problems[camera_id] = (f"Kamera {camera_id} känner inte igen tavlan "
                                           f"({result.reason}). Har den flyttats?")
        if problems != self.problems:
            for camera_id, text in problems.items():
                if self.problems.get(camera_id) != text:
                    log.warning("%s", text)
            for camera_id in self.problems.keys() - problems.keys():
                log.info("Kamera %d känner igen tavlan igen", camera_id)
            self.problems = problems
            self._send()

    def _send(self) -> None:
        if self.server:
            post(self.server, "/api/detector/cameras",
                 {"problems": {str(c): t for c, t in sorted(self.problems.items())}})


def post(server: str, path: str, body: dict) -> None:
    """POST JSON to the scoreboard; a failure is only logged."""
    request = urllib.request.Request(f"{server}{path}", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            response.read()
    except (urllib.error.URLError, OSError) as error:
        log.warning("Kunde inte skicka %s till resultattavlan: %s", path, error)


def post_event(server: str, event: Event, capture: Path | None = None) -> None:
    """
    Send a dart (with the name of its saved images, if any), a takeout, an
    unclear dart with guesses, or a pulled dart to the scoreboard.
    """
    body = {}
    if event.kind == "dart":
        path, body = "/api/throw", {"x": event.x, "y": event.y}
    elif event.kind == "takeout":
        path = "/api/takeout"
    elif event.kind == "unclear" and event.guesses:
        path = "/api/unclear"
        body = {"guesses": [{"segment": s, "multiplier": m} for s, m in event.guesses],
                "x": event.guess_point[0], "y": event.guess_point[1]}
        if event.detected is not None:
            body["detected"] = {"segment": event.detected[0], "multiplier": event.detected[1]}
    elif event.kind == "removed":
        path = "/api/unclear/dismiss"
    else:
        return
    if capture is not None and event.kind in ("dart", "unclear"):
        body["capture"] = capture.name
    post(server, path, body)


def save_event(event: Event, models: dict, number: int) -> Path:
    """Write images and a summary of an event for later inspection."""
    folder = CAPTURE_DIR / f"{datetime.now():%Y%m%d-%H%M%S}-{number:03d}-{event.kind}"
    folder.mkdir(parents=True, exist_ok=True)
    for camera_id in event.after:
        cv2.imwrite(str(folder / f"cam{camera_id}_before.jpg"), event.before[camera_id])
        cv2.imwrite(str(folder / f"cam{camera_id}_after.jpg"), event.after[camera_id])
        cv2.imwrite(str(folder / f"cam{camera_id}_debug.jpg"), draw_event(event, camera_id, models))
    summary = {
        "kind": event.kind, "x": event.x, "y": event.y, "segment": event.segment,
        "multiplier": event.multiplier, "method": event.method, "changed": event.changed,
        "views": {c: vars(v) for c, v in event.views.items()},
        "lines": [{"camera": line.camera, "point": line.point.tolist(),
                   "direction": line.direction.tolist()} for line in event.lines],
        "guesses": [list(g) for g in event.guesses],
        "detected": list(event.detected) if event.detected else None,
    }
    (folder / "event.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    # The calibration as it was, so evaluate_captures.py can replay the event
    # even after the board turned or a camera was recalibrated
    keep = ("camera_matrix", "dist_coeffs", "homography", "image_size")
    (folder / "models.json").write_text(json.dumps(
        {str(c): {k: m[k] for k in keep if k in m} for c, m in models.items()}), encoding="utf-8")
    return folder


def main():
    """Parse arguments and run detection until interrupted."""
    parser = argparse.ArgumentParser(description="Dart detection")
    parser.add_argument("--server", default="http://localhost:8000",
                        help="scoreboard to send darts to (default: %(default)s)")
    parser.add_argument("--dry-run", action="store_true",
                        help="only log darts, don't send them to the scoreboard")
    parser.add_argument("--save", action="store_true",
                        help=f"save images of every event to {CAPTURE_DIR}")
    parser.add_argument("--calibration", type=Path, default=calibration.CALIBRATION_FILE)
    parser.add_argument("--log-file", default="logs/detect.log")
    args = parser.parse_args()
    setup_logging(args.log_file)

    models = load_models(args.calibration)
    cameras = CameraManager()
    cameras.open()
    try:
        for _ in range(15):  # let the cameras settle
            cameras.capture()
        first = cameras.capture()
        watch = CameraWatch(None if args.dry_run else args.server)
        follow_board(models, first, args.calibration, watch)
        detector = Detector(models)
        detector.reset(first, time.monotonic())
        log.info("Pilavkänning igång%s. Tavlan ska vara tom nu.",
                 " (torrkörning, skickar inget)" if args.dry_run else f", skickar till {args.server}")
        frames_seen, started, number = 0, time.monotonic(), 0
        while True:
            frames = cameras.capture()
            now = time.monotonic()
            event = detector.feed(frames, now)
            frames_seen += 1
            if now - started >= 60:
                log.info("%.1f bilder/s", frames_seen / (now - started))
                frames_seen, started = 0, now
            if event is None or event.kind == "none":
                continue
            number += 1
            log.info("%s", event.describe())
            folder = None
            if args.save:
                folder = save_event(event, models, number)
                log.info("Sparat i %s", folder)
            if not args.dry_run:
                post_event(args.server, event, folder)
            if event.kind != "dart" and follow_board(models, event.after, args.calibration, watch):
                # The board turned: move the stored empty board along (unless it was just
                # taken), and the pulled darts may now turn out to be a takeout
                detector.set_models(models, move_empty=event.kind != "takeout")
                takeout = detector.check_takeout(event.after)
                if takeout is not None:
                    number += 1
                    log.info("%s (efter att tavlan vridits)", takeout.describe())
                    if not args.dry_run:
                        post_event(args.server, takeout)
    except KeyboardInterrupt:
        pass
    finally:
        cameras.close()


if __name__ == "__main__":
    main()
