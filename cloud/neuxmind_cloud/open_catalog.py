"""What the open platform offers (issue #94): its scopes, its interfaces and the kinds of records an
application shares. Plain data and nothing else -- no import of the service -- so that the desktop
application's tests can load this file by path and compare the guide they show with it.

``cloud/tests/test_open_read.py`` checks that the list below is exactly what ``/open/*`` serves.
"""
from __future__ import annotations

VERSION = "2026-11"
PREFIX = "/api/v1"

# The scope a key needs, and what it lets a third party do.
SCOPES = (
    ("skills:invoke", "看已连到云端的机器人和它们的技能，调用技能、取消、请求停止", True),
    ("skills:read", "看组织的技能库：技能、版本、参数", False),
    ("skills:write", "向组织的技能库发布技能包", True),
    ("library:read", "看资料库：资料、机器人模型文件、解析结果", False),
    ("workspace:read", "看应用共享上来的记录：任务、应用、机器人、运行记录、仿真、模型、数据、训练、用量", False),
    ("robots", "看机器人上报的告警", False),
    ("usage:read", "看云端模型调用的用量", False),
    ("wallet:read", "看额度余额", False),
)

# The kinds of records an application shares (``PUT /workspace/records/{kind}``) and third parties
# read (``GET /open/workspace/{kind}``): (kind, what one record is).
WORKSPACE_KINDS = (
    ("tasks", "任务：一件要让机器人做成的事"),
    ("applications", "机器人应用：按品牌和型号编排的技能步骤"),
    ("robots", "机器人：应用里接入的机器人，品牌、型号、类型、是否仿真、状态"),
    ("runs", "运行记录：仿真试运行、验证与测试、部署与运行各一条"),
    ("simulations", "仿真环境：每个任务、每个技能用的场景"),
    ("models", "模型：模型库里的模型和它们的版本数"),
    ("datasets", "数据：训练与测试数据"),
    ("training-jobs", "训练作业：训练与改进的作业"),
    ("usage", "模型用量：应用里用掉的 Tokens"),
)


def _e(method: str, path: str, scope: str, group: str, title: str, write: bool = False) -> dict:
    return {"method": method, "path": path, "scope": scope, "group": group, "title": title, "write": write}


# Every interface of the open platform, in the order the guide shows them. ``scope`` is '' for the
# one interface that needs no key.
ENDPOINTS = (
    _e("GET", "/open", "", "目录", "这份目录：权限范围、接口、共享记录的种类"),
    # robots and skill calls (issue #43)
    _e("GET", "/open/robots", "skills:invoke", "机器人与技能调用", "已连到云端的机器人和它们的状态"),
    _e("GET", "/open/robots/{device_id}", "skills:invoke", "机器人与技能调用", "一台机器人的状态"),
    _e("GET", "/open/robots/{device_id}/skills", "skills:invoke", "机器人与技能调用", "机器人上装着的技能和各自的参数"),
    _e("POST", "/open/robots/{device_id}/skills/{skill_id}/calls", "skills:invoke", "机器人与技能调用",
       "让机器人运行一个技能", True),
    _e("GET", "/open/calls", "skills:invoke", "机器人与技能调用", "调用记录，新的在前"),
    _e("GET", "/open/calls/{call_id}", "skills:invoke", "机器人与技能调用", "一次调用的状态和结果"),
    _e("POST", "/open/calls/{call_id}/cancel", "skills:invoke", "机器人与技能调用", "取消一次调用", True),
    _e("POST", "/open/robots/{device_id}/stop", "skills:invoke", "机器人与技能调用", "请求机器人停止", True),
    _e("GET", "/open/stops/{stop_id}", "skills:invoke", "机器人与技能调用", "一次停止请求的状态"),
    # the skill store
    _e("GET", "/open/skills", "skills:read", "技能库", "组织的技能，各带最新版本"),
    _e("GET", "/open/skills/{skill_id}", "skills:read", "技能库", "一个技能的全部版本"),
    _e("GET", "/open/skills/{skill_id}/releases/{version}", "skills:read", "技能库", "一个版本：参数、所需能力、适用品牌型号"),
    _e("POST", "/open/skills/releases", "skills:write", "技能库", "发布一个技能包", True),
    # the material library
    _e("GET", "/open/library/products", "library:read", "资料库", "有资料的品牌和型号"),
    _e("GET", "/open/library/materials", "library:read", "资料库", "资料和机器人模型文件"),
    _e("GET", "/open/library/materials/{material_id}", "library:read", "资料库", "一份资料"),
    _e("GET", "/open/library/materials/{material_id}/parse", "library:read", "资料库", "一份资料的解析结果"),
    # what applications share
    _e("GET", "/open/workspace", "workspace:read", "应用共享的记录", "共享了哪些种类、各多少条、最近一次同步"),
    _e("GET", "/open/workspace/{kind}", "workspace:read", "应用共享的记录", "一个种类的记录，新的在前"),
    _e("GET", "/open/workspace/{kind}/{record_id}", "workspace:read", "应用共享的记录", "一条记录"),
    # alerts, usage, credits
    _e("GET", "/open/alerts", "robots", "告警与用量", "机器人上报的告警，新的在前"),
    _e("GET", "/open/usage", "usage:read", "告警与用量", "云端模型调用的用量"),
    _e("GET", "/open/wallet", "wallet:read", "告警与用量", "额度余额"),
)


def catalog() -> dict:
    return {"version": VERSION, "prefix": PREFIX,
            "scopes": [{"scope": scope, "allows": allows, "write": write} for scope, allows, write in SCOPES],
            "workspace_kinds": [{"kind": kind, "title": title} for kind, title in WORKSPACE_KINDS],
            "endpoints": [dict(entry) for entry in ENDPOINTS]}
