"""
Dart detection from the three calibrated cameras.

The detector keeps a reference frame per camera of the board as it looked
after the last event. Each new set of frames is first checked for motion on
small, downscaled images. When something has moved and the view has been
still for a few frames again, the full-resolution frames are compared with the
reference:

* the difference in each camera should be a single elongated blob, the new
  dart. A line is fitted along it (in undistorted image coordinates);
* the image line of a dart, mapped onto the board plane with the calibration,
  is a line through the point where the dart enters the board (the tip lies
  on the board and on the dart). Intersecting these lines from two or three
  cameras gives the tip even when the thin steel point itself is hard to see
  or hidden. With a single camera, the lower end of the blob is used;
* when the frames look like the empty board again, the darts were taken out.

Coordinates on the board are the normalized ones used by `scoring`.
"""

import logging
import math
from dataclasses import dataclass, field

import cv2
import numpy as np

from dart_scoring import calibration, tracking
from dart_scoring.scoring import classify

log = logging.getLogger(__name__)

# Motion check on downscaled images
SMALL_SIZE = (320, 180)
MOTION_PIXEL = 15         # grey-level change counting as motion
MOTION_FRACTION = 0.002   # of the board area in a camera
STILL_FRAMES = 3          # still frames in a row before evaluating

# Change against the reference at full resolution
CHANGE_PIXEL = 25
SHIFT_PX = 2              # tolerated image shift (a camera shaking on impact)
# Against the empty board, which can be hours old: the board settles a few
# pixels under the first darts, and automatic white balance can shift colours,
# so that comparison tolerates more shift and evens out each colour channel.
EMPTY_SHIFT_PX = 6
# After the empty board was moved along with a turned board (tracking.remap),
# wires and edges never line up perfectly: a camera counts as seeing the empty
# board below this many changed pixels instead of MIN_DART_PIXELS
MOVED_EMPTY_PIXELS = 600
MIN_COMPONENT = 25        # ignore smaller specks
MIN_DART_PIXELS = 150     # less than this in every camera: nothing happened
MAX_DART_FRACTION = 0.10  # more than this of the frame: not a single dart (one right in
                          # front of a camera, e.g. in the 20 below camera 3, covers ~5-8 %)
MIN_ELONGATION = 2.5      # length / width of a dart blob
REFINE_PX = 30            # keep blob pixels this close to the first line fit
TIP_PERCENTILE = 99.5     # robust end of the blob along the line
TIP_TRIM_PIXELS = 15      # ...but never trim more pixels than this off an end
# The shake tolerance hides a thin steel point where it crosses a wire or a
# colour edge, so the blob can end short of the real tip. From the blob's tip,
# follow the line further while the plain colour difference (no tolerance)
# stays above CHANGE_PIXEL somewhere across the strip, allowing short gaps.
TIP_SEARCH_PX = 30
TIP_SEARCH_GAP = 3
TIP_SEARCH_HALF_WIDTH = 4

# Region where a dart can appear: the board out to this radius, plus the
# image area above it where the shaft and flight stick out
MASK_RADIUS = 1.2
MASK_UP_PX = 320

