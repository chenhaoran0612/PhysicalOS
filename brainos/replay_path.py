"""Where the robot and the camera are in every picture of a replay clip (issue #107, docs/TASK_DISPLAY.md).

A run record keeps about one sample a second: ``{t, x, y, yaw}``. A clip plays the whole run in a fixed
number of seconds, so that it can loop on a screen: this module turns the samples into one robot pose per
picture, and a camera that starts close behind the robot, rises over the whole place and comes back down to
where it started. Only the standard library: the console's backend plans with it, the drawing child
(``mujoco_replay``) draws what it planned, and the tests need no simulator.

Nothing here invents movement: the robot is only ever placed between two recorded samples.
"""
import math

MIN_SAMPLES = 4                 # fewer placed samples than this is not a route worth a clip
MIN_DISTANCE_M = 1.0
FPS = 24
SECONDS = 36.0
MAX_FRAMES = 2400
SOUTH = 110.0                   # where the scene previews look from (mujoco_view.VIEW_AZIMUTH)

NEAR_M = 4.4                    # how far behind the robot the close camera stands

# The camera's script: (share of the clip, elevation °, share of "the whole place" in the distance (0 = NEAR_M
# behind the robot), share of "behind the robot" in the direction (0 = from the south), share of "the middle of
# the place" in what is looked at, turn ° added to the direction).
# The first and the last line are the same and do not follow the robot's heading (it leaves facing one way and
# comes back facing another), so the end of a run that returns to its start meets the clip's beginning.
SHOTS = (
    (0.00, -16.0, 0.00, 0.0, 0.0, 0.0),
    (0.07, -14.0, 0.00, 1.0, 0.0, 20.0),
    (0.24, -12.0, 0.00, 1.0, 0.0, -18.0),
    (0.40, -40.0, 0.45, 0.25, 0.35, 0.0),
    (0.56, -58.0, 1.00, 0.0, 0.8, 18.0),
    (0.74, -46.0, 0.95, 0.0, 0.7, 62.0),
    (0.88, -24.0, 0.20, 0.7, 0.1, 30.0),
    (1.00, -16.0, 0.00, 0.0, 0.0, 0.0),
)


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def track(samples):
    """The samples that say where the robot was, in order of time: ``[(t, x, y, yaw)]`` with ``yaw`` made
    continuous (no jump at ±π). Samples without a place are left out; a missing heading takes the one before."""
    placed = []
    for sample in samples or []:
        if not isinstance(sample, dict) or not all(_finite(sample.get(key)) for key in ('t', 'x', 'y')):
            continue
        placed.append((float(sample['t']), float(sample['x']), float(sample['y']),
                       float(sample['yaw']) if _finite(sample.get('yaw')) else None))
    placed.sort(key=lambda row: row[0])
    out, yaw = [], None
    for t, x, y, heading in placed:
        if out and t <= out[-1][0]:
            continue
        if heading is None:
            heading = yaw if yaw is not None else 0.0
        elif yaw is not None:
            heading = yaw + math.atan2(math.sin(heading - yaw), math.cos(heading - yaw))
        yaw = heading
        out.append((t, x, y, heading))
    return out


def length(points):
    return sum(math.hypot(b[1] - a[1], b[2] - a[2]) for a, b in zip(points, points[1:]))


def usable(samples):
    """Whether a record's samples are a route a clip can follow."""
    points = track(samples)
    return len(points) >= MIN_SAMPLES and length(points) >= MIN_DISTANCE_M


def _at(points, t):
    if t <= points[0][0]:
        return points[0][1:]
    if t >= points[-1][0]:
        return points[-1][1:]
    low, high = 0, len(points) - 1
    while high - low > 1:
        middle = (low + high) // 2
        if points[middle][0] <= t:
            low = middle
        else:
            high = middle
    a, b = points[low], points[high]
    share = (t - a[0]) / (b[0] - a[0])
    return tuple(a[i] + (b[i] - a[i]) * share for i in (1, 2, 3))


def _smooth(values, reach):
    """A moving average over ``reach`` pictures on either side (shorter at the ends)."""
    if reach <= 0:
        return list(values)
    out = []
    for index in range(len(values)):
        part = values[max(0, index - reach):index + reach + 1]
        out.append(sum(part) / len(part))
    return out


