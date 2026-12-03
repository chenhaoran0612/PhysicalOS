"""Browser fixture: the console plus a "robot" SSH protocol fixture that lets one key in.

    python tests/ssh_key_file_browser_fixture.py [info.json]

Writes the console URL, the SSH port and a private key made up for this run to the JSON file and serves
until interrupted. The key opens nothing but the fixture, and nothing here reaches a real machine.
"""
import io
import json
import secrets
import sys
import tempfile
import time

import paramiko

from brainos import hardware_scan
from brainos.server import Application, make_handler
from ssh_fixture import SSHFixture
from test_product import Server
from hardware_fixture import jetson

if __name__ == '__main__':
    tmp = tempfile.TemporaryDirectory()
    app = Application(tmp.name)
    api = Server(make_handler(app))
    key, text = paramiko.ECDSAKey.generate(), io.StringIO()
    key.write_private_key(text)
    target = SSHFixture(username='robot', password=secrets.token_hex(8), authorized_keys=[key],
                        command_outputs={hardware_scan.SCAN_EXEC: jetson().encode()})
    info = {'url': api.url, 'target_port': target.port, 'target_user': 'robot', 'private_key': text.getvalue(),
            'public_key': f'{key.get_name()} {key.get_base64()} fixture'}
    with open(sys.argv[1] if len(sys.argv) > 1 else '/tmp/neuxmind-ssh-key-file-ui.json', 'w') as f:
        json.dump(info, f)
    print(api.url, flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        api.close(); app.close(); target.close(); tmp.cleanup()
