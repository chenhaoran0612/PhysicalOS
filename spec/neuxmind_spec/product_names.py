"""The brands and models of robots, each with its full name and its other spellings (issue #98).

A device, an old record or a person may write a brand or a model in a short or foreign spelling (``zs`` /
``L2U`` for 智身科技 / 钢镚 L2-U). Everything that stores, compares or shows a brand and model uses the full
name of this table: :func:`canonical` gives it for any spelling. The cloud, the desktop backend and the
runtime share this file; the pages have the same list with pictures in ``web/robot_catalog.js``
(``ROBOT_CATALOG``), and ``tests/test_product_names.py`` fails when the two differ.

Spellings are compared without case, spaces, hyphens, underscores, dots and middle dots. A brand that is
not listed is left as written; a listed brand with a model that is not listed gets the brand's full name
and keeps the model as written.

Stdlib only.
"""
from __future__ import annotations

# (brand, other spellings, ((model, other spellings), ...)) in the order of web/robot_catalog.js.
BRANDS = (
    ('智身科技', ('智身', 'zs', 'zsibot', 'genisom', 'genisom ai'), (
        ('钢镚 L1', ('L1', 'ZSL-1')), ('钢镚 L1-W', ('L1-W', 'zsl1_w')), ('钢镚 L1 Maker', ('L1 Maker',)),
        ('钢镚 L2', ('L2',)), ('钢镚 L2-W', ('L2-W',)), ('钢镚 L2-U', ('L2U', 'L2 Ultra', 'L2W Ultra')), ('铜锤 M1', ('M1',)),
        ('铅球 SP1', ('SP1',)), ('银毅 NE01', ('NE01',)), ('破风者 RX', ('RX',)),
    )),
    ('星玑科技', ('星玑', 'xingji', 'xinji'), (
        ('CS1', ('CS-DOG1',)),
    )),
    ('Microduck', ('小鸭',), (
        ('AD-P102', ('AD-P102 二版',)),
    )),
    ('幻尔科技', ('幻尔', 'hiwonder'), (
        ('WonderDuck', ()),
    )),
    ('宇树科技', ('宇树', 'unitree', 'unitree robotics'), (
        ('Go2', ()), ('Go1', ()), ('A1', ()), ('B2', ()), ('Go2-W', ()), ('B2-W', ()), ('G1', ()), ('H1', ()),
        ('H1-2', ()), ('R1', ()), ('Z1', ()), ('R1-7A', ('R1 Robotic Arm', 'R1 机械臂')),
    )),
    ('云深处科技', ('云深处', 'deep robotics'), (
        ('绝影 Lite3', ('Lite3',)), ('绝影 X30', ('X30',)), ('山猫 M20', ('M20',)),
    )),
    ('Boston Dynamics', ('波士顿动力',), (
        ('Spot', ()),
    )),
    ('ANYbotics', (), (
        ('ANYmal C', ()), ('ANYmal D', ()),
    )),
    ('Universal Robots', ('优傲', 'ur'), (
        ('UR3e', ()), ('UR5e', ()), ('UR10e', ()), ('UR16e', ()), ('UR20', ()),
    )),
    ('Franka Robotics', ('franka', 'franka emika'), (
        ('Panda', ('Franka Emika Panda',)), ('FR3', ('Franka Research 3',)),
    )),
    ('KUKA', ('库卡',), (
        ('LBR iiwa 7 R800', ('iiwa 7',)), ('LBR iiwa 14 R820', ('iiwa 14',)), ('LBR iisy', ()), ('KR AGILUS', ()),
    )),
    ('ABB', (), (
        ('IRB 120', ()), ('IRB 1200', ()), ('GoFa CRB 15000', ('GoFa',)), ('YuMi IRB 14000', ('YuMi',)),
    )),
    ('FANUC', ('发那科',), (
        ('CRX-5iA', ()), ('CRX-10iA', ()), ('LR Mate 200iD', ()),
    )),
    ('Yaskawa', ('安川', 'motoman'), (
        ('GP7', ()), ('HC10', ()),
    )),
    ('Kinova', (), (
        ('Gen3', ()), ('Gen3 lite', ()),
    )),
    ('UFACTORY', ('ufactory xarm', '众为创造'), (
        ('xArm 6', ()), ('xArm 7', ()), ('Lite 6', ()), ('850', ()),
    )),
    ('Flexiv', ('非夕', '非夕科技'), (
        ('Rizon 4', ()), ('Rizon 4s', ()), ('Rizon 10', ()),
    )),
    ('松灵机器人', ('松灵', 'agilex', 'agilex robotics'), (
        ('PiPER', ()),
    )),
    ('方舟无限', ('arx', 'arx robotics'), (
        ('L5', ()), ('R5', ()), ('X5', ()),
    )),
    ('睿尔曼', ('realman', 'realman robotics'), (
        ('RM65-B', ('RM65',)), ('RM75-B', ('RM75',)), ('ECO65', ()),
    )),
    ('越疆', ('dobot', '越疆科技'), (
        ('CR5', ()), ('Nova 5', ()), ('MG400', ()), ('Magician E6', ()),
    )),
    ('节卡', ('jaka', '节卡机器人'), (
        ('Zu 5', ()), ('Zu 7', ()), ('Zu 12', ()), ('MiniCobo', ()),
    )),
    ('遨博', ('aubo', '遨博智能'), (
        ('i5', ()), ('i10', ()), ('i16', ()),
    )),
    ('艾利特', ('elite', 'elite robots'), (
        ('EC66', ()), ('CS66', ()), ('CS612', ()),
    )),
    ('珞石', ('rokae', '珞石机器人'), (
        ('xMate ER3', ()), ('xMate ER7', ()), ('xMate CR7', ()),
    )),
    ('大族机器人', ('大族', 'han\'s robot', 'hans robot'), (
        ('Elfin 5', ('E05',)), ('Elfin 10', ('E10',)),
    )),
    ('大象机器人', ('elephant robotics',), (
        ('myCobot 280', ()), ('myCobot 320', ()), ('mechArm 270', ()),
    )),
    ('Trossen Robotics', ('trossen', 'interbotix'), (
        ('ViperX 300 S', ('vx300s',)), ('WidowX 250 S', ('wx250s',)),
    )),
    ('LeRobot', ('the robot studio', 'robotstudio', 'hugging face'), (
        ('SO-ARM100', ('SO-100',)), ('SO-101', ()),
    )),
    ('Rethink Robotics', ('rethink',), (
        ('Sawyer', ()),
    )),
    ('加速进化', ('booster', 'booster robotics'), (
        ('T1', ()), ('K1', ()),
    )),
    ('傅利叶', ('fourier', 'fourier intelligence'), (
        ('N1', ()), ('GR-1', ()), ('GR-2', ()),
    )),
    ('智元机器人', ('智元', 'agibot'), (
        ('A3', ()), ('远征 A2', ('A2',)), ('灵犀 X2', ('X2',)), ('精灵 G1', ()),
    )),
    ('优必选', ('ubtech', 'ubtech robotics'), (
        ('Walker S1', ()), ('Walker S2', ()), ('天工行者', ('Tiangong Walker',)),
    )),
    ('众擎机器人', ('众擎', 'engineai'), (
        ('SE01', ()), ('PM01', ()),
    )),
    ('银河通用', ('galbot',), (
        ('Galbot G1', ()),
    )),
    ('乐聚机器人', ('乐聚', 'leju', 'leju robotics'), (
        ('夸父 KUAVO', ('KUAVO', '夸父')),
    )),
    ('星动纪元', ('robotera',), (
        ('星动 L7', ('L7',)), ('星动 STAR1', ('STAR1',)),
    )),
    ('Tesla', ('特斯拉',), (
        ('Optimus', ()),
    )),
    ('Figure', ('figure ai',), (
        ('Figure 02', ()), ('Figure 03', ()),
    )),
    ('Apptronik', (), (
        ('Apollo', ()),
    )),
    ('Agility Robotics', ('agility',), (
        ('Digit', ()),
    )),
    ('1X', ('1x technologies',), (
        ('NEO', ()),
    )),
    ('PNDbotics', ('pnd',), (
        ('Adam Lite', ()),
    )),
    ('PAL Robotics', ('pal',), (
        ('TALOS', ()),
    )),
    ('ROBOTIS', (), (
        ('OP3', ()),
    )),
    ('neuxmind-sim', (), (
        ('sim-quadruped', ()), ('sim-arm-6dof', ()),
    )),
)

