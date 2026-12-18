"""Submit and retrieve the film's Seedance 2 clips through TokenFans."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4


BASE = "https://tokenfans.ai"
MODEL = "seedance-2"
PROMO = Path(__file__).resolve().parents[2]
WORK = PROMO / "out" / "codex" / "seedance"
VIDEO_PATH = "/v1/videos/generations"
TERMINAL = {"failed", "safety_failed", "cancelled", "canceled", "expired", "error"}
LOOK = (
    "Cinematic premium industrial technology brand film. Landscape 16:9 composition. "
    "Restrained deep indigo and graphite palette with warm amber practical lighting, "
    "photoreal material and physics, subtle haze, crisp lighting, high dynamic range, smooth camera. "
    "Deliver clean photographic plates without words, numbers, subtitles, logos or interface text. "
)
HERO = (
    "One compact graphite-gray mobile manipulator robot, about 1 meter tall, "
    "a single horizontal amber status light at the front of its low four-wheeled base, "
    "a black three-joint industrial robot arm and a two-finger padded parallel gripper, "
    "with a small rectangular camera above the lower amber strip. "
    "The setting is an immaculate industrial plant service aisle with dark blue vertical steel columns, "
    "a polished slate floor with a thin amber guide line, a brushed-metal control panel on a column "
    "with one large round amber push button, and overhead LED light strips. "
)
INITIAL = {
    "patrol": (15, LOOK + HERO +
        "The robot travels slowly and purposefully down this one aisle toward the control panel. "
        "Begin with a ground-level front three-quarter wide tracking shot with the whole robot visible, "
        "then arc to the side and follow the wheels as the robot stops exactly alongside the panel. "
        "Gently slide up and closer as the arm rotates and the gripper extends toward the button. "
        "Hold briefly on the remaining gap, then an extreme close-up of the closed gripper physically "
        "depressing the round push button once. Its amber light brightens with actual physical contact. "
        "The gripper retracts slightly. Keep the same machine proportions and panel location throughout. "
        "Frame the action in the right two thirds to allow copy on the left."),
    "chip": (12, LOOK +
        "Macro product cinematography inside an unbranded dark metallic computing board. "
        "First five seconds: a low dolly past intricate etched copper traces and controlled electric amber "
        "highlights toward a single black square chip, gliding focus and a decisive light pulse across it. "
        "Then the camera continues laterally to reveal three different unbranded square edge-compute modules "
        "in an orderly diagonal, mounting on machined graphite carriers, dimensional heat spreaders, "
        "tiny solder detail, indigo reflections and clear warm rim light. Keep the chips framed on the right."),
    "fleet": (6, LOOK +
        "A continuous slow lateral dolly across a line of five distinct working robot prototypes in one refined "
        "industrial studio, all visible as the camera pulls back by the end. From left to right a robust four-legged "
        "inspection robot, a tall biped humanoid, an industrial robot arm on a workbench, a compact wheeled mobile "
        "manipulator, and a broad autonomous commercial floor scrubber. Five individually distinct bodies, "
        "realistic silhouettes and scale, graphite metal with small amber accents. An amber floor light sweeps the "
        "stationary lineup. Frame the robots below the upper quarter with real spacing between them."),
    "cloud": (15, LOOK +
        "Cinematic visualization of an industrial robotics engineering platform in one piece. "
        "Opening: over-the-shoulder approach through long rows of dark server racks with synchronized amber lights. "
        "At five seconds, match cut to a high-angle three-dimensional digital simulation of a working aisle with "
        "a thin amber route, wireframe structural geometry and a small unbranded robot, physically plausible "
        "engineering test environment. At ten seconds, a clean perspective view of several translucent layers "
        "of trajectory trace data returning to a server cabinet, high contrast and restrained lines. "
        "Elegant grounded enterprise technology visual rather than a fantastical hologram."),
    "ecosystem": (8, LOOK +
        "Rapid premium montage with three readable environments. Begin with tactile macro close-ups of a "
        "robot joint, a compact vision sensor and a machined computing module. Match cut to a quadruped "
        "inspection robot moving slowly through a plant utility bay, then a dark autonomous commercial floor "
        "scrubber driving across polished concrete, then a fixed industrial arm handling a small component "
        "on an indoor worktable. Distinct cinematic shots, credible physical operation, clean and uncluttered."),
}
FOLLOWUPS = {
    "route": (12, LOOK + HERO +
        "Start with the exact provided image. Preserve precisely the same arm, body shape, single amber strip, "
        "the same aisle and its architecture, same colors and same panel. A smooth lateral ground-level camera "
        "tracks the robot continuing its inspection route, carefully making a slight steering adjustment around "
        "a low graphite equipment case and ultimately stopping next to the same metal control panel. "
        "Show realistic wheel motion with traction, steady acceleration and controlled deceleration. Calm, "
        "purposeful movement. Maintain broad negative space on the left. One physically continuous shot."),
    "confirm": (9, LOOK + HERO +
        "Start in the exact position, robot, lighting and control panel of the provided image. "
        "Keep the arm and amber button mechanically and visually identical. Use an extreme macro close shot "
        "of the closed gripper extending and gently pushing the same amber button. The button cap physically "
        "moves inward on contact and glows. The arm then retracts. A measured camera glide backward reveals "
        "the same robot waiting next to the same panel. No extra fingers, no second button, no scene change."),
}


class SameOrigin(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        return None


def api_key():
    if value := os.environ.get("TOKENFANS_API_KEY"):
        return value
    root = Path.home() / "Library/Application Support/AgentOS for Physical Agent/state/workspaces"
    connected = []
    for path in root.glob("*/credentials/tokenfans.json"):
        data = json.loads(path.read_text())
        if data.get("origin") in (BASE, f"{BASE}/") and data.get("api_key"):
            connected.append(data["api_key"])
    if len(connected) != 1:
        raise RuntimeError("A single TokenFans connection or TOKENFANS_API_KEY is required")
    return connected[0]


def send(path, *, body=None, media_type="application/json"):
    key = api_key()
    headers = {"Authorization": "Bearer " + key, "Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = media_type
    request = Request(BASE + path, data=body, headers=headers)
    try:
        with build_opener(SameOrigin).open(request, timeout=55) as response:
            return json.load(response)
    except HTTPError as error:
        data = error.read(1800).decode(errors="replace").replace(key, "[redacted]")
        data = re.sub(r"(sk-tkf-)[A-Za-z0-9_-]+", r"\1[redacted]", data)
        raise RuntimeError(f"HTTP {error.code} at {path.split('?')[0]}: {data}") from None


def upload(path):
    boundary = uuid4().hex
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="reference.jpg"\r\n'
            'Content-Type: image/jpeg\r\n\r\n').encode() + path.read_bytes()
    body += f"\r\n--{boundary}--\r\n".encode()
    result = send(VIDEO_PATH + "/reference-image", body=body,
                  media_type=f"multipart/form-data; boundary={boundary}")
    for record in (result, result.get("data") or {}):
        for field in ("url", "image_url", "first_frame_image"):
            if isinstance(record, dict) and isinstance(value := record.get(field), str):
                return value
    raise RuntimeError(f"Missing reference image URL; response fields: {list(result)}")


def save_json(path, data):
    stage = path.with_suffix(".tmp")
    stage.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    stage.replace(path)


def submit(name, seconds, prompt, ref=None):
    task_path = WORK / f"{name}.task.json"
    if task_path.exists():
        print(f"{name}: existing task", flush=True)
        return
    payload = {
        "model": MODEL, "prompt": prompt, "duration": seconds, "ratio": "16:9",
        "resolution": "720p", "generate_audio": False,
    }
    if ref:
        payload["first_frame_image"] = upload(ref)
    pending = task_path.with_suffix(".pending")
    try:
        with pending.open("x") as marker:
            marker.write(f"{time.time():.0f}\n")
    except FileExistsError:
        raise RuntimeError(f"{name}: prior submission needs reconciliation") from None
    try:
        result = send(VIDEO_PATH, body=json.dumps(payload, ensure_ascii=False).encode())
    except RuntimeError as error:
        if any(str(error).startswith(f"HTTP {code} ") for code in (400, 401, 402, 403, 404, 422, 429)):
            pending.unlink()
        raise
    record = result.get("task") or {}
    task_id = result.get("task_id") or record.get("task_id")
    if not task_id:
        raise RuntimeError(f"{name}: creation response has no task ID; fields: {list(result)}")
    summary = {
        "task_id": str(task_id),
        "amount_major": result.get("amount_major", record.get("amount_major")),
        "billing_currency": result.get("billing_currency", record.get("billing_currency")),
    }
    save_json(task_path, summary)
    pending.unlink()
    print(f"{name}: submitted {task_id} · {summary['amount_major']} {summary['billing_currency']}", flush=True)


def download(url, output):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username:
        raise RuntimeError("TokenFans returned an unexpected media URL")
    stage = output.with_suffix(".part")
    with build_opener(SameOrigin).open(url, timeout=80) as response, stage.open("wb") as stream:
        shutil.copyfileobj(response, stream)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,duration", "-of", "json", str(stage)], check=True, capture_output=True,
    )
    if not json.loads(probe.stdout).get("streams"):
        raise RuntimeError("Downloaded output contains no video stream")
    stage.replace(output)


def status(name):
    target = WORK / f"{name}.mp4"
    if target.exists():
        return True
    task_path = WORK / f"{name}.task.json"
    task_id = json.loads(task_path.read_text())["task_id"]
    query = urlencode({"task_id": task_id, "model": MODEL, "include_usage": "true"})
    result = send(f"{VIDEO_PATH}/results?{query}")
    task = result.get("task") or {}
    current = task.get("status") or result.get("task_status") or result.get("status")
    progress = task.get("progress", result.get("progress"))
    print(f"{name}: {current} {progress if progress is not None else ''}", flush=True)
    if current in TERMINAL:
        detail = task.get("error_message") or result.get("error_message") or current
        raise RuntimeError(f"{name}: {str(detail).replace(api_key(), '[redacted]')}")
    url = task.get("result_url") or result.get("url") or result.get("result_url")
    if not url:
        return False
    download(url, target)
    print(f"{name}: downloaded", flush=True)
    return True


def monitor(names):
    deadline = time.monotonic() + 35 * 60
    pending = tuple(names)
    while pending and time.monotonic() < deadline:
        with ThreadPoolExecutor(max_workers=4) as pool:
            checks = [pool.submit(status, name) for name in pending]
            waiting = []
            failures = []
            for name, check in zip(pending, checks):
                try:
                    if not check.result():
                        waiting.append(name)
                except (OSError, TimeoutError) as error:
                    print(f"{name}: temporary read error ({type(error).__name__})", flush=True)
                    waiting.append(name)
                except RuntimeError as error:
                    if any(f"HTTP {code}" in str(error) for code in (429, 500, 502, 503, 504)):
                        print(f"{name}: temporary API response", flush=True)
                        waiting.append(name)
                    else:
                        failures.append(str(error))
            if failures:
                for failure in failures:
                    print(failure, flush=True)
        pending = tuple(waiting)
        if pending:
            time.sleep(15)
    missing = [name for name in names if not (WORK / f"{name}.mp4").is_file()]
    if missing:
        raise SystemExit("Missing clips: " + ", ".join(missing))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_subparsers(dest="action", required=True)
    bootstrap = group.add_parser("initial")
    bootstrap.add_argument("names", nargs="*", choices=tuple(INITIAL))
    follow = group.add_parser("followup")
    follow.add_argument("name", choices=tuple(FOLLOWUPS))
    follow.add_argument("image", type=Path)
    watch = group.add_parser("monitor")
    watch.add_argument("names", nargs="+", choices=tuple(INITIAL | FOLLOWUPS))
    group.add_parser("balance")
    args = parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if args.action == "balance":
        result = send("/v1/me/billing/balance")
        data = result.get("data") or {}
        print(json.dumps({k: v for k, v in data.items()
                          if any(term in k.lower() for term in ("balance", "available", "currency", "credit"))
                          and isinstance(v, (float, int, str))}, ensure_ascii=False))
    elif args.action == "initial":
        names = tuple(dict.fromkeys(args.names)) or tuple(INITIAL)
        with ThreadPoolExecutor(max_workers=3) as pool:
            submissions = [pool.submit(submit, name, *INITIAL[name]) for name in names]
            for submission in submissions:
                submission.result()
    elif args.action == "followup":
        submit(args.name, *FOLLOWUPS[args.name], args.image)
    else:
        monitor(args.names)


if __name__ == "__main__":
    main()
