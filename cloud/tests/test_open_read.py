"""Issue #94: the open platform reads every feature (``/open/*``) and applications share their records
(``/workspace/records``).

Covered: the catalogue is exactly what is served; each read needs an API key with its own scope and
never works with a login session; one organisation never sees another's; what an application shares
is checked, replaced, paged and forgotten; the owner's page reads the calls with a session; reads are
bounded per key.
"""
import support  # noqa: F401
from support import API
from skill_support import INVOKE_SCOPE, SkillCase, package

from neuxmind_cloud import open_catalog, open_workspace

INSTALLATION = "mac-0001-test"
READS = ("skills:read", "library:read", "workspace:read", "robots", "usage:read", "wallet:read")


def task(record_id: str = "task-1", **over) -> dict:
    record = {"id": record_id, "title": "巡检二楼", "status": "active", "updated_at": 1_800_000_100.0,
              "data": {"goal": "每天巡检一次", "robots": 1}}
    record.update(over)
    return record


class OpenReadCase(SkillCase):
    def setUp(self):
        super().setUp()
        self.reader = self.api_key(self.owner, list(READS))

    def read(self, path: str, key=None, status: int = 200) -> dict:
        return self.ok(self.get(path, headers=(key or self.reader)["headers"]), status)

    def put(self, path: str, body, user=None, headers=None):
        return self.client.put(API + path, json=body, headers=headers or (user or self.owner)["headers"])

    def share(self, kind: str = "tasks", records=None, user=None, reset: bool = True, installation: str = INSTALLATION) -> dict:
        body = {"installation": installation, "reset": reset, "records": [task()] if records is None else records}
        return self.ok(self.put(f"/workspace/records/{kind}", body, user))


class Catalogue(OpenReadCase):
    def test_the_catalogue_is_public_and_lists_exactly_what_is_served(self):
        answer = self.ok(self.client.get(API + "/open"))
        self.assertEqual(answer, open_catalog.catalog())
        served = set()               # from the schema the app describes itself with: every version of the framework builds it
        for path, methods in self.app.openapi()["paths"].items():
            if path == API + "/open" or path.startswith(API + "/open/"):
                served |= {(method.upper(), path[len(API):]) for method in methods if method in ("get", "post", "put", "delete", "patch")}
        self.assertGreater(len(served), 20)
        listed = {(entry["method"], entry["path"]) for entry in answer["endpoints"]}
        self.assertEqual(listed, served)
        self.assertEqual(len(listed), len(answer["endpoints"]))

    def test_every_scope_of_the_catalogue_is_a_key_scope_and_every_interface_names_one(self):
        from neuxmind_cloud.auth import API_KEY_SCOPES
        scopes = {entry["scope"] for entry in open_catalog.catalog()["scopes"]}
        self.assertLessEqual(scopes, set(API_KEY_SCOPES))
        for entry in open_catalog.ENDPOINTS:
            if entry["path"] != "/open":
                self.assertIn(entry["scope"], scopes, entry["path"])
        self.assertEqual(tuple(kind for kind, _ in open_catalog.WORKSPACE_KINDS), open_workspace.KINDS)

    def test_what_changes_something_is_marked(self):
        writes = {entry["path"] for entry in open_catalog.ENDPOINTS if entry["write"]}
        self.assertEqual(writes, {entry["path"] for entry in open_catalog.ENDPOINTS if entry["method"] != "GET"})


