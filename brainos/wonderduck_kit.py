"""The WonderDuck's skill models (issue #101, docs/WONDERDUCK_SKILLS.md).

A second duck with trained skill models, next to the Microduck (brainos/duck_kit.py). This module is that
kit's *product*: the names ``DuckKit`` reads through ``self.p`` (which robot, which packages with which
checksums, how each was accepted). ``DuckKit(platform, product=wonderduck_kit)`` is the WonderDuck's kit;
everything it does (unpacking and checking a package, adding and starting a simulated robot, running a
show, the records of training and acceptance) is the same code as the Microduck's.

What is different about this robot:

* a show is ONE ONNX skill, the file the real robot's own program loads (61 inputs, 14 joint targets, 50
  times a second; it ends itself, then the robot's standing policy takes over). Its package says so in
  ``show.json``; ``brainos/duck_engine.py`` then runs the package's own runner (the show's judge, the
  vendor's fitted servo model and standing policy) instead of reading PyTorch weights;
* the packages are a folder of their own inside the kit (``<kit>/wonderduck/``); the physics engine
  (MuJoCo and onnxruntime, the versions the skills were accepted on) is the one the Microduck's packages use;
* it was trained on a GPU server (mjlab + PPO, 4096 robots at once), not on this computer: there is no
  dashboard to ask, the training records come with the kit;
* a simulated WonderDuck is told from a simulated Microduck by its adapter name (the same body, see
  ``brainos.duck_body.wonderduck``), and its skills are called ``wonderduck.<show>``: both ducks have shows
  called ``penalty``, ``water`` and so on.
"""
from .duck_kit import DELIVERED

PROFILE_ID = 'hiwonder-wonderduck'
VENDOR, MODEL = '幻尔科技', 'WonderDuck'
ADAPTER = 'brainos.duck_body:wonderduck'
SIM_KIND = 'mujoco'
START_TIMEOUT_S = 90                   # the first start compiles the scene (117 meshes) and loads two policies
ENGINE = {'mujoco': '3.10.0', 'onnxruntime': '1.20.1'}      # the Microduck kit's engine: the same versions
KIT_SUBDIR = 'wonderduck'              # its packages inside the kit folder
HUB, SKILL_PREFIX = 'wduck', 'wonderduck.'
SHOWTIME = 'wonderduck-robotd-skill-v1'
HOME_SEEDS = (1_700_003_000, 10)       # the fixed group: the same ten seeds as the Microduck's
RECORDINGS = None                      # one replay per package; no bundle of per-episode recordings
REMOVED = ()
TRAINED_ON = 'NVIDIA A100 · mjlab + PPO'


def dashboard_url():
    """Nothing on this computer trains the WonderDuck: the records are the kit's."""
    return ''


def _show(**fields):
    return {'status': DELIVERED, 'hub': HUB, 'kit': PROFILE_ID, 'vendor': VENDOR, 'model': MODEL, 'skill_prefix': SKILL_PREFIX, **fields}


