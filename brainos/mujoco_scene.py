"""The description of a simulation environment (issue #51, docs/MUJOCO_SIM.md).

A scene is a small JSON document, ``neuxmind.mujoco-scene.v1``: the floor, where the robot starts,
simple objects (boxes, spheres, cylinders, capsules; fixed or movable) and named places. The engineering
agent writes it from an application's description; a person looks at the result and confirms it; the
simulation builds the MuJoCo model from it together with the robot's URDF (``mujoco_build.py``).

The agent never writes MuJoCo XML: XML could name files, plugins and includes. This module is the only
reader of what the agent wrote, and it accepts nothing but the fields below, each bounded. It imports
neither MuJoCo nor numpy, so the console itself can check a scene.
"""
import json
import math
import re

from . import sim_assets          # issue #96: the catalogue of real assets (standard library only)

SCHEMA = 'neuxmind.mujoco-scene.v1'
# Issue #96 (docs/SIM_REALISM.md): v2 is v1 plus assets from the catalogue — a ``sky``, a ``surface`` for the floor
# and for any object, and ``props`` (3D models). A v1 scene is still read, and comes back as it was.
SCHEMA_V2 = 'neuxmind.mujoco-scene.v2'
SCHEMAS = (SCHEMA, SCHEMA_V2)
MAX_PROPS = 150
MAX_PROP_KINDS = 40               # different models in one scene: each is a download and a compile
MAX_SURFACES = 12
MIN_SCALE, MAX_SCALE = 0.2, 5.0
MAX_BYTES = 256 * 1024
MAX_OBJECTS = 200
MAX_PLACES = 50
MAX_FLOOR = 50.0            # half extent, metres
MAX_COORD = 50.0
MAX_HEIGHT = 10.0
MAX_SIZE = 2 * MAX_FLOOR    # issue #96 (was 20): a wall may run the whole length of the largest floor; a real agent's 32 m wall failed a build
MIN_SIZE = 0.005
MAX_MASS = 500.0
SHAPES = {'box': 3, 'sphere': 1, 'cylinder': 2, 'capsule': 2}     # how many numbers ``size`` holds
SHAPE_SIZES = {'box': '长、宽、高', 'sphere': '半径', 'cylinder': '半径、高', 'capsule': '半径、圆柱段高'}
SHAPE_NAMES = {'box': '方块', 'sphere': '球', 'cylinder': '圆柱', 'capsule': '胶囊'}
NAME = re.compile(r'[0-9A-Za-z_\-一-鿿][0-9A-Za-z_\- 一-鿿]{0,39}')
COLOR = re.compile(r'#[0-9a-fA-F]{6}')
DEFAULT_COLOR = '#8a8f98'
EMPTY = {'schema': SCHEMA, 'summary': '空场地：只有地面和机器人。', 'floor': {'size': [5.0, 5.0]},
         'robot': {'x': 0.0, 'y': 0.0, 'yaw': 0.0}, 'objects': [], 'places': []}

# Issue #96: 「空场地」 once assets can be fetched — the same floor and robot under a real sky, on real concrete.
DRESSED_EMPTY = {'schema': SCHEMA_V2, 'summary': EMPTY['summary'], 'sky': 'kloofendal_48d_partly_cloudy_puresky',
                 'floor': {'size': [5.0, 5.0], 'surface': 'concrete_floor_worn_001'}, 'robot': dict(EMPTY['robot']), 'objects': [], 'props': [], 'places': []}
START_CLEARANCE = 0.45            # metres around the robot's start that a prop may not stand in


class SceneError(ValueError):
    """The scene cannot be used; the message says which field and why, in words for the page."""


