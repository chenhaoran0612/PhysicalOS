"""Seedance clips for the 30-second film, through the TokenFans gateway.

    TOKENFANS_KEY_FILE=<file holding the key> python3 -I q30/seedance.py price     # balance only
    TOKENFANS_KEY_FILE=... python3 -I q30/seedance.py submit [names...]            # one task per shot
    TOKENFANS_KEY_FILE=... python3 -I q30/seedance.py fetch                        # wait and download

The key is read from TOKENFANS_KEY_FILE (or TOKENFANS_API_KEY) and never printed. Tasks and clips go to
out/q30/seedance/. A shot that already has a task file is not submitted again.
"""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from uuid import uuid4
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

BASE = os.environ.get('TOKENFANS_BASE', 'https://tf.neuxmind.com')
MODEL = os.environ.get('SEEDANCE_MODEL', 'seedance-2')
RESOLUTION = os.environ.get('SEEDANCE_RESOLUTION', '1080p')
WORK = Path(__file__).resolve().parents[1] / 'out' / 'q30' / 'seedance'
VIDEO = '/v1/videos/generations'
FAILED = {'failed', 'safety_failed', 'cancelled', 'canceled', 'expired', 'error'}
WAIT_LIMIT = 40 * 60

LOOK = ('Photoreal live-action commercial footage for a premium edge-AI technology brand film, shot on a cinema camera, '
        '16:9, natural skin tones, real materials, shallow depth of field, deep indigo and violet ambient light with '
        'warm amber practical lights, subtle haze, smooth motivated camera moves. Real people and real machines, '
        'not CGI, not animation. No words, letters, numbers, logos, subtitles or screen text anywhere. ')