# The skill models. As in ``duck_kit.SHOWS``; ``origin.round`` is the number of the training run and
# ``origin.update`` the iteration of the checkpoint the skill was exported from. ``acceptance``: passes on the
# fixed group and on the model's own pre-registered independent group; the sweep over delay, supply voltage
# and floor friction is in each package's records. Checksums are pinned on purpose: a package that changed
# is not used.
# ``sweep``: passes over the same seeds with the control delay, the supply voltage and the floor friction changed.
# ``skill_sha256``: the ONNX file inside the package, the one loaded on the real robot.
SHOWS = (
    _show(id='penalty', title='假动作点球',
          summary='后退两步，歪头瞄球，向左虚晃，接近并用右脚触球，球向前滚动，转向观众，向左庆祝，向右庆祝，踢后收稳，向两侧观众致意与谢幕。约 18 秒。',
          package='WonderDuck-penalty-r17-i8750.zip',
          sha256='90d64c747bae03400d0cf4713e6fe2aa26baa00d6ddcba4d1018344b55f318f3',
          origin={'round': 17, 'update': 8750, 'device': 'NVIDIA A100'},
          acceptance={'fixed': [10, 10], 'independent': [10, 10]}, sweep=[70, 70],
          independent_from=1301718015, independent_seeds=[1301718015, 1453695615, 1811663730, 2121605319, 2138930446, 2691265714, 2800050060, 3400051634, 3505560065, 3841464201],
          seconds=[17.9, 17.9], skill_sha256='e1b23c9e6d683cad0aa6062a9050a3454f79e46b0202d123f4f1d00d9e24ad32'),
    _show(id='water', title='单脚探水',
          summary='走到岸线，向左察水，转头看右岸，低头看水边，单脚悬起，探头近水面，缩头，保持单脚，悬脚抖水，落脚回稳。约 16 秒。',
          package='WonderDuck-water-r26-i17500.zip',
          sha256='d99d421b69dae5b5288b1bc0ec4245f452c3b56d931d139a3206837be8e7e24f',
          origin={'round': 26, 'update': 17500, 'device': 'NVIDIA A100'},
          acceptance={'fixed': [10, 10], 'independent': [10, 10]}, sweep=[140, 140],
          independent_from=174046639, independent_seeds=[174046639, 267099076, 832583291, 1596837179, 2254390744, 2985809853, 3178724876, 3233227562, 3454945557, 4098654396],
          seconds=[15.52, 15.56], skill_sha256='2687439356f5b7eb16fcee7d0c9197b63a363d54bb5af0824efbab2017ee2370'),
    _show(id='floor_spin', title='地板舞定格',
          summary='侧坐，低位蹬转，低位看观众定格，起身，向右致意，向左回礼，再次向右致意，再次向左回礼，回正站稳。约 15 秒。',
          package='WonderDuck-floor_spin-r20-i13750.zip',
          sha256='b3fe83e3631aa2bcca9856034de605190b06690c77a57ce5c37af07c3d3ec059',
          origin={'round': 20, 'update': 13750, 'device': 'NVIDIA A100'},
          acceptance={'fixed': [10, 10], 'independent': [10, 10]}, sweep=[120, 120],
          independent_from=1226676561, independent_seeds=[1226676561, 1311425424, 1903380328, 2095737368, 2308935824, 2520380643, 2883297225, 3239701829, 3324806497, 3471981555],
          seconds=[15.42, 15.44], skill_sha256='f38eff950170fc5b3e0466bf564ebc845b3f845595e67f6cf8413a18af8d5e9c'),
    _show(id='recharge', title='没电了，又满了',
          summary='正常小步行走，垂头减速，缓慢深蹲到底（代替趴下），蹲住两秒，头先歪醒，起身，快步离场。约 17 秒。',
          package='WonderDuck-recharge-r30-i8250.zip',
          sha256='ddc756ca84bf79ac69bdd57a506efc70685fee95a9b550e9ef988553d6b109f4',
          origin={'round': 30, 'update': 8250, 'device': 'NVIDIA A100'},
          acceptance={'fixed': [10, 10], 'independent': [10, 10]}, sweep=[140, 140],
          independent_from=1529610763, independent_seeds=[1529610763, 1846061281, 1931335411, 2033645075, 2402984602, 2527959259, 2531353002, 2567310756, 3155202111, 3778430215],
          seconds=[16.58, 16.6], skill_sha256='02ef7712e3ddc0d89bc8f57f4e376e48d7dc0b653afd0130b4c6b71405097c78'),
    _show(id='drunk_circle', title='醉鸭不倒（绕场两圈）',
          summary='踉跄着绕场 2 圈，每圈 4 段醉步，收脚站稳。约 25–26 秒。',
          package='WonderDuck-drunk_circle-r2-i5500.zip',
          sha256='87f57a7bffdfaa9c2e0f5125a8cbcdb4197bccc9a52d141d9b7a5c147d38a402',
          origin={'round': 2, 'update': 5500, 'device': 'NVIDIA A100'},
          acceptance={'fixed': [10, 10], 'independent': [10, 10]}, sweep=[70, 70],
          independent_from=1100430634, independent_seeds=[1100430634, 1487779444, 1703198553, 3062219746, 3193089237, 3266294235, 3329150840, 3518364012, 3784483442, 3823504713],
          seconds=[25.48, 25.84], skill_sha256='c3aa1f25c736305985cdfbc12a2c19ddfc747a7cec4bae032b40e668fa37688b'),
    _show(id='flash_step', title='闪身步',
          summary='站定，左闪步，左闪身定格，右闪步，右闪身定格，后撤步，后撤闪身定格，回正，点头致意，收势。约 16 秒。',
          package='WonderDuck-flash_step-r1-i1500.zip',
          sha256='9c67042cd7286ff71553e080397689b4bae3ab57d42a3dcfaff9556e4fde25d1',
          origin={'round': 1, 'update': 1500, 'device': 'NVIDIA A100'},
          acceptance={'fixed': [10, 10], 'independent': [10, 10]}, sweep=[70, 70],
          independent_from=944415470, independent_seeds=[944415470, 989603512, 1305038816, 1574587614, 1681070935, 2452334178, 2668388856, 3766374094, 4115231252, 4210866767],
          seconds=[16.06, 16.08], skill_sha256='ecf79122e6d74903596352f907bffd9c03e99adfdee3332ccbf725af8f7ec4eb'),
    # Version 3, accepted on 2026-12-04 (160/160, on the delivered file itself). It replaces version 2 (the first
    # one delivered, 2026-12-02, run 28 / 16750): on the real robot v2 stalls in the middle of its roll, and it fell
    # at 6.0 s in the application's on-site test of the whole show on 2026-12-04. v3 rolls in one motion; on the
    # real robot it went through three times and fell twice (docs/WONDERDUCK_SKILLS.md).
    _show(id='bow_roll', title='鞠躬鞠过头',
          summary='渐深鞠躬，贴地前滚一圈，落脚停半拍，补浅鞠躬，回正，向左席歪头致意，转向右席致意，转回正中整理姿势，正中俯身谢幕，昂首收礼。约 20 秒。',
          package='WonderDuck-bow_roll-r49-i29750.zip',
          sha256='1132ef98b724a652545f7a9dcce290a94596fb317999cb962f40adb809002bf6',
          origin={'round': 49, 'update': 29750, 'device': 'NVIDIA A100'},
          acceptance={'fixed': [10, 10], 'independent': [10, 10]}, sweep=[140, 140],
          independent_from=80188780, independent_seeds=[3318637254, 3933108822, 3405490322, 2232378189, 1181520126, 80188780, 777313138, 1108624879, 2546156697, 915559388],
          seconds=[19.9, 19.94], skill_sha256='de1657c2c27248402a3f57add036aa1e79651a860ebdca1f45575df884d9bec5'),
)
BY_ID = {show['id']: show for show in SHOWS}
PACKAGED = tuple(show for show in SHOWS if show.get('package'))

