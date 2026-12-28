"""
Replay saved darts against their corrected values: python3 evaluate_captures.py [--all].

Every dart corrected on the scoreboard, and every unclear dart whose value the
player picked there, has a truth.json in its folder under captures/. This runs
the current detection code on the saved before/after images of those darts and
reports how many it now gets right, next to what the detector said live. With
--all, darts without a correction are listed as well (they were never
corrected, which usually means they were right).

Each replay uses the calibration the dart was detected with: models.json in
its folder (saved since 2026-12-28). Older captures don't have one, so the
calibration is followed onto the capture's "before" image the way detect.py
does it (tracking.follow, against the reference images of the current
calibration). When that fails for a camera (it pointed elsewhere then, or was
recalibrated since), the dart is skipped instead of being scored with a
calibration that doesn't fit: that made every old dart look wrong.

The saved images are JPEGs, so a replay can differ slightly from the live
result on the raw frames.
"""

import argparse
import json
from pathlib import Path

import cv2

from dart_scoring import calibration, tracking
from dart_scoring.detection import Detector, Event, label as dart_label

CAPTURE_DIR = Path(__file__).resolve().parent / "captures"


def label(segment: int | None, multiplier: int | None) -> str:
    """Short label like the scoreboard's: T20, D16, 25, Bull, Miss."""
    if segment is None:
        return "-"
    return dart_label(segment, multiplier)


def load_images(folder: Path, cameras) -> tuple[dict, dict] | None:
    """The before/after images of a capture; None when one is missing."""
    before, after = {}, {}
    for camera in cameras:
        before[camera] = cv2.imread(str(folder / f"cam{camera}_before.jpg"))
        after[camera] = cv2.imread(str(folder / f"cam{camera}_after.jpg"))
        if before[camera] is None or after[camera] is None:
            return None
    return before, after


def capture_models(folder: Path, current: dict, before: dict, references: Path) -> dict | None:
    """
    The calibration a capture was detected with: its models.json, else the
    current calibration followed onto its before images; None when a camera
    can't be followed.
    """
    saved = folder / "models.json"
    if saved.exists():
        data = json.loads(saved.read_text(encoding="utf-8"))
        return {int(k): v for k, v in data.items()}
    models = {}
    for camera, entry in current.items():
        if "reference" not in entry:
            return None
        start = {**entry, "homography": entry["reference"]["homography"]}
        result = tracking.follow(start, camera, before[camera], references)
        if not result.matched:
            return None
        models[camera] = result.entry or start
    return models


def replay(before: dict, after: dict, models: dict) -> Event:
    """Run detection on a saved dart."""
    detector = Detector(models)
    detector.reset(before)
    return detector.evaluate(after)


def main():
    """Replay every corrected dart and print the result."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("--all", action="store_true", help="also list darts without a correction")
    parser.add_argument("--captures", type=Path, default=CAPTURE_DIR)
    parser.add_argument("--calibration", type=Path, default=calibration.CALIBRATION_FILE)
    args = parser.parse_args()

    current = {int(k): v for k, v in calibration.load(args.calibration)["cameras"].items()}
    references = tracking.reference_dir(args.calibration)
    right = total = skipped = 0
    folders = sorted(list(args.captures.glob("*-dart")) + list(args.captures.glob("*-unclear")))
    for folder in folders:
        truth_file = folder / "truth.json"
        if not truth_file.exists() and (not args.all or folder.name.endswith("-unclear")):
            continue
        images = load_images(folder, current)
        if images is None:
            continue
        models = capture_models(folder, current, images[0], references)
        if models is None:
            skipped += truth_file.exists()
            print(f"{folder.name}  hoppas över: kalibreringen då går inte att återskapa")
            continue
        event = replay(*images, models)
        live = json.loads((folder / "event.json").read_text(encoding="utf-8"))
        was = label(live.get("segment"), live.get("multiplier")) if live["kind"] == "dart" else live["kind"]
        now = label(event.segment, event.multiplier) if event.kind == "dart" else event.kind
        line = f"{folder.name}  live {was:>7}  nu {now:>7}"
        if truth_file.exists():
            truth = json.loads(truth_file.read_text(encoding="utf-8"))
            ok = now == truth["label"]
            right += ok
            total += 1
            line += f"  facit {truth['label']:>5}  {'rätt' if ok else 'FEL'}"
        print(f"{line}  ({event.method})")
    if total:
        print(f"\n{right} av {total} rättade pilar blir rätt med nuvarande kod")
    else:
        print("Inga rättade pilar med känd kalibrering ännu")
    if skipped:
        print(f"{skipped} rättade pilar hoppades över (okänd kalibrering)")


if __name__ == "__main__":
    main()