# Combining cameras
LINE_TOLERANCE_MM = 8     # a line further than this from the intersection is dropped
MIN_LINE_ANGLE = 12       # degrees; flatter pairs of lines give no reliable intersection
MAX_TIP_OFFSET_MM = 40    # an intersection this far from the visible dart ends is wrong
# Weight of the visible lower dart ends next to the lines. Small, so it only
# matters along nearly parallel lines, where the intersection is poorly defined.
TIP_WEIGHT = 0.02
# A camera's tip pulls harder the finer its view of the board is there: the
# weight is scaled by (TIP_REFERENCE_MM_PER_PX / its mm per pixel at the tip)^2,
# so a camera right next to the dart decides where along the lines it is.
TIP_REFERENCE_MM_PER_PX = 0.5
# Two lines meeting at a shallow angle place the point poorly along them: a
# small direction error in the coarse camera moves it several mm. If the other
# camera sees the board this many times sharper and the intersection lands
# behind its visible tip (on the shaft side, where the point can't be), that
# tip is used instead. Beyond the tip is fine: the thin steel point is often
# invisible against the board.
SHARP_TIP_ANGLE = 20      # degrees
SHARP_TIP_RATIO = 3
# When the lines don't all agree and pairs are tried, pairs of cameras that see
# the tip are preferred over pairs with a camera whose visible lower dart end
# is more than this far up the shaft from the pair's point (tip hidden behind
# another dart; its line was fitted to the upper part only). A 20 hidden that
# way from camera 3 behind a D20 became T20 with it (2026-12-29).
HIDDEN_TIP_MM = 15
MAX_RADIUS = 1.35         # the edge of the board (451 mm); a dart further out can't stick
# A position from visible tips alone (no line intersection) outside the double
# ring is not trusted: a hand or arm at the edge of a camera's view looks like
# that, and would cost the player a dart as a miss. A real dart there scores
# nothing anyway, and the takeout fills the turn up with misses. A hand is seen
# by one camera only, though: when at least two cameras put their visible tip
# within TIP_AGREE_MM of the position, it is a dart (e.g. just outside the
# double ring, where the lines from neighbouring cameras are nearly parallel).
MAX_TIP_ONLY_RADIUS = 1.0
TIP_AGREE_MM = 5
# An unclear dart that was still located (e.g. seen by one camera only, just
# outside the double ring) is offered to the player as a guess: the bed it
# landed in plus the beds within GUESS_MM of it, since a single camera can't
# tell how deep the hidden point is and puts the tip a few mm too far out.
# Only offered when one of them scores; a hand at the edge is all misses.
GUESS_MM = 3
MAX_GUESSES = 3
# A dart placed from visible tips alone (no line intersection: the cameras saw
# it from opposite sides, or one was blocked) is only as good as the
# calibration, ~0.7 mm. Within WIRE_GUESS_MM of a wire it is asked about too
# (T13 scored as 13, 0.7 mm outside the treble wire, 2026-12-28).
WIRE_GUESS_MM = 1.5
# An intersection within WIRE_GUESS_MM of a wire is asked about as well when
# the camera lines disagree: one passes further than LINE_DISAGREE_MM from the
# point (a 20 on the 20/5 wire, where camera 3 saw it in a cluster of darts,
# scored 5: cameras 1 and 2 met in the 20, 2026-12-30).
LINE_DISAGREE_MM = 2.5
# A dart found this soon after the previous one and this close to it is the
# same dart still settling (it wobbles after impact), not a new throw
DUPLICATE_SECONDS = 1.5
DUPLICATE_MM = 15

# A dart sticks out of the board, so in the image its line must be close to
# the direction the board's normal has there
MAX_AXIS_ANGLE = 35       # degrees
AXIS_HEIGHT = 0.2         # board radii, for computing that direction

# The board looks empty when at least this many cameras see less than
# MIN_DART_PIXELS of change against the empty board, so one camera whose
# colours drifted can't block a takeout on its own
EMPTY_VOTES = 2

# Refresh the reference when idle this long without any real change (slow light drift)
REFRESH_SECONDS = 10


def to_gray(frame: np.ndarray) -> np.ndarray:
    """Blurred greyscale image."""
    gray = frame if frame.ndim == 2 else cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return cv2.GaussianBlur(gray, (5, 5), 0)


def to_blurred(frame: np.ndarray) -> np.ndarray:
    """
    Blurred colour image used for all frame comparisons. Colour, not grey: the
    steel point over the green ring is about as bright as the green, so in grey
    the point vanishes and the visible tip ends up at the barrel.
    """
    return cv2.GaussianBlur(frame, (5, 5), 0)


def to_small(frame: np.ndarray) -> np.ndarray:
    """Small greyscale image for the motion check."""
    gray = frame if frame.ndim == 2 else cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return cv2.GaussianBlur(cv2.resize(gray, SMALL_SIZE, interpolation=cv2.INTER_AREA), (3, 3), 0)


def board_mask(model: dict, size: tuple[int, int]) -> np.ndarray:
    """Mask (255 inside) of where a dart can show up in a camera's image."""
    width, height = size
    angles = np.linspace(0, 2 * math.pi, 181)
    circle = np.column_stack([MASK_RADIUS * np.sin(angles), -MASK_RADIUS * np.cos(angles)])
    inverse = np.linalg.inv(np.asarray(model["homography"], dtype=np.float64))
    undistorted = cv2.perspectiveTransform(circle.reshape(-1, 1, 2), inverse).reshape(-1, 2)
    valid = np.linalg.norm(undistorted, axis=1) < calibration.max_valid_radius(model)
    pixels = calibration.distort(model, undistorted[valid])
    pixels = np.clip(pixels, -10 * width, 10 * width)
    mask = np.zeros((height, width), np.uint8)
    cv2.fillPoly(mask, [np.round(pixels).astype(np.int32).reshape(-1, 1, 2)], 255)
    # Extend upwards: with the anchor on its top row, a pixel is set when the
    # mask has a pixel up to MASK_UP_PX below it
    kernel = np.ones((MASK_UP_PX + 1, 1), np.uint8)
    return cv2.dilate(mask, kernel, anchor=(0, 0))