SHOTS = {
    'board': (5, LOOK + 'Extreme macro of a dark green-black circuit board inside a robot. The camera glides low across '
              'fine copper traces toward a single square processor; a soft amber light pulse travels along the traces '
              'and the chip edge catches violet rim light. Shallow focus pull from traces to chip.'),
    'engineer': (4, LOOK + 'A focused young Asian female robotics engineer in a dark navy work jacket kneels beside a '
                 'four-legged inspection robot in a modern lab, adjusts a sensor on its head with gloved fingers, then '
                 'looks up as the robot lifts its head. Medium close-up, slow push-in, warm rim light on her face.'),
    'control': (5, LOOK + 'An operations room at dusk: a male operator in his thirties at a curved desk taps a tablet '
                'to dispatch a task; behind him large dark wall displays glow with abstract violet map shapes and moving '
                'amber dots, no readable text. Over-the-shoulder, slow lateral move.'),
    'fleet': (6, LOOK + 'A slow lateral dolly across five different real robots standing in a dark industrial studio, '
              'evenly spaced on a polished concrete floor: a four-legged inspection robot, a tall humanoid robot, an '
              'industrial robot arm on a pedestal, a compact wheeled mobile robot with an arm, and a commercial floor '
              'scrubbing robot. An amber light sweeps across them. Robots occupy the lower two thirds of the frame.'),
    'module': (5, LOOK + 'Close-up of a technician\'s hands sliding a compact dark metal edge-computing module into the '
               'open back of a robot, connectors seating with a click, a small amber status light turning on. '
               'Macro detail of machined aluminium and heat-sink fins, slow push-in.'),
    'night': (6, LOOK + 'Night, light rain. A four-legged inspection robot walks steadily along a wet road through an '
              'industrial park between pipe racks and tanks, its small amber light on, puddles reflecting violet '
              'street lights. Low tracking shot alongside the robot, then it continues away from camera.'),
    'press': (5, LOOK + 'In a clean industrial plant aisle with dark blue steel columns, a compact graphite wheeled '
              'mobile robot with a black three-joint arm stops beside a control panel and its two-finger gripper presses '
              'a large round amber push button, which lights up. Side medium shot that moves into a close-up of the press.'),
    'clean': (4, LOOK + 'A large autonomous commercial floor-scrubbing robot drives across the polished floor of a bright '
              'airport concourse in the early morning, a few travellers with suitcases walk past naturally, reflections '
              'on the wet floor. Wide shot, slow dolly following the robot.'),
    # the line-up again, starting on the company's own floor-scrubber picture so that robot is the real one
    'fleet2': (6, 'Photoreal live-action commercial footage, cinema camera, 16:9, real materials, smooth motivated '
               'camera move. Start exactly on the provided image: a grey commercial floor-scrubbing robot in a clean '
               'underground parking garage. Keep this robot exactly as in the image, same shape, colours, panels and '
               'markings; it stays still. The camera slowly pulls back and dollies sideways to reveal four more real '
               'robots standing still in one evenly spaced line beside it on the same polished concrete floor: a '
               'four-legged inspection robot, a tall humanoid robot, an industrial robot arm on a pedestal, and a '
               'compact wheeled mobile robot with an arm. The light dims slightly to a cooler blue tone with warm '
               'amber accents. Real machines, not CGI, not animation. No added text, captions or new logos.'),
    # played backwards in the film: the line-up in the first fleet shot's order, ending on the company's scrubber
    'fleet3raw': (6, 'Photoreal live-action commercial footage, cinema camera, 16:9, real materials, one smooth '
                  'continuous camera move. Start exactly on the provided image: a grey commercial floor-scrubbing '
                  'robot in a clean underground parking garage. Keep this robot exactly as in the image, same shape, '
                  'colours, panels and markings. The camera slowly pulls back and trucks to the left, revealing four '
                  'more real robots standing in one evenly spaced straight line to the left of the scrubber, in this '
                  'order from the scrubber leftwards: a compact wheeled mobile robot with an arm, a tall humanoid '
                  'robot, an industrial robot arm on a pedestal, and a four-legged inspection robot at the far left. '
                  'End on a wide shot with all five robots in frame, the scrubber at the right end. Every robot stays '
                  'completely still, no people, no moving lights, steady lighting. Real machines, not CGI, not '
                  'animation. No added text, captions or new logos.'),
    # as fleet3raw, with the quadruped drawn after a real product (the Xingji CS1 from its developer manual)
    'fleet4raw': (6, 'Photoreal live-action commercial footage, cinema camera, 16:9, real materials, one smooth '
                  'continuous camera move. Start exactly on the provided image: a grey commercial floor-scrubbing '
                  'robot in a clean underground parking garage. Keep this robot exactly as in the image, same shape, '
                  'colours, panels and markings. The camera slowly pulls back and trucks to the left, revealing four '
                  'more real robots standing in one evenly spaced straight line to the left of the scrubber, in this '
                  'order from the scrubber leftwards: a compact wheeled mobile robot with an arm, a tall humanoid '
                  'robot, an industrial robot arm on a pedestal, and at the far left a real commercial quadruped robot '
                  'dog the size of a medium dog, like the Unitree Go2 class: a smooth glossy white moulded body shell, '
                  'a rounded glossy dark blue-black visor sensor head at the front with a thin blue light, dark grey '
                  'hip and knee joint motors, slim white legs with small black rubber feet, standing on four legs. '
                  'End on a wide shot with all five robots in frame, the scrubber at the right end. Every robot stays '
                  'completely still, no people, no moving lights, steady lighting. Real machines, not CGI, not '
                  'animation. No added text, captions or new logos.'),
    # the original line-up's dark studio look, starting on the company's scrubber set into it (ref/compose.py)
    'fleet5raw': (6, 'Photoreal live-action commercial footage for a premium technology brand film, cinema camera, '
                  '16:9, real materials, one smooth continuous camera move. Start exactly on the provided image: a '
                  'grey commercial floor-scrubbing robot in a dark industrial studio. Keep this robot exactly as in '
                  'the image, same shape, colours, panels and markings. The studio is dark with deep indigo and violet '
                  'ambient light, subtle haze, a polished dark concrete floor with reflections, and a soft warm amber '
                  'light beam sweeping slowly across the robots, the same lighting throughout. The camera slowly pulls '
                  'back and trucks to the left, revealing four more real robots standing in one evenly spaced straight '
                  'line to the left of the scrubber, in this order from the scrubber leftwards: a compact wheeled '
                  'mobile robot with an arm, a tall humanoid robot, an industrial robot arm on a pedestal, and at the '
                  'far left a real commercial quadruped robot dog the size of a medium dog, like the Unitree Go2 '
                  'class: a smooth glossy white moulded body shell, a rounded glossy dark blue-black visor sensor head '
                  'at the front with a thin blue light, dark grey hip and knee joint motors, slim white legs with '
                  'small black rubber feet, standing on four legs. End on a wide shot with all five robots in frame, '
                  'the scrubber at the right end. Every robot stays completely still, no people. Real machines, not '
                  'CGI, not animation. No added text, captions or new logos.'),
}
FIRST_FRAME = {name: Path(__file__).resolve().parent / 'ref' / 'scrubber.jpg' for name in ('fleet2', 'fleet3raw', 'fleet4raw')}
FIRST_FRAME['fleet5raw'] = Path(__file__).resolve().parent / 'ref' / 'scrubber-dark.jpg'