class WhoMayRead(OpenReadCase):
    PATHS = (("/open/skills", "skills:read"), ("/open/skills/demo.wave", "skills:read"),
             ("/open/skills/demo.wave/releases/0.1.0", "skills:read"),
             ("/open/library/products", "library:read"), ("/open/library/materials", "library:read"),
             ("/open/library/materials/mat_" + "0" * 20, "library:read"),
             ("/open/library/materials/mat_" + "0" * 20 + "/parse", "library:read"),
             ("/open/workspace", "workspace:read"), ("/open/workspace/tasks", "workspace:read"),
             ("/open/workspace/tasks/task-1", "workspace:read"),
             ("/open/alerts", "robots"), ("/open/usage", "usage:read"), ("/open/wallet", "wallet:read"))

    def test_each_read_needs_a_key_with_its_own_scope(self):
        self.ok(self.post("/skills/releases", {"package": package()}, self.owner), 201)
        self.share()
        for path, scope in self.PATHS:
            with self.subTest(path=path):
                self.error(self.client.get(API + path), 401)
                self.error(self.get(path, self.owner), 403, "api_key_required")       # the owner's own session
                others = self.api_key(self.owner, [s for s in (*READS, INVOKE_SCOPE, "gateway") if s != scope])
                self.error(self.get(path, headers=others["headers"]), 403, "scope_missing")
                self.error(self.get(path, headers=self.robot_key["headers"]), 403, "scope_missing")
                only = self.api_key(self.owner, [scope])
                response = self.get(path, headers=only["headers"])
                self.assertIn(response.status_code, (200, 404), response.text)       # 404: the made-up material

    def test_one_robot_is_read_with_the_invoke_scope_like_the_list(self):
        device_id = self.online()
        robot = self.read(f"/open/robots/{device_id}", self.caller)["robot"]
        self.assertEqual(robot, self.read("/open/robots", self.caller)["robots"][0])
        self.error(self.get(f"/open/robots/{device_id}", self.owner), 403, "api_key_required")
        self.error(self.get(f"/open/robots/{device_id}", headers=self.reader["headers"]), 403, "scope_missing")
        self.error(self.get("/open/robots/dlk_" + "0" * 20, headers=self.caller["headers"]), 404, "device_not_found")

    def test_another_organisation_sees_nothing(self):
        self.ok(self.post("/skills/releases", {"package": package()}, self.owner), 201)
        self.share()
        device_id = self.online()
        stranger = self.register("stranger@example.com")
        key = self.api_key(stranger, [*READS, INVOKE_SCOPE])
        self.assertEqual(self.read("/open/skills", key)["skills"], [])
        self.error(self.get("/open/skills/demo.wave", headers=key["headers"]), 404, "skill_not_found")
        self.assertEqual(self.read("/open/workspace", key)["records"], 0)
        self.assertEqual(self.read("/open/workspace/tasks", key)["records"], [])
        self.error(self.get("/open/workspace/tasks/task-1", headers=key["headers"]), 404, "workspace_record_not_found")
        self.error(self.get(f"/open/robots/{device_id}", headers=key["headers"]), 404, "device_not_found")
        self.assertEqual(self.read("/open/alerts", key)["alerts"], [])
        self.assertEqual(self.read("/open/usage", key)["usage"], [])

    def test_the_reads_answer_what_the_owner_sees(self):
        self.ok(self.post("/skills/releases", {"package": package(), "vendor": "Acme", "model": "D1"}, self.owner), 201)
        self.assertEqual(self.read("/open/skills"), self.ok(self.get("/skills", self.owner)))
        self.assertEqual(self.read("/open/skills/demo.wave"), self.ok(self.get("/skills/demo.wave", self.owner)))
        self.assertEqual(self.read("/open/skills/demo.wave/releases/0.1.0"),
                         self.ok(self.get("/skills/demo.wave/releases/0.1.0", self.owner)))
        self.assertEqual(self.read("/open/library/products"), self.ok(self.get("/library/products", self.owner)))
        self.assertEqual(self.read("/open/library/materials"), self.ok(self.get("/library/materials", self.owner)))
        self.assertEqual(self.read("/open/wallet"), self.ok(self.get("/wallet", self.owner)))
        self.assertEqual(self.read("/open/usage"), self.ok(self.get("/usage", self.owner)))
        self.assertEqual(self.read("/open/alerts"), self.ok(self.get("/alerts", self.owner)))