def change_mask(before: np.ndarray, after: np.ndarray, mask: np.ndarray,
                shift: int = SHIFT_PX) -> np.ndarray:
    """
    Binary image of pixels that changed between two blurred frames (grey or colour).

    A pixel only counts as changed when it is outside the range of `before`
    within `shift` pixels of it, so a camera that shakes by a pixel or two on impact
    doesn't light up every edge of the board. In colour, the largest change of
    any channel counts.
    """
    kernel = np.ones((2 * shift + 1, 2 * shift + 1), np.uint8)
    diff = cv2.max(cv2.subtract(after, cv2.dilate(before, kernel)),
                   cv2.subtract(cv2.erode(before, kernel), after))
    if diff.ndim == 3:
        blue, green, red = cv2.split(diff)
        diff = cv2.max(cv2.max(blue, green), red)
    _, changed = cv2.threshold(diff, CHANGE_PIXEL, 255, cv2.THRESH_BINARY)
    changed = cv2.bitwise_and(changed, mask)
    changed = cv2.morphologyEx(changed, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    return cv2.morphologyEx(changed, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))


def empty_change_mask(empty: np.ndarray, now: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """
    `change_mask` against the stored empty board: each colour channel of `empty`
    is scaled so its median over the board matches `now` (a white balance
    shift), and a shift of EMPTY_SHIFT_PX is tolerated (the board settles).
    """
    inside = mask > 0
    if empty.ndim == 3:
        gains = [np.median(now[..., k][inside]) / max(np.median(empty[..., k][inside]), 1.0)
                 for k in range(3)]
        empty = np.clip(empty.astype(np.float32) * np.float32(gains), 0, 255).astype(np.uint8)
    return change_mask(empty, now, mask, EMPTY_SHIFT_PX)


@dataclass
class DartView:
    """A dart seen by one camera, in image pixels."""

    tip: tuple[float, float]        # lower end of the blob along the line
    top: tuple[float, float]        # upper end
    pixels: int
    elongation: float


def find_dart(changed: np.ndarray) -> DartView | None:
    """Fit a line to the changed pixels; None when they don't look like one dart."""
    count, labels, stats, _ = cv2.connectedComponentsWithStats(changed, connectivity=8)
    keep = [i for i in range(1, count) if stats[i, cv2.CC_STAT_AREA] >= MIN_COMPONENT]
    if not keep:
        return None
    ys, xs = np.nonzero(np.isin(labels, keep))
    if len(xs) < MIN_DART_PIXELS:
        return None
    points = np.column_stack([xs, ys]).astype(np.float32)
    if len(points) > 20000:
        points = points[np.random.default_rng(0).choice(len(points), 20000, replace=False)]

    for _ in range(2):  # fit, drop pixels far from the line (other specks), refit
        vx, vy, x0, y0 = cv2.fitLine(points, cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
        normal = np.array([-vy, vx])
        distance = np.abs((points - [x0, y0]) @ normal)
        near = distance < REFINE_PX
        if near.sum() < MIN_DART_PIXELS:
            return None
        points = points[near]

    direction = np.array([vx, vy])
    if direction[1] < 0:  # point down the image, towards the board
        direction = -direction
    along = (points - [x0, y0]) @ direction
    # Trim a few stray pixels off each end, but no more than TIP_TRIM_PIXELS:
    # for a dart close to the camera a percentage would cut off the whole point
    ordered = np.sort(along)
    trim = min(int(len(ordered) * (100 - TIP_PERCENTILE) / 100), TIP_TRIM_PIXELS)
    low, high = ordered[trim], ordered[-1 - trim]
    width = 2 * np.percentile(np.abs((points - [x0, y0]) @ normal), 95)
    elongation = (high - low) / max(width, 1.0)
    if elongation < MIN_ELONGATION:
        return None
    origin = np.array([x0, y0])
    tip = origin + direction * high
    top = origin + direction * low
    return DartView(tip=(float(tip[0]), float(tip[1])), top=(float(top[0]), float(top[1])),
                    pixels=int(len(points)), elongation=float(elongation))


def extend_tip(before: np.ndarray, after: np.ndarray, view: DartView) -> DartView:
    """Follow the dart line past the blob's tip to where the point really ends."""
    tip = np.array(view.tip)
    direction = tip - np.array(view.top)
    direction /= max(np.linalg.norm(direction), 1e-9)
    normal = np.array([-direction[1], direction[0]])
    reach = TIP_SEARCH_PX + TIP_SEARCH_HALF_WIDTH + 1
    height, width = after.shape[:2]
    x0, y0 = max(int(tip[0]) - reach, 0), max(int(tip[1]) - reach, 0)
    x1, y1 = min(int(tip[0]) + reach + 1, width), min(int(tip[1]) + reach + 1, height)
    if x1 <= x0 or y1 <= y0:
        return view
    diff = cv2.absdiff(after[y0:y1, x0:x1], before[y0:y1, x0:x1])
    if diff.ndim == 3:
        blue, green, red = cv2.split(diff)
        diff = cv2.max(cv2.max(blue, green), red)
    across = np.arange(-TIP_SEARCH_HALF_WIDTH, TIP_SEARCH_HALF_WIDTH + 1)
    reached, gap = 0, 0
    for step in range(1, TIP_SEARCH_PX + 1):
        points = tip + direction * step + np.outer(across, normal)
        xs = np.round(points[:, 0]).astype(int) - x0
        ys = np.round(points[:, 1]).astype(int) - y0
        inside = (xs >= 0) & (xs < x1 - x0) & (ys >= 0) & (ys < y1 - y0)
        if inside.any() and diff[ys[inside], xs[inside]].max() > CHANGE_PIXEL:
            reached, gap = step, 0
        else:
            gap += 1
            if gap > TIP_SEARCH_GAP:
                break
    if reached == 0:
        return view
    new_tip = tip + direction * reached
    return DartView(tip=(float(new_tip[0]), float(new_tip[1])), top=view.top,
                    pixels=view.pixels, elongation=view.elongation)


def camera_pose(model: dict) -> tuple[np.ndarray, np.ndarray] | None:
    """
    Rotation and translation (board -> camera, board radii) from a calibration.

    The model's homography maps undistorted normalized image coordinates to the
    board, so its inverse is [r1 r2 t] up to scale. Returns (R, t) with the
    board's z axis pointing towards the camera, or None for a model without
    lens data (then pixels are not normalized and this doesn't apply).
    """
    if "camera_matrix" not in model:
        return None
    inverse = np.linalg.inv(np.asarray(model["homography"], dtype=np.float64))
    scale = 2 / (np.linalg.norm(inverse[:, 0]) + np.linalg.norm(inverse[:, 1]))
    r1, r2, t = (inverse * scale).T
    if t[2] < 0:  # the board must be in front of the camera
        r1, r2, t = -r1, -r2, -t
    r3 = np.cross(r1, r2)
    rotation = np.column_stack([r1, r2, r3])
    if (rotation.T @ -t)[2] < 0:  # camera on the negative-z side: flip z
        rotation[:, 2] = -r3
    return rotation, t


def dart_axis(model: dict, x: float, y: float) -> np.ndarray | None:
    """Unit image direction in which a dart standing straight out of the board at (x, y) points."""
    pose = camera_pose(model)
    if pose is None:
        return None
    rotation, t = pose
    ends = []
    for height in (0.0, AXIS_HEIGHT):
        camera = rotation @ np.array([x, y, height]) + t
        ends.append(calibration.distort(model, [camera[:2] / camera[2]])[0])
    direction = ends[1] - ends[0]
    return direction / np.linalg.norm(direction)


def orient(model: dict, view: DartView) -> DartView | None:
    """
    Check a camera's dart line against the board's normal there, and make sure
    `tip` is the end in the board. None when the line is too far off to be a dart.
    """
    line = np.subtract(view.top, view.tip)
    line /= max(np.linalg.norm(line), 1e-9)
    axis = dart_axis(model, *calibration.image_to_board(model, *view.tip))
    if axis is None:
        return view
    cos = float(line @ axis)  # axis points from the board up the dart
    if math.degrees(math.acos(min(1.0, abs(cos)))) > MAX_AXIS_ANGLE:
        return None
    if cos < 0:
        return DartView(tip=view.top, top=view.tip, pixels=view.pixels,
                        elongation=view.elongation)
    return view


@dataclass
class BoardLine:
    """A camera's dart line mapped onto the board: through `point` along `direction`."""

    camera: int
    point: np.ndarray       # board position of the visible lower end of the dart
    direction: np.ndarray   # unit vector
    mm_per_px: float = TIP_REFERENCE_MM_PER_PX  # coarsest board resolution at `point`


def mm_per_pixel(model: dict, u: float, v: float, step: float = 2.0) -> float:
    """How many mm on the board one image pixel at (u, v) covers, in its coarsest direction."""
    here = np.array(calibration.image_to_board(model, u, v))
    jacobian = np.column_stack([
        np.array(calibration.image_to_board(model, u + step, v)) - here,
        np.array(calibration.image_to_board(model, u, v + step)) - here,
    ]) / step * calibration.BOARD_RADIUS_MM
    return float(np.linalg.svd(jacobian, compute_uv=False)[0])


def board_line(camera: int, model: dict, view: DartView) -> BoardLine:
    """Map a camera's dart line onto the board plane."""
    tip = np.array(calibration.image_to_board(model, *view.tip))
    # The middle of the dart rather than its top: the top of a dart far away
    # can be above the board plane's horizon in the image
    middle = [(a + b) / 2 for a, b in zip(view.tip, view.top)]
    direction = np.array(calibration.image_to_board(model, *middle)) - tip
    norm = np.linalg.norm(direction)
    return BoardLine(camera, tip, direction / norm if norm > 1e-9 else np.array([0.0, 1.0]),
                     mm_per_pixel(model, *view.tip))


def intersect(lines: list[BoardLine], tip_weight: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    """
    Least-squares intersection of board lines; returns (point, distance of each line).

    Each line counts in proportion to how sharply its camera sees the board at
    the dart (mm per pixel, relative to the sharpest): a camera far from the
    dart sees it small, maybe partly hidden behind another dart, and its line
    can be a few degrees off. Unweighted, such a line pulled a 17 that two
    close cameras agreed on across the wire into the 2 (2026-12-28).

    With tip_weight > 0 the visible lower dart ends pull the point towards
    them as well, which settles where along nearly parallel lines it lies;
    each end pulls in proportion to how sharply its camera sees the board there.
    """
    normals = np.array([[-line.direction[1], line.direction[0]] for line in lines])
    offsets = np.array([n @ line.point for n, line in zip(normals, lines)])
    sharpest = min(max(line.mm_per_px, 1e-3) for line in lines)
    weights = np.array([sharpest / max(line.mm_per_px, 1e-3) for line in lines])
    rows, values = [normals * weights[:, None]], [offsets * weights]
    if tip_weight > 0:
        for line in lines:
            weight = math.sqrt(tip_weight) * TIP_REFERENCE_MM_PER_PX / max(line.mm_per_px, 1e-3)
            rows.append(weight * np.eye(2))
            values.append(weight * line.point)
    point, *_ = np.linalg.lstsq(np.vstack(rows), np.concatenate(values), rcond=None)
    return point, np.abs(normals @ point - offsets)


def _angle(a: BoardLine, b: BoardLine) -> float:
    cos = abs(float(a.direction @ b.direction))
    return math.degrees(math.acos(min(1.0, cos)))


def locate(lines: list[BoardLine]) -> tuple[np.ndarray, str]:
    """
    Board position of the dart tip from one or more camera lines, and how it was found.

    All lines are intersected when they agree. Otherwise (one camera saw
    something else, or its view was blocked) each pair of lines is tried, and
    the pair meeting closest to the visible lower ends of the darts wins. When
    that pair meets at a shallow angle, one camera sees much sharper and the
    intersection is behind that camera's visible tip, the tip is used. With no usable intersection, the visible lower
    ends are used directly.
    """
    if not lines:
        raise ValueError("Ingen kamera såg pilen")
    tips = best_tip(lines)

    def name(group):
        return "+".join(str(line.camera) for line in group)

    if len(lines) >= 3 and _spread(lines) >= MIN_LINE_ANGLE:
        point, distances = intersect(lines, TIP_WEIGHT)
        if distances.max() * calibration.BOARD_RADIUS_MM <= LINE_TOLERANCE_MM:
            return point, "skärning " + name(lines)
    pairs = [(a, b) for i, a in enumerate(lines) for b in lines[i + 1:]
             if _angle(a, b) >= MIN_LINE_ANGLE]
    if pairs:
        candidates = [(intersect(pair, TIP_WEIGHT)[0], pair) for pair in pairs]
        seeing = [c for c in candidates if not any(_tip_hidden(line, c[0]) for line in c[1])]
        point, pair = min(seeing or candidates, key=lambda c: np.linalg.norm(c[0] - tips))
        if np.linalg.norm(point - tips) * calibration.BOARD_RADIUS_MM <= MAX_TIP_OFFSET_MM:
            sharp, coarse = sorted(pair, key=lambda line: line.mm_per_px)
            if (_angle(*pair) < SHARP_TIP_ANGLE
                    and coarse.mm_per_px >= SHARP_TIP_RATIO * sharp.mm_per_px
                    and (point - sharp.point) @ sharp.direction > 0):
                return sharp.point, "spets " + str(sharp.camera)
            return point, "skärning " + name(pair)
    return tips, "spets " + name(lines)


def best_tip(lines: list[BoardLine]) -> np.ndarray:
    """
    The most trustworthy visible lower dart end. With two cameras, their mean
    weighted by 1 / (mm per pixel)^2, so the one that sees the board sharply
    there wins (the other may only see the top of a dart far away); with three
    or more, the end closest to the others, so a single stray one is outvoted.
    """
    points = np.array([line.point for line in lines])
    if len(lines) <= 2:
        weights = np.array([1 / max(line.mm_per_px, 1e-3) ** 2 for line in lines])
        return weights @ points / weights.sum()
    cost = [np.linalg.norm(points - point, axis=1).sum() for point in points]
    return points[int(np.argmin(cost))]


def tips_agreeing(lines: list[BoardLine], point: np.ndarray) -> int:
    """How many cameras see their visible dart tip within TIP_AGREE_MM of `point`."""
    return sum(np.linalg.norm(line.point - point) * calibration.BOARD_RADIUS_MM <= TIP_AGREE_MM
               for line in lines)


def line_spread_mm(lines: list[BoardLine], point: np.ndarray) -> float:
    """How far (mm) the camera line furthest from `point` passes from it."""
    return max(abs(float(np.array([-line.direction[1], line.direction[0]]) @ (point - line.point)))
               for line in lines) * calibration.BOARD_RADIUS_MM


def _tip_hidden(line: BoardLine, point: np.ndarray) -> bool:
    """
    Whether the camera's visible lower dart end lies far up the shaft from
    `point`: the tip is hidden (usually behind another dart), and the line was
    fitted to the upper part of the dart only, which can be a few degrees off.
    """
    behind = float((line.point - point) @ line.direction) * calibration.BOARD_RADIUS_MM
    return behind > HIDDEN_TIP_MM


def _spread(lines: list[BoardLine]) -> float:
    return max(_angle(a, b) for i, a in enumerate(lines) for b in lines[i + 1:])


def label(segment: int, multiplier: int) -> str:
    """Short label like the scoreboard's: T20, D16, 25, Bull, Miss."""
    if segment == 0 or multiplier == 0:
        return "Miss"
    if segment == 25:
        return "Bull" if multiplier == 2 else "25"
    return {1: "", 2: "D", 3: "T"}[multiplier] + str(segment)


def guesses(point: np.ndarray, mm: float = GUESS_MM) -> list[tuple[int, int]]:
    """
    Beds a dart located at `point` (normalized) may be in: the one `mm`
    further in first (a tip located from visible ends alone tends to be too
    far out: the thin point is hidden), then the one there, then those `mm`
    out or sideways; scoring beds before a miss. Empty when none of them scores.
    """
    radius = float(np.linalg.norm(point))
    outward = point / radius if radius > 1e-9 else np.array([0.0, -1.0])
    sideways = np.array([-outward[1], outward[0]])
    step = mm / calibration.BOARD_RADIUS_MM
    found = []
    for offset in (-step * outward, 0 * outward, step * outward, step * sideways, -step * sideways):
        bed = classify(*(point + offset))
        if bed[1] == 0:
            bed = (0, 0)
        if bed not in found:
            found.append(bed)
    if all(bed == (0, 0) for bed in found):
        return []
    found.sort(key=lambda bed: bed == (0, 0))
    return found[:MAX_GUESSES]


@dataclass
class Event:
    """Something the detector found: a dart, a takeout, or an unclear change."""

    kind: str                                   # "dart", "takeout", "removed", "duplicate" or "unclear"
    x: float | None = None
    y: float | None = None
    segment: int | None = None
    multiplier: int | None = None
    method: str = ""
    views: dict = field(default_factory=dict)   # camera id -> DartView
    lines: list = field(default_factory=list)   # BoardLine per camera
    changed: dict = field(default_factory=dict)  # camera id -> changed pixel count
    before: dict = field(default_factory=dict)  # camera id -> colour frame (reference)
    after: dict = field(default_factory=dict)   # camera id -> colour frame (now)
    # For an unclear dart that was still located: (segment, multiplier) the
    # player can pick from, most likely first, and where it was seen
    guesses: list = field(default_factory=list)
    guess_point: tuple | None = None
    # What it would have scored without asking: the bed at the located point,
    # or None when it would not have counted the dart at all
    detected: tuple | None = None

    def describe(self) -> str:
        """Short human-readable summary."""
        if self.kind != "dart":
            text = f"{self.kind} (ändrade pixlar {self.changed})"
            if self.guesses:
                text += f", gissning {' / '.join(label(*g) for g in self.guesses)}"
            return text
        score = label(self.segment, self.multiplier)
        return (f"pil {score} vid ({self.x:+.3f}, {self.y:+.3f}), {self.method}, "
                f"kameror {sorted(self.views)}")


class Detector:
    """Turns a stream of frame sets into dart events. Feed it with `feed()`."""

    def __init__(self, models: dict[int, dict], image_size=(1280, 720)):
        self.image_size = image_size
        self.set_models(models)
        self.reference = None      # camera -> blurred colour frame, after the last event
        self.reference_frames = None
        self.empty = None          # camera -> blurred colour frame of the board without darts
        self.empty_known = {}      # camera -> mask of `empty` pixels still known after a board turn
        self.empty_change = 0      # changed pixels against `empty` after the last event
        self.leftover = False      # some camera still saw a change against `empty` at the last event
        self.previous_small = None
        self.moving = False
        self.still = 0
        self.last_event_time = 0.0
        self.darts = 0             # darts on the board since the last takeout
        self.last_dart = None      # (time, board point) of the last dart

    def set_models(self, models: dict[int, dict], move_empty: bool = False) -> None:
        """
        Use new calibration models (e.g. after the board moved). With
        `move_empty`, the stored empty board was taken before the movement and
        is moved along, so a takeout is still recognized afterwards.
        """
        old = getattr(self, "models", None)
        if move_empty and old and getattr(self, "empty", None):
            for cid, image in self.empty.items():
                if models[cid] is old[cid]:
                    continue
                self.empty[cid], known = tracking.remap(image, old[cid], models[cid])
                previous = self.empty_known.get(cid)
                if previous is not None:  # what was unknown before stays unknown, moved along
                    known = cv2.bitwise_and(known, tracking.remap(previous, old[cid], models[cid])[0])
                self.empty_known[cid] = known
        self.models = dict(models)
        self.masks = {cid: board_mask(model, self.image_size) for cid, model in models.items()}
        self.small_masks = {cid: cv2.resize(mask, SMALL_SIZE, interpolation=cv2.INTER_NEAREST) > 0
                            for cid, mask in self.masks.items()}

    def reset(self, frames: dict, now: float = 0.0) -> None:
        """Take `frames` as the empty board."""
        blurred = {cid: to_blurred(frame) for cid, frame in frames.items()}
        self.reference = blurred
        self.reference_frames = dict(frames)
        self.empty = blurred
        self.empty_known = {}
        self.empty_change = 0
        self.leftover = False
        self.previous_small = {cid: to_small(frame) for cid, frame in frames.items()}
        self.moving = False
        self.still = 0
        self.last_event_time = now
        self.darts = 0
        self.last_dart = None

    def feed(self, frames: dict, now: float) -> Event | None:
        """Process one set of frames; return an event when the view has settled after motion."""
        if self.reference is None:
            self.reset(frames, now)
            return None
        small = {cid: to_small(frame) for cid, frame in frames.items()}
        motion = False
        for cid, image in small.items():
            mask = self.small_masks[cid]
            moved = cv2.absdiff(image, self.previous_small[cid])[mask] > MOTION_PIXEL
            if moved.mean() > MOTION_FRACTION:
                motion = True
        self.previous_small = small

        if motion:
            self.moving = True
            self.still = 0
            return None
        self.still += 1
        if not self.moving:
            if now - self.last_event_time > REFRESH_SECONDS:
                self._refresh(frames, now)
            return None
        if self.still < STILL_FRAMES:
            return None
        self.moving = False
        self.last_event_time = now
        return self.evaluate(frames)

    def _refresh(self, frames: dict, now: float) -> None:
        """Follow slow light changes while nothing happens."""
        self.last_event_time = now
        blurred = {cid: to_blurred(frame) for cid, frame in frames.items()}
        changed = {cid: cv2.countNonZero(change_mask(self.reference[cid], g, self.masks[cid]))
                   for cid, g in blurred.items()}
        if max(changed.values()) < MIN_DART_PIXELS:
            self.reference = blurred
            self.reference_frames = dict(frames)
            if not self._occupied():  # the empty board, as it looks now
                self.empty = blurred
                self.empty_known = {}
                self.empty_change = 0
                self.leftover = False

    def _occupied(self) -> bool:
        """
        Something is in the board: a registered dart, or a change against the
        empty board that stayed (e.g. a miss outside the double ring left unclear).
        """
        return self.darts > 0 or self.leftover

    def _empty_mask(self, cid: int) -> np.ndarray:
        known = self.empty_known.get(cid)
        return self.masks[cid] if known is None else cv2.bitwise_and(self.masks[cid], known)

    def _against_empty(self, blurred: dict) -> tuple[list[int], bool]:
        """Changed pixels per camera against the empty board, and whether it looks empty."""
        counts = [cv2.countNonZero(empty_change_mask(self.empty[cid], g, self._empty_mask(cid)))
                  for cid, g in blurred.items()]
        quiet = sum(n < (MOVED_EMPTY_PIXELS if cid in self.empty_known else MIN_DART_PIXELS)
                    for cid, n in zip(blurred, counts))
        return counts, quiet >= min(EMPTY_VOTES, len(blurred))

    def check_takeout(self, frames: dict) -> Event | None:
        """
        A takeout event if something was in the board and these (settled)
        frames look like the empty board, e.g. right after the empty board was
        moved along with a turned board. Otherwise None.
        """
        blurred = {cid: to_blurred(frame) for cid, frame in frames.items()}
        counts, looks_empty = self._against_empty(blurred)
        if not (self._occupied() and looks_empty):
            return None
        event = Event("takeout", changed=dict(zip(blurred, counts)),
                      before=self.reference_frames, after=dict(frames))
        self.darts = 0
        self.empty = blurred
        self.empty_known = {}
        self.reference = blurred
        self.reference_frames = dict(frames)
        self.empty_change = sum(counts)
        self.leftover = False
        return event

    def evaluate(self, frames: dict) -> Event:
        """Compare settled frames with the reference and classify what happened."""
        blurred = {cid: to_blurred(frame) for cid, frame in frames.items()}
        changes = {cid: change_mask(self.reference[cid], g, self.masks[cid]) for cid, g in blurred.items()}
        changed = {cid: cv2.countNonZero(c) for cid, c in changes.items()}
        empty_counts, looks_empty = self._against_empty(blurred)
        empty_change = sum(empty_counts)
        event = Event("unclear", changed=changed, before=self.reference_frames, after=dict(frames))

        def accept(kind: str) -> Event:
            event.kind = kind
            self.reference = blurred
            self.reference_frames = dict(frames)
            self.empty_change = empty_change
            self.leftover = max(empty_counts) >= MIN_DART_PIXELS
            return event

        if max(changed.values()) < MIN_DART_PIXELS:
            event.kind = "none"
            return event
        if self._occupied() and looks_empty:
            self.darts = 0
            self.empty = blurred
            self.empty_known = {}
            return accept("takeout")
        # Fewer changes against the empty board than before: a dart was pulled out
        if self.darts and empty_change < self.empty_change - sum(changed.values()) / 2:
            self.darts = max(0, self.darts - 1)
            return accept("removed")
        height, width = next(iter(blurred.values())).shape[:2]
        size = height * width
        if max(changed.values()) > MAX_DART_FRACTION * size:
            return accept("unclear")

        lines = []
        for cid, change in changes.items():
            view = find_dart(change)
            if view is not None:
                view = orient(self.models[cid], view)
            if view is None:
                continue
            view = extend_tip(self.reference[cid], blurred[cid], view)
            event.views[cid] = view
            lines.append(board_line(cid, self.models[cid], view))
        if not lines:
            return accept("unclear")
        point, method = locate(lines)
        event.lines = lines
        event.method = method
        radius = np.linalg.norm(point)
        if radius > MAX_RADIUS:
            return accept("unclear")  # nothing sticks out there
        if (method.startswith("spets") and radius > MAX_TIP_ONLY_RADIUS
                and tips_agreeing(lines, point) < 2):
            event.guesses = guesses(point)
            if event.guesses:
                event.guess_point = (float(point[0]), float(point[1]))
            return accept("unclear")  # would not have counted: event.detected stays None
        now = self.last_event_time
        if (self.last_dart is not None and now - self.last_dart[0] < DUPLICATE_SECONDS
                and np.linalg.norm(point - self.last_dart[1]) * calibration.BOARD_RADIUS_MM
                < DUPLICATE_MM):
            return accept("duplicate")
        self.last_dart = (now, point)
        if method.startswith("spets") or line_spread_mm(lines, point) > LINE_DISAGREE_MM:
            near_wire = guesses(point, WIRE_GUESS_MM)
            if len(near_wire) > 1:
                event.guesses = near_wire
                event.guess_point = (float(point[0]), float(point[1]))
                segment, multiplier = classify(*point)
                event.detected = (segment, multiplier) if multiplier else (0, 0)
                return accept("unclear")
        event.x, event.y = float(point[0]), float(point[1])
        event.segment, event.multiplier = classify(event.x, event.y)
        self.darts += 1
        return accept("dart")


def draw_event(event: Event, camera: int, models: dict) -> np.ndarray:
    """Debug image for one camera: the change, the fitted line and the found tip."""
    image = event.after[camera].copy()
    before = to_blurred(event.before[camera])
    after = to_blurred(event.after[camera])
    mask = np.full(before.shape[:2], 255, np.uint8)
    changed = change_mask(before, after, mask)
    contours, _ = cv2.findContours(changed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(image, contours, -1, (0, 0, 255), 1)
    view = event.views.get(camera)
    if view is not None:
        cv2.line(image, tuple(round(c) for c in view.top), tuple(round(c) for c in view.tip),
                 (0, 255, 255), 1, cv2.LINE_AA)
        cv2.circle(image, tuple(round(c) for c in view.tip), 6, (0, 255, 255), 1, cv2.LINE_AA)
    if event.x is not None:
        u, v = calibration.board_to_image(models[camera], event.x, event.y)
        cv2.drawMarker(image, (round(u), round(v)), (0, 255, 0), cv2.MARKER_CROSS, 24, 2)
    cv2.putText(image, event.describe()[:90], (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                (0, 255, 0), 2, cv2.LINE_AA)
    return image