def key():
    if path := os.environ.get('TOKENFANS_KEY_FILE'):
        return Path(path).read_text().strip()
    if value := os.environ.get('TOKENFANS_API_KEY'):
        return value.strip()
    raise SystemExit('Set TOKENFANS_KEY_FILE or TOKENFANS_API_KEY')


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def call(path, body=None, media_type='application/json'):
    secret = key()
    headers = {'Authorization': 'Bearer ' + secret, 'Accept': 'application/json'}
    if body is not None:
        headers['Content-Type'] = media_type
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
    try:
        with build_opener(NoRedirect).open(Request(BASE + path, data=body, headers=headers), timeout=60) as reply:
            return json.load(reply)
    except HTTPError as error:
        text = error.read(1500).decode(errors='replace').replace(secret, '[key]')
        text = re.sub(r'sk-tkf-[A-Za-z0-9_-]+', '[key]', text)
        raise RuntimeError(f'HTTP {error.code} at {path.split("?")[0]}: {text}') from None


def price():
    data = call('/v1/me/billing/balance').get('data') or {}
    print(json.dumps({k: v for k, v in data.items() if isinstance(v, (int, float, str))}, ensure_ascii=False))


def upload(path):
    """Uploads a picture for a shot to start from and returns the URL the gateway gives back."""
    boundary = uuid4().hex
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="reference.jpg"\r\n'
            'Content-Type: image/jpeg\r\n\r\n').encode() + path.read_bytes() + f'\r\n--{boundary}--\r\n'.encode()
    reply = call(VIDEO + '/reference-image', body, f'multipart/form-data; boundary={boundary}')
    for record in (reply, reply.get('data') or {}):
        for field in ('url', 'image_url', 'first_frame_image'):
            if isinstance(record, dict) and isinstance(value := record.get(field), str):
                return value
    raise RuntimeError(f'no picture URL in reply fields {list(reply)}')


def submit(names):
    WORK.mkdir(parents=True, exist_ok=True)
    for name in names:
        task_file = WORK / f'{name}.task.json'
        if task_file.exists():
            print(f'{name}: already submitted')
            continue
        seconds, prompt = SHOTS[name]
        request = {'model': MODEL, 'prompt': prompt, 'duration': seconds, 'ratio': '16:9',
                   'resolution': RESOLUTION, 'generate_audio': False}
        if name in FIRST_FRAME:
            request['first_frame_image'] = upload(FIRST_FRAME[name])
        reply = call(VIDEO, request)
        task = reply.get('task') or {}
        task_id = reply.get('task_id') or task.get('task_id')
        if not task_id:
            raise RuntimeError(f'{name}: no task id in reply fields {list(reply)}')
        cost = {'task_id': str(task_id), 'amount': reply.get('amount_major', task.get('amount_major')),
                'currency': reply.get('billing_currency', task.get('billing_currency'))}
        task_file.write_text(json.dumps(cost))
        print(f"{name}: submitted, cost {cost['amount']} {cost['currency']}", flush=True)


def download(url, target):
    parts = urlsplit(url)
    if parts.scheme != 'https' or not parts.hostname:
        raise RuntimeError('unexpected media URL')
    part = target.with_suffix('.part')
    # the media host is slow and drops connections: let curl retry and resume the partial file
    subprocess.run(['curl', '-sS', '--fail', '--retry', '8', '--retry-all-errors', '--retry-delay', '3',
                    '--speed-time', '60', '--speed-limit', '1000', '-C', '-', '-o', str(part), url], check=True)
    subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=width', str(part)], check=True,
                   capture_output=True)
    part.replace(target)


def fetch():
    waiting = sorted(p.name[:-10] for p in WORK.glob('*.task.json') if not (WORK / f'{p.name[:-10]}.mp4').exists())
    until = time.monotonic() + WAIT_LIMIT
    while waiting and time.monotonic() < until:
        still = []
        for name in waiting:
            task_id = json.loads((WORK / f'{name}.task.json').read_text())['task_id']
            try:
                reply = call(f'{VIDEO}/results?' + urlencode({'task_id': task_id, 'model': MODEL}))
            except (RuntimeError, OSError) as error:
                print(f'{name}: {str(error)[:160]}', flush=True)
                still.append(name)
                continue
            task = reply.get('task') or {}
            state = task.get('status') or reply.get('status') or reply.get('task_status')
            if state in FAILED:
                print(f"{name}: {state} {task.get('error_message') or reply.get('error_message') or ''}", flush=True)
                continue
            url = task.get('result_url') or reply.get('result_url') or reply.get('url')
            if not url:
                still.append(name)
                continue
            download(url, WORK / f'{name}.mp4')
            print(f'{name}: downloaded', flush=True)
        waiting = still
        if waiting:
            time.sleep(20)
    if waiting:
        raise SystemExit('still waiting: ' + ', '.join(waiting))


if __name__ == '__main__':
    action, *rest = sys.argv[1:] or ['price']
    if action == 'price':
        price()
    elif action == 'submit':
        submit(rest or list(SHOTS))
    elif action == 'fetch':
        fetch()
    else:
        raise SystemExit(__doc__)