class Publishing(OpenReadCase):
    def test_a_key_with_the_write_scope_publishes_and_a_session_or_a_reader_does_not(self):
        writer = self.api_key(self.owner, ["skills:write", "skills:read"])
        body = {"package": package()}
        self.error(self.post("/open/skills/releases", body, self.owner), 403, "api_key_required")
        self.error(self.post("/open/skills/releases", body, headers=self.reader["headers"]), 403, "scope_missing")
        self.error(self.post("/open/skills/releases", body, headers=self.caller["headers"]), 403, "scope_missing")
        release = self.ok(self.post("/open/skills/releases", body, headers=writer["headers"]), 201)
        self.assertEqual(release["version"], "0.1.0")
        again = self.ok(self.post("/open/skills/releases", body, headers=writer["headers"]), 200)
        self.assertTrue(again["existing"])
        self.assertEqual(len(self.audits("skill.release.create")), 1)
        self.assertEqual(self.read("/open/skills", writer)["skills"][0]["id"], "demo.wave")

    def test_a_package_larger_than_an_ordinary_request_is_taken_as_on_the_skill_stores_own_address(self):
        writer = self.api_key(self.owner, ["skills:write"])
        big = package("demo.big", files={"skill.py": "def run(ctx, times=1):\n    return {}\n", "data.txt": "x" * 300_000})
        self.assertGreater(len(str(big)), self.settings.max_body_bytes)
        self.ok(self.post("/open/skills/releases", {"package": big}, headers=writer["headers"]), 201)
        self.error(self.client.post(API + "/open/skills/releases", json={"package": big}), 401)       # no credential: no larger bound