def poses(points, frames, fps=FPS):
    """``[(x, y, yaw, t)]``, one per picture: the run from its first sample to its last, corners rounded a little
    (a third of a second), so that a robot sampled once a second does not move in straight pieces."""
    start, end = points[0][0], points[-1][0]
    raw = [_at(points, start + (end - start) * index / max(1, frames - 1)) for index in range(frames)]
    reach = max(1, int(fps / 3))
    xs, ys, yaws = (_smooth([row[i] for row in raw], reach) for i in (0, 1, 2))
    return [(xs[i], ys[i], yaws[i], start + (end - start) * i / max(1, frames - 1)) for i in range(frames)]


def _ease(share):
    share = min(1.0, max(0.0, share))
    return share * share * (3.0 - 2.0 * share)


START_TURNS = (0.0, 30.0, -30.0, 60.0, -60.0, 90.0, -90.0, 130.0, -130.0, 180.0)    # from the south first; tried in this order


def _shot(share, start_turn=None):
    shots = SHOTS if start_turn is None else (SHOTS[0][:5] + (start_turn,),) + SHOTS[1:-1] + (SHOTS[-1][:5] + (start_turn,),)
    return _between(shots, share)


def _between(shots, share):
    for before, after in zip(shots, shots[1:]):
        if share <= after[0]:
            part = _ease((share - before[0]) / (after[0] - before[0]))
            return tuple(before[i] + (after[i] - before[i]) * part for i in range(1, 6))
    return shots[-1][1:]


def _blend_angle(a, b, share):
    """From direction ``a`` to ``b`` (degrees) the short way round."""
    return a + math.degrees(math.atan2(math.sin(math.radians(b - a)), math.cos(math.radians(b - a)))) * share


def cameras(robot, centre, whole, height, fps=FPS, start_turn=None):
    """One camera per picture for the robot poses ``robot``: ``{'lookat': [x, y, z], 'azimuth', 'elevation',
    'distance'}`` as MuJoCo's free camera reads them. ``centre`` is the middle of the place, ``whole`` the
    distance from which all of it is in the picture, ``height`` how high the robot's base is. ``start_turn``: the
    side the clip begins and ends on, when the usual one has something standing in the way (``START_TURNS``)."""
    frames = len(robot)
    behind = _smooth([math.degrees(pose[2]) for pose in robot], max(1, int(fps * 0.8)))    # a camera lags a turning robot
    out = []
    for index, pose in enumerate(robot):
        elevation, wide, chase, middle, turn = _shot(index / max(1, frames - 1), start_turn)
        distance = NEAR_M + (max(whole, NEAR_M) - NEAR_M) * wide
        azimuth = _blend_angle(SOUTH, behind[index], chase) + turn
        lookat = [pose[0] + (centre[0] - pose[0]) * middle, pose[1] + (centre[1] - pose[1]) * middle,
                  height * (1.0 - middle) + 0.6 * middle]
        out.append({'lookat': lookat, 'azimuth': azimuth, 'elevation': elevation, 'distance': distance, 'wide': wide})
    return out


def settle_distances(wanted, free, wide, fps=FPS):
    """How far back each camera really stands. The close camera never stands behind the wall or shelf found in its
    way (``free``), without the jump a shelf passing by would give — the nearest of the pictures around, then
    averaged. The camera over the whole place (``wide`` towards 1) looks down on the shelves and keeps its distance."""
    reach = max(1, int(fps / 2))
    limited = [w if share >= 0.4 else min(w, f) + (w - min(w, f)) * share / 0.4 for w, f, share in zip(wanted, free, wide)]
    nearest = [min(limited[max(0, i - reach):i + reach + 1]) for i in range(len(limited))]
    return _smooth(nearest, reach)


def plan(samples, seconds=SECONDS, fps=FPS):
    """``{'frames', 'fps', 'speed', 'poses'}`` for a record's samples, or ``None`` when they are no route.
    ``speed`` is how many times faster than the run the clip plays."""
    points = track(samples)
    if len(points) < MIN_SAMPLES or length(points) < MIN_DISTANCE_M:
        return None
    frames = int(min(MAX_FRAMES, max(fps, round(seconds * fps))))
    took = points[-1][0] - points[0][0]
    return {'frames': frames, 'fps': fps, 'speed': round(took / (frames / fps), 2), 'poses': poses(points, frames, fps),
            'route': [[round(p[1], 3), round(p[2], 3)] for p in points], 'run_seconds': round(took, 1)}
