"""Browser acceptance fixture for issue #98: 「添加仿真机器人」 offers what the library has a robot model for.

Serves the desktop app together with the real cloud app (tests/cloud_fixture: local uvicorn, SQLite) whose
public library holds **made-up** robot models, imported with ``library_public.import_dir`` and read by the
cloud's rules parser (which leaves a readable model 「可用」 at once since this issue):

* an arm of a made-up brand, as a zip with its mesh;
* a dog imported under the short spelling ``zs`` / ``L1`` (the cloud stores it by its full name);
* an arm whose URDF has the habits MuJoCo refuses (a floating joint, an axis without a direction, a joint
  to a link that is not there, a mesh in a format the simulation cannot load, limits left out);
* a STEP file of another brand, which no simulation can use.

Usage: python3 tests/sim_library_browser_fixture.py [config.json]
"""
import json
import sys
import tempfile
import time
from pathlib import Path

import cloud_fixture
import mujoco_support as ms
from brainos.server import Application, make_handler
from test_product import Server
from test_sim_library import HABITS

from neuxmind_cloud import library_public, material_parse  # noqa: E402  (cloud_fixture put cloud/ on the path)
from neuxmind_cloud.db import Database  # noqa: E402

EMAIL = 'sim-library@example.test'
MATERIALS = (
    ('models/beam-arm.zip', ms.zip_of({'arm/arm.urdf': ms.arm_urdf()}), {'kind': 'model', 'body_type': 'manipulator', 'vendor': 'Beam Works', 'model': 'Arm-6'}),
    ('models/short-dog.zip', ms.dog_archive(), {'kind': 'model', 'body_type': 'quadruped', 'vendor': 'zs', 'model': 'L1'}),
    ('models/habits.urdf', HABITS, {'kind': 'model', 'body_type': 'manipulator', 'vendor': 'Beam Works', 'model': 'Habits-1'}),
    ('models/cad-only.stp', b'ISO-10303-21;\nHEADER;\nENDSEC;\nEND-ISO-10303-21;\n', {'kind': 'model', 'body_type': 'biped', 'vendor': 'Cad Only', 'model': 'C1'}),
)


def import_models(cloud, folder):
    (folder / 'models').mkdir(parents=True)
    rows = []
    for name, data, labels in MATERIALS:
        (folder / name).write_bytes(data)
        rows.append({'file': name, 'version': 'demo@0000001', 'description': '示例的机器人模型（编造的）', **labels})
    (folder / 'manifest.json').write_text(json.dumps({'version': 1, 'materials': rows}, ensure_ascii=False))
    db = Database(cloud.settings.database_url)
    result = library_public.import_dir(db, cloud.settings, folder)
    assert result['stored'] == len(MATERIALS) and not result['refused'], result
    clock = time.time()
    for _ in range(20):
        clock += 120
        material_parse.run_pending(db, cloud.settings, at=clock)
    return result


if __name__ == '__main__':
    config_path = sys.argv[1] if len(sys.argv) > 1 else '/tmp/neuxmind-sim-library-ui.json'
    tmp = tempfile.TemporaryDirectory()
    cloud = cloud_fixture.CloudServer(models=(), library_dir=tmp.name + '/library')
    cloud.register(EMAIL)
    import_models(cloud, Path(tmp.name) / 'public-data')
    app = Application(tmp.name + '/app')
    server = Server(make_handler(app))
    config = {'url': server.url, 'cloud': cloud.url, 'email': EMAIL, 'password': cloud_fixture.PASSWORD}
    with open(config_path, 'w') as f:
        json.dump(config, f)
    print(json.dumps(config), flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        server.close()
        app.close()
        cloud.stop()
        tmp.cleanup()