_DROPPED = frozenset(" \t\r\n\f\v 　-_.·")


def fold(text) -> str:
    """What two spellings are compared by."""
    return "".join(ch for ch in str(text).casefold() if ch not in _DROPPED)


def _build():
    vendors, models, spelled = {}, {}, {}
    for brand, aliases, listed in BRANDS:
        spelled[brand] = (brand, *aliases)
        for name in spelled[brand]:
            vendors.setdefault(fold(name), brand)
        of_brand = models.setdefault(brand, {})
        for model, others in listed:
            for name in (model, *others):
                of_brand.setdefault(fold(name), model)
    return vendors, models, spelled


_VENDORS, _MODELS, _SPELLED = _build()


def brand(vendor) -> str | None:
    """The full name of a listed brand in any spelling, else ``None``."""
    return _VENDORS.get(fold(vendor)) if isinstance(vendor, str) else None


def canonical(vendor, model):
    """``(vendor, model)`` by their full names; what is not listed comes back as written."""
    known = brand(vendor)
    if known is None:
        return vendor, model
    return known, (_MODELS[known].get(fold(model), model) if isinstance(model, str) else model)


def canonical_product(product):
    """A copy of ``{'vendor', 'model', ...}`` with the full names (other keys kept); anything else unchanged."""
    if not isinstance(product, dict) or not isinstance(product.get("vendor"), str) or not isinstance(product.get("model"), str):
        return product
    vendor, model = canonical(product["vendor"], product["model"])
    if vendor == product["vendor"] and model == product["model"]:
        return product
    return {**product, "vendor": vendor, "model": model}


def spellings(vendor) -> list[str]:
    """Every spelling of the brand ``vendor`` (full name first), lower-cased, for matching stored rows; a brand
    that is not listed has only its own."""
    known = brand(vendor)
    names = _SPELLED[known] if known else ((vendor,) if isinstance(vendor, str) else ())
    return list(dict.fromkeys(name.lower() for name in (*names, *([vendor] if isinstance(vendor, str) else []))))


def model_spellings(vendor, model) -> list[str]:
    """Every spelling of ``model`` of the brand ``vendor`` (full name first), lower-cased; as written when not listed."""
    known = brand(vendor)
    names = [model] if isinstance(model, str) else []
    if known and isinstance(model, str):
        full = _MODELS[known].get(fold(model))
        if full is not None:
            others = next(o for b, _a, listed in BRANDS if b == known for m, o in listed if m == full)
            names = [full, *others, model]
    return list(dict.fromkeys(name.lower() for name in names))


def table() -> dict:
    """The table for the pages (``state.product_aliases``): folded spelling → full name."""
    return {"vendors": dict(_VENDORS), "models": {vendor: dict(found) for vendor, found in _MODELS.items()}}
