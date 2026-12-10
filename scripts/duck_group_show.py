#!/usr/bin/env python3
"""Issue #106: the group show of WonderDucks from a terminal (docs/WONDERDUCK_GROUP_SHOW.md).

    python scripts/duck_group_show.py sheet [--count 9] [--solo basic] [--out docs/WONDERDUCK_SHOW.md]
    python scripts/duck_group_show.py ducks --url http://127.0.0.1:8788 --email you@example.com
    python scripts/duck_group_show.py run   --url http://127.0.0.1:8788 --email you@example.com [--count 9]
                                            [--robots id,id,...] [--sim-only] [--solo basic]

``sheet`` needs nothing running. ``ducks`` and ``run`` talk to the application that is already open on this
computer, as the account that signs in here (the password is asked for, never taken from the command
line). ``run`` lists which duck gets which number, asks for the confirmations a single run asks for, starts
the show, prints every cue as it happens, and stops every duck on Ctrl-C.
"""
import argparse
import getpass
import json
import os
import sys
import time
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from brainos import duck_group_score, duck_group_sheet  # noqa: E402

DONE = ('finished', 'stopped')
PASSWORD_ENV = 'DUCK_SHOW_APP_PASSWORD'
MARKS = {'succeeded': '做完', 'failed': '没做完', 'skipped': '跳过'}


class App:
    """The application's HTTP API, signed in."""

    def __init__(self, url, email, password):
        self.url = url.rstrip('/')
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
        self.call('login', {'email': email, 'password': password, 'remember': False})

    def call(self, route, payload):
        request = urllib.request.Request(f'{self.url}/api/{route}', data=json.dumps(payload).encode(),
                                         headers={'Content-Type': 'application/json'})
        try:
            with self.opener.open(request, timeout=60) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as error:
            try:
                message = json.loads(error.read()).get('error') or str(error)
            except ValueError:
                message = str(error)
            raise SystemExit(f'应用拒绝了这个请求：{message}') from None
        except urllib.error.URLError as error:
            raise SystemExit(f'连不上应用（{self.url}）：{error.reason}') from None


def sign_in(args):
    # An unattended rehearsal may hand the password over in the environment; a person is asked.
    password = os.environ.get(PASSWORD_ENV) or getpass.getpass(f'{args.email} 在应用里的密码：')
    return App(args.url, args.email, password)


def chosen(plan, args):
    """The ducks of this show, in the order of their numbers."""
    by_id = {duck['id']: duck for duck in plan['ducks']}
    if args.robots:
        wanted = [robot_id.strip() for robot_id in args.robots.split(',') if robot_id.strip()]
        unknown = [robot_id for robot_id in wanted if robot_id not in by_id]
        if unknown:
            raise SystemExit('账号里没有这些 WonderDuck：' + '、'.join(unknown))
        return [by_id[robot_id] for robot_id in wanted]
    ready = [duck for duck in plan['ducks'] if duck['connected'] and (duck['simulated'] or not args.sim_only)]
    count = args.count or min(len(ready), duck_group_score.DEFAULT_ROBOTS)
    if len(ready) < count or count < duck_group_score.MIN_ROBOTS:
        raise SystemExit(f'能上场的 WonderDuck 只有 {len(ready)} 台，演出要 {max(count, duck_group_score.MIN_ROBOTS)} 台')
    return ready[:count]


def describe(duck):
    return f'{duck["name"] or duck["id"]}（{"仿真" if duck["simulated"] else "真机"}{"" if duck["connected"] else "，没有接入"}）'


def follow(app, show):
    """Print each cue once it is sent and once it has ended, until the show is over."""
    told = {}
    while True:
        show = app.call('duck/group/status', {})['show']
        for cue in show['cues']:
            if told.get(cue['id']) == cue['status'] or cue['status'] == 'pending':
                continue
            told[cue['id']] = cue['status']
            who, action = duck_group_score.label(cue['robot']), duck_group_score.ACTIONS[cue['action']][0]
            if cue['status'] in ('sent', 'running'):
                if cue['status'] == 'running':
                    print(f'{duck_group_score.clock(cue["at_s"])}  {who} {action}' + (f'（晚 {cue["late_s"]:.1f} 秒）' if cue.get('late_s', 0) >= 1 else ''))
            else:
                print(f'      {who} {action}：{MARKS.get(cue["status"], cue["status"])}' + (f'，{cue["error"]}' if cue.get('error') else ''))
        if show['state'] in DONE:
            return show
        time.sleep(0.5)