class Sharing(OpenReadCase):
    def test_what_an_application_shares_is_what_third_parties_read(self):
        answer = self.share(records=[task(), task("task-2", title="送货", status="done", updated_at=1_800_000_200.0)])
        self.assertEqual((answer["kind"], answer["received"], answer["replaced"]), ("tasks", 2, 0))
        listed = self.read("/open/workspace/tasks")
        self.assertEqual([r["id"] for r in listed["records"]], ["task-2", "task-1"])      # newest change first
        self.assertFalse(listed["more"])
        first = listed["records"][1]
        self.assertEqual({k: v for k, v in first.items() if k != "synced_at"},       # and not which installation sent it
                         {"id": "task-1", "kind": "tasks", "title": "巡检二楼", "status": "active", "task_id": None,
                          "updated_at": 1_800_000_100.0, "data": {"goal": "每天巡检一次", "robots": 1}})
        self.assertEqual(self.read("/open/workspace/tasks/task-1")["record"], first)
        self.assertEqual([r["id"] for r in self.read("/open/workspace/tasks?status=done")["records"]], ["task-2"])
        summary = self.read("/open/workspace")
        self.assertEqual(summary["records"], 2)
        self.assertEqual([k["kind"] for k in summary["kinds"]], list(open_workspace.KINDS))
        self.assertEqual(summary["kinds"][0]["records"], 2)
        self.assertEqual(self.ok(self.get("/workspace/records", self.owner)), summary)   # the owner's page
        self.error(self.get("/open/workspace/nonsense", headers=self.reader["headers"]), 404, "workspace_kind_unknown")

    def test_a_reset_replaces_and_a_part_adds(self):
        self.share(records=[task(), task("task-2")])
        self.share(records=[task("task-3")], reset=False)
        self.assertEqual(self.read("/open/workspace")["records"], 3)
        self.share(records=[task("task-1", title="改了名")], reset=False)                  # the same id: updated in place
        self.assertEqual(self.read("/open/workspace/tasks/task-1")["record"]["title"], "改了名")
        self.assertEqual(self.read("/open/workspace")["records"], 3)
        answer = self.share(records=[task("task-9")])
        self.assertEqual(answer["replaced"], 3)
        self.assertEqual([r["id"] for r in self.read("/open/workspace/tasks")["records"]], ["task-9"])
        self.assertEqual(self.share(records=[])["replaced"], 1)                           # nothing left to share
        self.assertEqual(self.read("/open/workspace")["records"], 0)

    def test_installations_and_kinds_do_not_replace_each_other(self):
        self.share()
        self.share(installation="mac-0002-test", records=[task("task-b")])
        self.share("runs", records=[task("run-1", task_id="task-1", status="succeeded")])
        self.assertEqual(self.read("/open/workspace")["records"], 3)
        self.share(records=[])
        self.assertEqual([r["id"] for r in self.read("/open/workspace/tasks")["records"]], ["task-b"])
        self.assertEqual([r["id"] for r in self.read("/open/workspace/runs?task_id=task-1")["records"]], ["run-1"])
        self.assertEqual(self.read("/open/workspace/runs?task_id=task-2")["records"], [])

    def test_pages(self):
        self.share(records=[task(f"task-{i:02d}", updated_at=1_800_000_000.0 + i) for i in range(5)])
        first = self.read("/open/workspace/tasks?limit=2")
        self.assertEqual([r["id"] for r in first["records"]], ["task-04", "task-03"])
        self.assertTrue(first["more"])
        second = self.read(f"/open/workspace/tasks?limit=2&before={first['next_before']}")
        self.assertEqual([r["id"] for r in second["records"]], ["task-02", "task-01"])
        last = self.read(f"/open/workspace/tasks?limit=2&before={second['next_before']}")
        self.assertEqual(([r["id"] for r in last["records"]], last["more"], last["next_before"]), (["task-00"], False, None))
        # times no cursor could spell as they are: stored to six decimals, and every page still turns
        self.share(records=[task("odd-a", updated_at=5e-05), task("odd-b", updated_at=12345.678901234567), task("odd-c", updated_at=0)])
        seen, before = [], None
        for _ in range(4):
            page = self.read("/open/workspace/tasks?limit=1" + (f"&before={before}" if before else ""))
            seen += [r["id"] for r in page["records"]]
            before = page["next_before"]
            if not page["more"]:
                break
        self.assertEqual(seen, ["odd-b", "odd-a", "odd-c"])
        for bad in ("limit=0", "limit=201", "limit=x", "before=nonsense"):
            self.error(self.get(f"/open/workspace/tasks?{bad}", headers=self.reader["headers"]), 400)

    def test_forgetting(self):
        self.share()
        self.share(installation="mac-0002-test", records=[task("task-b")])
        member = self.register("dev@example.com")
        self.ok(self.post("/org/members", {"email": "dev@example.com", "role": "developer"}, self.owner))
        member["headers"] = {**member["headers"], "X-NeuxMind-Org": self.owner["org_id"]}
        self.share(user=member, records=[task("task-m")])
        self.assertEqual(self.ok(self.delete(f"/workspace/records?installation={INSTALLATION}", self.owner))["removed"], 1)
        self.assertEqual({r["id"] for r in self.read("/open/workspace/tasks")["records"]}, {"task-b", "task-m"})
        self.assertEqual(self.ok(self.delete("/workspace/records", self.owner))["removed"], 1)     # all of the owner's
        self.assertEqual([r["id"] for r in self.read("/open/workspace/tasks")["records"]], ["task-m"])   # not the member's
        self.assertEqual(len(self.audits("workspace.forget")), 2)

    def test_what_is_refused(self):
        bad_records = (
            "x", {"id": ""}, {"id": "a b"}, {"id": "x" * 101}, {"id": "ok", "data": []}, {"id": "ok", "title": 5},
            {"id": "ok", "updated_at": "now"}, {"id": "ok", "updated_at": True}, {"id": "ok", "task_id": "a b"},
            {"id": "ok", "data": {"big": "x" * (16 * 1024)}}, {"id": "ok", "data": {"nul": "a\x00b"}},
            {"id": "ok", "data": {"a": {"b": {"c": {"d": {"e": {"f": {"g": {"h": {"i": 1}}}}}}}}}})
        for record in bad_records:
            with self.subTest(record=str(record)[:40]):
                self.error(self.put("/workspace/records/tasks", {"installation": INSTALLATION, "records": [record]}),
                           400, "invalid_record")
        self.error(self.put("/workspace/records/tasks", {"installation": INSTALLATION, "records": [task(), task()]}),
                   400, "invalid_record")
        for body in ([], {"records": []}, {"installation": "short", "records": []}, {"installation": INSTALLATION},
                     {"installation": INSTALLATION, "records": [task()] * 501},
                     {"installation": INSTALLATION, "records": [], "reset": "yes"}):
            self.error(self.put("/workspace/records/tasks", body), 400)
        self.error(self.put("/workspace/records/nonsense", {"installation": INSTALLATION, "records": []}), 404,
                   "workspace_kind_unknown")
        self.assertEqual(self.read("/open/workspace")["records"], 0)

    def test_who_may_share(self):
        body = {"installation": INSTALLATION, "reset": True, "records": [task()]}
        self.error(self.client.put(API + "/workspace/records/tasks", json=body), 401)
        fresh = self.register("fresh@example.com", verify=False)
        self.error(self.put("/workspace/records/tasks", body, fresh), 403, "email_unverified")
        self.error(self.put("/workspace/records/tasks", body, headers=self.reader["headers"]), 403, "scope_missing")
        self.error(self.put("/workspace/records/tasks", body, headers=self.caller["headers"]), 403, "scope_missing")
        key = self.api_key(self.owner, ["workspace:write"])
        self.ok(self.put("/workspace/records/tasks", body, headers=key["headers"]))
        self.error(self.get("/open/workspace/tasks", headers=key["headers"]), 403, "scope_missing")
        self.assertEqual(self.audits("workspace.sync")[0][1], "tasks")

    def test_a_kind_holds_a_bounded_number_of_records(self):
        real = open_workspace.MAX_RECORDS_PER_KIND
        open_workspace.MAX_RECORDS_PER_KIND = 3
        self.addCleanup(setattr, open_workspace, "MAX_RECORDS_PER_KIND", real)
        self.share(records=[task("a"), task("b")])
        self.share(installation="mac-0002-test", records=[task("c")])
        refused = self.put("/workspace/records/tasks", {"installation": "mac-0003-test", "records": [task("d")]})
        self.error(refused, 409, "workspace_full")
        self.share(records=[task("a"), task("b")])                                       # replacing its own still fits
        self.error(self.put("/workspace/records/tasks", {"installation": INSTALLATION, "reset": True,
                                                         "records": [task("a"), task("b"), task("e")]}), 409, "workspace_full")
        self.assertEqual(self.read("/open/workspace")["records"], 3)                      # the refused replace changed nothing


