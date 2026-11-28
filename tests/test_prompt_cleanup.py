"""Issue #89: fewer notice boxes, consent boxes ticked from the start, one look for what is left.

The checks read the page sources:

* a notice box that only explains is gone; warnings, results and boxes with a next-step button stay;
* a box that only gives data to the assistant, or lets it work, is ticked when the form opens;
* a box that stands for a person's check of the real world stays empty until that person ticks it:
  a real robot moving, running as administrator, deleting what is on the device, writing to the
  robot, a host fingerprint;
* the stylesheet that draws the boxes is served and linked.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'web'

# (file, words of a notice box that only explained)
REMOVED = [
    ('app.js', '内置角色现在可执行项目与契约检查'),
    ('app.js', '当前尚未开通在线支付'),
    ('app.js', '当前已实现账户隔离'),
    ('app.js', '系统会检查设备形态、推理运行时'),
    ('app.js', '保存任务时预留额度'),
    ('cloud_skills.js', '下一步只读取和检查这个文件夹'),
    ('cloud_skills.js', '下一步会从云端下载这个版本'),
    ('cloud_skills.js', '安装只把技能文件写入机器人的运行时'),
    ('delivery.js', '目标选仿真机器人时'),
    ('delivery.js', '将测试这份应用的'),
    ('engineering.js', '平台模型由网关实施硬限额'),
    ('engineering.js', '调用费用由该 API 的供应商收取'),
    ('engineering.js', '平台模型网关上架后'),
    ('extensions.js', '先阅读导入内容'),
    ('extensions.js', '仅所选工具会提供给工程 Agent'),
    ('hardware.js', '产品会直接拒绝明显危险的命令'),
    ('hardware.js', '硬件修复会话会固定加载这个 Skill'),
    ('inventory.js', '档案记录调查时可见的信息'),
    ('investigation.js', '本次调研不会读取旧档案的结论'),
    ('model_compute.js', '如果失败请改用“粘贴 API Key”'),
    ('planner.js', '使用自有服务，费用和资源限制'),
    ('planner.js', '平台不为自有服务扣减额度'),
    ('results.js', '保存的是产物地址和训练记录'),
    ('revisions.js', '新版本从配置检查开始'),
    ('robot_detail.js', '<b>仿真本体</b>'),
    ('robot_detail.js', '下一步只检查技能包与这台机器人是否兼容'),
    ('robot_detail.js', '安装只把技能文件写入机器人的运行时'),
    ('robot_model.js', '这台设备没有上报品牌和型号'),
    ('sim.js', '仿真机器人运行在本机，不连接任何真实硬件'),
    ('sim_profiles.js', '仿真机器人运行在本机，不连接任何真实硬件'),
    ('ssh_edit.js', '密码和私钥不会显示在这里'),
    ('workflows.js', '流程总分配上限'),
]

# (file, words of a box that stays: a warning, a result, or a next step with its button)
KEPT = [
    ('skill_run.js', '这是真实的机器人，技能开始后它会真的运动'),
    ('delivery.js', '只有在现场确认急停原因已排除后才能解除'),
    ('cloud_skills.js', '云端的这个版本会被删除，不能恢复'),
    ('ssh_jump.js', '请与设备管理员或已知主机记录核对指纹'),
    ('engineering.js', '还没有配置助手模型'),
    ('runtime_install.js', '管理层已安装并接入'),
    ('robot_bundle.js', '不会收进来的：运行记录'),   # what a hand-ticked consent is about
]

# (file, the box's field name) ticked when the form opens
TICKED = [
    ('task_sim.js', 'data_authorized'),
    ('mujoco_sim.js', 'data_authorized'),
    ('engineering.js', 'data_authorized'),
    ('investigation.js', 'data_authorized'),
    ('investigation.js', 'modify_authorized'),
    ('hardware.js', 'modify_authorized'),
]

# (file, the box's field name) a person ticks
BY_HAND = [
    ('skill_run.js', '${name}'),                 # a real robot: on site, and the authorization
    ('app.js', 'hardware_authorized'),
    ('delivery.js', 'hardware_authorized'),
    ('remote_calls.js', 'confirmed'),
    ('runtime_autostart.js', 'confirm_plan'),    # run as administrator
    ('runtime_install.js', 'confirm_replace'),   # delete what is on the device
    ('robot_bundle.js', 'authorized'),           # read a folder / write to the robot
    ('repair_driver.js', 'onsite'),
]


def source(name):
    return (WEB / name).read_text(encoding='utf-8')


def boxes(name, field):
    """The <input type="checkbox" name=field ...> tags in a page source."""
    return re.findall(r'<input type="checkbox" name="' + re.escape(field) + r'"[^>]*>', source(name))


class NoticeBoxes(unittest.TestCase):
    def test_a_box_that_only_explains_is_gone(self):
        for name, words in REMOVED:
            with self.subTest(file=name, words=words):
                self.assertFalse(words in source(name), 'still on the page')

    def test_warnings_results_and_next_steps_stay(self):
        for name, words in KEPT:
            with self.subTest(file=name, words=words):
                self.assertTrue(words in source(name), 'no longer on the page')

    def test_no_call_is_left_empty_handed(self):
        for path in sorted(WEB.glob('*.js')):
            with self.subTest(file=path.name):
                self.assertIsNone(re.search(r"(?<![\w.$])notice\(\s*(''|\"\")?\s*\)", path.read_text(encoding='utf-8')))


class TickBoxes(unittest.TestCase):
    def test_consent_for_the_assistant_is_ticked_when_the_form_opens(self):
        for name, field in TICKED:
            with self.subTest(file=name, field=field):
                found = boxes(name, field)
                self.assertTrue(found)
                for tag in found:
                    self.assertRegex(tag, r'\bchecked\b')

    def test_a_check_of_the_real_world_is_ticked_by_a_person(self):
        for name, field in BY_HAND:
            with self.subTest(file=name, field=field):
                found = boxes(name, field)
                self.assertTrue(found)
                for tag in found:
                    self.assertNotRegex(tag, r'\bchecked\b')

    def test_a_host_fingerprint_is_confirmed_by_a_person(self):
        found = re.findall(r'<input type="checkbox" required>', source('ssh_jump.js'))
        self.assertEqual(len(found), 2)


class Stylesheet(unittest.TestCase):
    def test_the_stylesheet_is_linked_and_served(self):
        self.assertTrue((WEB / 'prompt_boxes.css').is_file())
        self.assertIn('href="/prompt_boxes.css"', source('index.html'))
        self.assertIn("'/prompt_boxes.css'", (ROOT / 'brainos' / 'server.py').read_text(encoding='utf-8'))

    def test_every_kind_of_box_gets_the_same_frame(self):
        css = source('prompt_boxes.css')
        for selector in ('.notice', '.hardware-confirm', '.tsim-consent', '.mj-consent'):
            with self.subTest(selector=selector):
                self.assertIn(selector, css)


if __name__ == '__main__':
    unittest.main()