def _number(value, what, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise SceneError(f'{what}须为数字')
    if not low <= value <= high:
        raise SceneError(f'{what}须在 {low:g} 到 {high:g} 之间（现在是 {value:g}）')
    return float(value)


def _numbers(value, what, count, low, high):
    if not isinstance(value, list) or len(value) != count:
        raise SceneError(f'{what}须为 {count} 个数字')
    return [_number(v, what, low, high) for v in value]


def _name(value, what):
    if not isinstance(value, str) or not NAME.fullmatch(value.strip()):
        raise SceneError(f'{what}须为 1–40 个字的名称（字母、数字、汉字、空格、下划线、连字符）')
    return value.strip()


def _only(source, allowed, what):
    if not isinstance(source, dict):
        raise SceneError(f'{what}须为对象')
    extra = sorted(set(source) - set(allowed))
    if extra:
        raise SceneError(f'{what}里有不认识的字段：{"、".join(str(k)[:40] for k in extra[:5])}')
    return source


def _asset(kind, value, what, notes):
    """An asset id of the catalogue, or ``None`` when ``value`` names none. With ``notes`` (a list: what an agent
    wrote is being read) an unknown id is left out and written down there; without, it is an error."""
    if value is None:
        return None
    if sim_assets.known(kind, value):
        return value
    shown = str(value)[:60]
    if notes is None:
        raise SceneError(f'{what}：素材目录里没有{sim_assets.KIND_NAMES[kind]}「{shown}」')
    notes.append(f'{what}：素材目录里没有{sim_assets.KIND_NAMES[kind]}「{shown}」，没有使用')
    return None


def _prop(raw, index, taken, notes):
    what = f'第 {index + 1} 个模型'
    raw = _only(raw, ('name', 'asset', 'pos', 'yaw', 'movable', 'mass', 'scale'), what)
    name = _name(raw.get('name'), what + '的名称')
    if name in taken:
        raise SceneError(f'名称重复：{name}')
    if raw.get('asset') is None:
        raise SceneError(f'{name} 没有写用哪个模型（asset）')
    pos = raw.get('pos')
    if not isinstance(pos, list) or len(pos) not in (2, 3):
        raise SceneError(f'{name} 的位置须为 2 或 3 个数字（x、y，可选 z：底面离地面的高度，米）')
    pos = [_number(pos[0], f'{name} 的 x', -MAX_COORD, MAX_COORD), _number(pos[1], f'{name} 的 y', -MAX_COORD, MAX_COORD),
           _number(pos[2], f'{name} 的 z', 0.0, MAX_HEIGHT) if len(pos) == 3 else 0.0]
    movable = raw.get('movable', False)
    if not isinstance(movable, bool):
        raise SceneError(f'{name} 的 movable 须为 true 或 false')
    item = {'name': name, 'asset': None, 'pos': pos,
            'yaw': _number(raw.get('yaw', 0.0), f'{name} 的朝向（弧度）', -math.tau, math.tau),
            'scale': round(_number(raw.get('scale', 1.0), f'{name} 的缩放', MIN_SCALE, MAX_SCALE) * 20) / 20.0,      # steps of 0.05: each scale of a model is compiled
            'movable': movable}
    if movable:
        item['mass'] = _number(raw.get('mass', 2.0), f'{name} 的质量（千克）', 0.001, MAX_MASS)
    elif 'mass' in raw:
        raise SceneError(f'{name} 是固定的模型，不需要质量')
    item['asset'] = _asset('props', raw.get('asset'), name, notes)       # last: every other field was checked whatever the model
    return item if item['asset'] else None


def _object(raw, index, taken, notes=None):
    what = f'第 {index + 1} 个物体'
    raw = _only(raw, ('name', 'shape', 'size', 'pos', 'yaw', 'color', 'movable', 'mass', 'surface'), what)
    name = _name(raw.get('name'), what + '的名称')
    if name in taken:
        raise SceneError(f'物体名称重复：{name}')
    shape = raw.get('shape')
    if shape not in SHAPES:
        raise SceneError(f'{what}（{name}）的形状须为 {" / ".join(SHAPES)} 之一')
    size = _numbers(raw.get('size'), f'{name} 的尺寸（{SHAPE_SIZES[shape]}，米）', SHAPES[shape], MIN_SIZE, MAX_SIZE)
    pos = raw.get('pos')
    if not isinstance(pos, list) or len(pos) != 3:
        raise SceneError(f'{name} 的位置须为 3 个数字（x、y、z，米；z 是物体中心离地面的高度）')
    pos = [_number(pos[0], f'{name} 的 x', -MAX_COORD, MAX_COORD), _number(pos[1], f'{name} 的 y', -MAX_COORD, MAX_COORD),
           _number(pos[2], f'{name} 的 z', 0.0, MAX_HEIGHT)]
    color = raw.get('color', DEFAULT_COLOR)
    if not isinstance(color, str) or not COLOR.fullmatch(color):
        raise SceneError(f'{name} 的颜色须为 #rrggbb')
    movable = raw.get('movable', False)
    if not isinstance(movable, bool):
        raise SceneError(f'{name} 的 movable 须为 true 或 false')
    item = {'name': name, 'shape': shape, 'size': size, 'pos': pos,
            'yaw': _number(raw.get('yaw', 0.0), f'{name} 的朝向（弧度）', -math.tau, math.tau),
            'color': color.lower(), 'movable': movable}
    if movable:
        item['mass'] = _number(raw.get('mass', 1.0), f'{name} 的质量（千克）', 0.001, MAX_MASS)
    elif 'mass' in raw:
        raise SceneError(f'{name} 是固定的物体，不需要质量')
    surface = _asset('surfaces', raw.get('surface'), name, notes)
    if surface:
        item['surface'] = surface
    return item


def validate(raw, notes=None):
    """The scene with every field checked and defaults filled in. Raises :class:`SceneError`.

    ``notes`` (issue #96): a list when the text is what an engineering agent just wrote. An asset id the catalogue
    does not have is then left out (the object keeps its colour, the model is not placed) and said in ``notes``,
    instead of refusing half an hour of work for one misspelt name. A stored scene is read without it."""
    raw = _only(raw, ('schema', 'summary', 'floor', 'robot', 'objects', 'places', 'sky', 'props'), '环境描述')
    if raw.get('schema') not in SCHEMAS:
        raise SceneError(f'schema 须为 {SCHEMA_V2}')
    second = raw['schema'] == SCHEMA_V2
    if not second and ('sky' in raw or 'props' in raw):
        raise SceneError(f'sky 和 props 只有 {SCHEMA_V2} 才有')
    summary = raw.get('summary', '')
    if not isinstance(summary, str) or len(summary) > 500 or any(ord(ch) < 32 and ch not in '\n\t' for ch in summary):
        raise SceneError('summary 须为不超过 500 个字的说明')
    floor = _only(raw.get('floor', EMPTY['floor']), ('size', 'surface') if second else ('size',), '地面')
    robot = _only(raw.get('robot', EMPTY['robot']), ('x', 'y', 'yaw'), '机器人起点')
    objects = raw.get('objects', [])
    if not isinstance(objects, list) or len(objects) > MAX_OBJECTS:
        raise SceneError(f'objects 须为不超过 {MAX_OBJECTS} 个物体的列表')
    cleaned, taken = [], set()
    for index, item in enumerate(objects):
        if not second and isinstance(item, dict) and 'surface' in item:
            raise SceneError(f'第 {index + 1} 个物体的 surface 只有 {SCHEMA_V2} 才有')
        cleaned.append(_object(item, index, taken, notes))
        taken.add(cleaned[-1]['name'])
    props = raw.get('props', [])
    if not isinstance(props, list) or len(props) > MAX_PROPS:
        raise SceneError(f'props 须为不超过 {MAX_PROPS} 个模型的列表')
    placed = []
    for index, item in enumerate(props):
        prop = _prop(item, index, taken, notes)
        if prop is None:
            continue
        kinds = {p['asset'] for p in placed}
        if prop['asset'] not in kinds and len(kinds) >= MAX_PROP_KINDS:
            if notes is None:
                raise SceneError(f'一个环境里最多用 {MAX_PROP_KINDS} 种不同的模型')
            notes.append(f'{prop["name"]}：已经用了 {MAX_PROP_KINDS} 种不同的模型，没有再加')
            continue
        placed.append(prop)
        taken.add(prop['name'])
    surfaces = {o['surface'] for o in cleaned if o.get('surface')}
    floor_surface = _asset('surfaces', floor.get('surface'), '地面', notes)
    if len(surfaces | ({floor_surface} if floor_surface else set())) > MAX_SURFACES:
        raise SceneError(f'一个环境里最多用 {MAX_SURFACES} 种不同的材质')
    sky = _asset('skies', raw.get('sky'), '天空', notes)
    places = raw.get('places', [])
    if not isinstance(places, list) or len(places) > MAX_PLACES:
        raise SceneError(f'places 须为不超过 {MAX_PLACES} 个地点的列表')
    named, seen = [], set()
    for index, place in enumerate(places):
        place = _only(place, ('name', 'x', 'y'), f'第 {index + 1} 个地点')
        name = _name(place.get('name'), f'第 {index + 1} 个地点的名称')
        if name in seen:
            raise SceneError(f'地点名称重复：{name}')
        seen.add(name)
        named.append({'name': name, 'x': _number(place.get('x'), f'{name} 的 x', -MAX_COORD, MAX_COORD),
                      'y': _number(place.get('y'), f'{name} 的 y', -MAX_COORD, MAX_COORD)})
    return {'schema': raw['schema'], 'summary': summary.strip(),
            **({'sky': sky} if sky else {}),
            'floor': {'size': _numbers(floor.get('size', EMPTY['floor']['size']), '地面的半长和半宽（米）', 2, 0.5, MAX_FLOOR),
                      **({'surface': floor_surface} if floor_surface else {})},
            'robot': {'x': _number(robot.get('x', 0.0), '机器人起点的 x', -MAX_COORD, MAX_COORD),
                      'y': _number(robot.get('y', 0.0), '机器人起点的 y', -MAX_COORD, MAX_COORD),
                      'yaw': _number(robot.get('yaw', 0.0), '机器人起点的朝向（弧度）', -math.tau, math.tau)},
            'objects': cleaned, **({'props': placed} if second else {}), 'places': named}


def parse(text, notes=None):
    """Validate the JSON text of a scene (what the agent wrote, or what is read back from disk)."""
    if isinstance(text, bytes):
        if len(text) > MAX_BYTES:
            raise SceneError(f'环境描述超过 {MAX_BYTES // 1024} KB')
        try:
            text = text.decode('utf-8')
        except UnicodeDecodeError:
            raise SceneError('环境描述不是 UTF-8 文本') from None
    if not isinstance(text, str) or len(text) > MAX_BYTES:
        raise SceneError(f'环境描述超过 {MAX_BYTES // 1024} KB')
    try:
        raw = json.loads(text)
    except (ValueError, RecursionError):
        raise SceneError('环境描述不是合法的 JSON') from None
    return validate(raw, notes)


def describe(scene):
    """One line per thing, for a person who is about to confirm the scene."""
    def named(kind, asset_id):
        return (sim_assets.get(kind, asset_id) or {}).get('name') or asset_id
    ground = f'（{named("surfaces", scene["floor"]["surface"])}）' if scene['floor'].get('surface') else ''
    lines = [f'地面 {scene["floor"]["size"][0] * 2:g} × {scene["floor"]["size"][1] * 2:g} 米{ground}；'
             f'机器人从 ({scene["robot"]["x"]:g}, {scene["robot"]["y"]:g}) 出发']
    if scene.get('sky'):
        lines.append(f'天空和光照：{named("skies", scene["sky"])}')
    for item in scene['objects']:
        size = ' × '.join(f'{v:g}' for v in item['size'])
        kind = '可移动' + (f'，{item["mass"]:g} kg' if item.get('mass') else '') if item['movable'] else '固定'
        made_of = f'，{named("surfaces", item["surface"])}' if item.get('surface') else ''
        lines.append(f'{item["name"]}：{SHAPE_NAMES[item["shape"]]} {size} 米{made_of}，位于 ({item["pos"][0]:g}, {item["pos"][1]:g}, {item["pos"][2]:g})，{kind}')
    for item in scene.get('props', []):
        kind = '可移动' + (f'，{item["mass"]:g} kg' if item.get('mass') else '') if item['movable'] else '固定'
        lines.append(f'{item["name"]}：模型 {named("props", item["asset"])}，位于 ({item["pos"][0]:g}, {item["pos"][1]:g})，{kind}')
    for place in scene['places']:
        lines.append(f'地点 {place["name"]}：({place["x"]:g}, {place["y"]:g})')
    return lines


def clear_start(scene, notes):
    """Issue #96: the scene without the props an agent put on top of the robot's start (each said in ``notes``):
    the robot would start inside them and be stuck, and one misplaced crate is not worth refusing the scene for."""
    x, y = scene['robot']['x'], scene['robot']['y']
    kept = []
    for prop in scene.get('props', []):
        width, depth, _height = (sim_assets.get('props', prop['asset']) or {'size': [0.3, 0.3, 0.3]})['size']
        dx, dy = x - prop['pos'][0], y - prop['pos'][1]           # the start seen from the prop, in the prop's own turned frame
        along = dx * math.cos(prop['yaw']) + dy * math.sin(prop['yaw'])
        across = -dx * math.sin(prop['yaw']) + dy * math.cos(prop['yaw'])
        inside = (abs(along) < width * prop['scale'] / 2.0 + START_CLEARANCE and abs(across) < depth * prop['scale'] / 2.0 + START_CLEARANCE)
        if prop['pos'][2] < 0.5 and inside:
            notes.append(f'{prop["name"]} 摆在了机器人的起点上，没有放进环境')
        else:
            kept.append(prop)
    return {**scene, 'props': kept} if 'props' in scene else scene


EXAMPLE = {
    'schema': SCHEMA_V2, 'summary': '例子（只示意写法，素材编号以 ASSETS 里的表为准）：仓库的一角，机器人从起点走到卷帘门口，途中绕开纸箱。',
    'sky': 'kloofendal_48d_partly_cloudy_puresky',
    'floor': {'size': [6, 6], 'surface': 'concrete_floor_worn_001'}, 'robot': {'x': 0, 'y': 0, 'yaw': 0},
    'objects': [{'name': '后墙', 'shape': 'box', 'size': [12, 0.2, 3.0], 'pos': [0, 6.0, 1.5], 'surface': 'red_brick_03'},
                {'name': '装卸平台', 'shape': 'box', 'size': [4, 2, 0.15], 'pos': [3.0, 4.5, 0.075], 'surface': 'concrete_floor_worn_001'}],
    'props': [{'name': '油桶1', 'asset': 'Barrel_01', 'pos': [-2.0, 5.4], 'yaw': 0.3},
              {'name': '油桶2', 'asset': 'Barrel_01', 'pos': [-1.3, 5.5], 'yaw': 1.9},
              {'name': '纸箱', 'asset': 'cardboard_box_01', 'pos': [1.5, 0.3], 'yaw': 0.5, 'movable': True, 'mass': 2.0}],
    'places': [{'name': '卷帘门口', 'x': 3.0, 'y': 3.0}]}