class OwnersPage(OpenReadCase):
    def test_the_owner_reads_the_calls_with_a_session(self):
        device_id = self.online()
        call = self.call(device_id)
        listed = self.ok(self.get("/skill-calls", self.owner))
        self.assertEqual([c["id"] for c in listed["calls"]], [call["id"]])
        third = self.read("/open/calls", self.caller)["calls"][0]
        self.assertEqual(third["parameters"], {"place": "会议室"})
        for kept_from_members in ("parameters", "result", "detail", "request_id"):
            self.assertNotIn(kept_from_members, listed["calls"][0])
        self.assertEqual({k: v for k, v in listed["calls"][0].items() if k != "error"},
                         {k: third[k] for k in listed["calls"][0] if k != "error"})
        self.assertIsNone(listed["calls"][0]["error"])
        self.error(self.get("/skill-calls", headers=self.caller["headers"]), 403)           # a key uses /open/calls
        self.error(self.client.get(API + "/skill-calls"), 401)
        stranger = self.register("stranger@example.com")
        self.assertEqual(self.ok(self.get("/skill-calls", stranger))["calls"], [])


class ReadLimit(OpenReadCase):
    settings_overrides = {"open_read_rate_per_minute": 3}

    def test_reads_per_key_per_minute(self):
        for _ in range(3):
            self.read("/open/workspace")
        refused = self.error(self.get("/open/skills", headers=self.reader["headers"]), 429, "rate_limited")
        self.assertEqual(refused["retry_after"], 60)
        other = self.api_key(self.owner, list(READS))
        self.read("/open/workspace", other)                                               # each key has its own count
        self.ok(self.client.get(API + "/open"))                                           # the catalogue is not counted
        self.ok(self.get("/open/calls", headers=self.caller["headers"]))                  # nor the calls of issue #43
        writer = self.api_key(self.owner, ["skills:write"])
        for _ in range(3):
            self.error(self.post("/open/skills/releases", {"package": "x"}, headers=writer["headers"]), 400)
        self.error(self.post("/open/skills/releases", {"package": package()}, headers=writer["headers"]), 429, "rate_limited")
        device_id = self.online()
        for _ in range(3):
            self.read(f"/open/robots/{device_id}", self.caller)
        self.error(self.get(f"/open/robots/{device_id}", headers=self.caller["headers"]), 429, "rate_limited")