# The robot's ready-made actions (issue #101, third round): the vendor's own control policies, not trained by
# us. They are skills of a simulated WonderDuck like the shows, but they are no skill models: they stay out of
# ``SHOWS`` (the model library and the training pages), have no training or acceptance records, and share
# one package (``bundle``), whose runner is told which action to run. Whether one "went through" is the
# package's own plain rule (standing and still at the end, walked or turned far enough), not an acceptance.
ACTIONS_PACKAGE = {'bundle': 'actions', 'package': 'WonderDuck-actions-v1.zip',
                   'sha256': 'dd3e4d966cbae42b6014f0436dbaf50c8552d4cea8a5cade096a7de7456111ad'}


def _action(action_id, title, summary):
    return _show(id=action_id, title=title, summary=summary, action=True, **ACTIONS_PACKAGE)


ACTIONS = (
    _action('get_up', '起身', '从趴着、仰躺或侧躺的姿势翻身站起来，站稳 2 秒。'),
    _action('rest', '坐下休息', '慢慢坐下，然后松开关节，坐着不动。'),
    _action('look_around', '站立展示', '站着左右转头，身体前后俯仰、左右侧倾，再回正。'),
    _action('walk_forward', '向前走', '向前走 4 秒（约 0.55 米），停稳。'),
    _action('turn_left', '原地左转', '原地向左转 3 秒（约 150°），停稳。'),
    _action('turn_right', '原地右转', '原地向右转 3 秒（约 140°），停稳。'),
    _action('sit_and_stand', '坐下再站起', '坐下，坐 2 秒，再站起来站稳。'),
    _action('kick_right', '右脚踢球', '用右脚把面前的小球踢出去，收脚站稳。'),
    _action('ground_pick', '地面拾取', '俯身把嘴探到地面，再起身站稳。'),
)