def report(show):
    summary = show['summary']
    print(f'\n{"演完了" if show["state"] == "finished" else "演出被停止：" + show["stop_reason"]}。'
          f'做完 {summary["succeeded"]} 条，没做完 {summary["failed"]} 条，跳过 {summary["skipped"]} 条；'
          f'最后一个动作结束在 {duck_group_score.clock(summary["last_ended_s"])}，最晚的一条口令晚了 {summary["latest_s"]:.1f} 秒。')
    for duck in show['ducks']:
        if duck['state'] == 'out':
            print(f'  {duck["label"]} 号中途退出：{duck["reason"]}')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    sheet = commands.add_parser('sheet', help='写出排练单')
    sheet.add_argument('--count', type=int, default=duck_group_score.DEFAULT_ROBOTS)
    sheet.add_argument('--solo', choices=duck_group_score.SOLOS, default='trained')
    sheet.add_argument('--out')
    for name, words in (('ducks', '列出账号里的 WonderDuck'), ('run', '开始一场群体演出')):
        one = commands.add_parser(name, help=words)
        one.add_argument('--url', default='http://127.0.0.1:8788')
        one.add_argument('--email', required=True)
        if name == 'run':
            one.add_argument('--count', type=int)
            one.add_argument('--robots', help='按 01、02…… 的顺序给出机器人编号，用逗号分开')
            one.add_argument('--sim-only', action='store_true', help='只用仿真小鸭')
            one.add_argument('--solo', choices=duck_group_score.SOLOS, default='trained')
    args = parser.parse_args(argv)

    if args.command == 'sheet':
        try:
            text = duck_group_sheet.markdown(duck_group_score.build(args.count, args.solo))
        except ValueError as error:
            raise SystemExit(str(error)) from None
        if args.out:
            Path(args.out).write_text(text, encoding='utf-8')
            print(f'排练单写到了 {args.out}')
        else:
            print(text)
        return 0

    app = sign_in(args)
    plan = app.call('duck/group/plan', {})
    if args.command == 'ducks':
        print(f'账号里有 {len(plan["ducks"])} 台 WonderDuck，{plan["ready"]} 台已接入：')
        for duck in plan['ducks']:
            print(f'  {duck["id"]}  {describe(duck)}')
        return 0

    ducks = chosen(plan, args)
    print(f'《{plan["score"]["title"]}》，{len(ducks)} 台：')
    for number, duck in enumerate(ducks):
        print(f'  {duck_group_score.label(number)}  {describe(duck)}  {duck["id"]}')
    real = [duck for duck in ducks if not duck['simulated']]
    payload = {'robot_ids': [duck['id'] for duck in ducks], 'solo': args.solo}
    if input('每一台都会运动。输入 yes 授权：').strip() != 'yes':
        raise SystemExit('没有授权，演出没有开始')
    payload['hardware_authorized'] = True
    if real:
        if input(f'其中 {len(real)} 台是真机。现场有人看着每一台、场地里没有人和障碍物、急停够得着？输入 yes 确认：').strip() != 'yes':
            raise SystemExit('没有确认现场，演出没有开始')
        payload['onsite_confirmed'] = True
    show = app.call('duck/group/start', payload)['show']
    print(f'开始。5 秒后第一条口令；按 Ctrl-C 让所有小鸭停下。演出编号 {show["id"]}\n')
    try:
        show = follow(app, show)
    except KeyboardInterrupt:
        print('\n正在让所有小鸭停下……')
        app.call('duck/group/stop', {'reason': '在终端按了 Ctrl-C'})
        show = follow(app, show)
    report(show)
    return 0 if show['state'] == 'finished' and not show['summary']['out'] else 1


if __name__ == '__main__':
    sys.exit(main())
