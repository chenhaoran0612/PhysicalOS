"""Issue #98 (docs/LIBRARY_PARSE_COMPAT.md): what used to end in 「没解析出来」 and does not any more.

* documents go to the knowledge service one at a time (its PDF reader breaks when two are read at once);
* a copy the service failed to read is removed and sent once more; a PDF it still cannot read, or one larger
  than it takes, is read by the cloud for its words and sent as text;
* a package that does not say what it is (a source archive) is kept: 「已入库」;
* a robot model that was read is 「可用」 at once, also with limits missing;
* what was parsed before this issue is adopted at the start, and the PDFs that failed are parsed again once.

Every file is made up by the test. The tests that read a PDF's words need the ``pypdf`` package."""
from __future__ import annotations

import importlib.util
import unittest

import library_support as lib
import parse_support as files
from test_material_parse import ParseCase

from neuxmind_cloud import material_parse, material_sandbox
from neuxmind_cloud.library_models import Material
from neuxmind_cloud.material_parse_models import MaterialParse

HAS_PYPDF = importlib.util.find_spec("pypdf") is not None
READER_BROKEN = "Failed to load document (PDFium: Data format error)."


def text_pdf(*pages: str) -> bytes:
    """A small PDF whose pages each show one line of text (ASCII)."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for line in pages:
        stream = f"BT /F1 12 Tf 72 720 Td ({line}) Tj ET" if line else ""
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {len(objects)} 0 R "
                       "/Resources << /Font << /F1 3 0 R >> >> >>")
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    return out + f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()


class OneAtATime(ParseCase):
    def test_a_second_document_waits_until_the_first_was_read(self):
        self.fake.polls_until_ready = 3
        first = self.upload(self.owner, "a.md", b"# first\n" * 20)
        second = self.upload(self.owner, "b.md", b"# second\n" * 20)
        material_parse.run_pending(self.db, self.settings, at=self.clock)
        self.assertEqual(len(self.fake.uploads), 1)                     # the other one waits for its turn
        waiting = [self.result(m["id"])["stage"] for m in (first, second)]
        self.assertEqual(sorted(waiting), ["indexing", "queued"])
        self.parse_all()
        self.assertEqual(len(self.fake.uploads), 2)
        self.assertEqual({self.result(m["id"])["status"] for m in (first, second)}, {"parsed"})

    def test_the_limit_can_be_lifted(self):
        self.settings.weknora_parallel_documents = 0
        self.fake.polls_until_ready = 3
        for name in ("a.md", "b.md", "c.md"):
            self.upload(self.owner, name, name.encode() * 30)
        material_parse.run_pending(self.db, self.settings, at=self.clock)
        self.assertEqual(len(self.fake.uploads), 3)


class ACopyTheServiceCouldNotRead(ParseCase):
    def fail_first(self, times: int):
        seen = []

        def fail(upload):
            seen.append(upload["part_filename"])
            return READER_BROKEN if len(seen) <= times and upload["part_filename"].endswith(".pdf") else ""
        self.fake.fail_parse = fail
        return seen

    @unittest.skipUnless(HAS_PYPDF, "needs pypdf")
    def test_it_is_sent_once_more_and_then_read(self):
        sent = self.fail_first(1)
        result = self.upload_parsed("manual.pdf", text_pdf("Demo driver manual"))
        self.assertEqual(result["status"], "parsed")
        self.assertEqual(sent, ["manual.pdf", "manual.pdf"])            # the file itself, twice
        self.assertEqual(len(self.fake.deleted), 1)                     # the failed copy was removed first
        self.assertFalse(any("读出文字" in w for w in result["warnings"]))

    @unittest.skipUnless(HAS_PYPDF, "needs pypdf")
    def test_a_pdf_it_cannot_read_twice_is_sent_as_its_words(self):
        sent = self.fail_first(2)
        result = self.upload_parsed("manual.pdf", text_pdf("Demo driver manual page one", "", "Install with apt"))
        self.assertEqual(result["status"], "parsed")
        self.assertEqual(sent, ["manual.pdf", "manual.pdf", "manual.md"])
        words = self.fake.uploads[-1]["content"].decode()
        self.assertIn("Demo driver manual page one", words)
        self.assertIn("第 3 页", words)
        self.assertIn("Install with apt", words)
        self.assertTrue(any("PDFium" in w and "云平台读出文字" in w for w in result["warnings"]), result["warnings"])
        self.assertTrue(any("3 页里有 1 页没有文字" in w for w in result["warnings"]), result["warnings"])

    def test_a_pdf_without_words_ends_with_both_reasons(self):
        self.fail_first(9)
        result = self.upload_parsed("scan.pdf", text_pdf("") if HAS_PYPDF else lib.pdf_bytes())
        self.assertEqual(result["status"], "failed")
        self.assertIn("PDFium", result["status_detail"])
        self.assertIn("文件已保存，可以下载", result["status_detail"])

    def test_without_the_pdf_reader_the_reason_says_so(self):
        self.fail_first(9)
        original = material_sandbox.pdf_library
        material_sandbox.pdf_library = lambda: ""
        self.addCleanup(setattr, material_sandbox, "pdf_library", original)
        result = self.upload_parsed("manual.pdf", text_pdf("Demo driver manual"))
        self.assertEqual(result["status"], "failed")
        self.assertIn("pypdf", result["status_detail"])

    def test_another_kind_of_document_is_sent_once_more_and_then_fails(self):
        self.fake.fail_parse = lambda upload: "reader crashed"
        result = self.upload_parsed("notes.md", b"# notes\n" * 30)
        self.assertEqual(result["status"], "failed")
        self.assertIn("reader crashed", result["status_detail"])
        self.assertEqual(len(self.fake.uploads), 2)

    def test_a_copy_another_material_uses_is_not_removed(self):
        data = text_pdf("Shared manual")
        self.fake.fail_parse = lambda upload: READER_BROKEN if upload["part_filename"].endswith(".pdf") else ""
        first = self.upload(self.owner, "manual.pdf", data, model="A")
        second = self.upload(self.owner, "manual.pdf", data, model="B")
        material_parse._new_jobs(self.db)
        with self.db.transaction() as s:                               # both refer to one copy that failed
            for row in s.query(MaterialParse).all():
                row.stage, row.knowledge_id, row.next_at = "indexing", "kn-shared", 0.0
        self.fake.knowledge["kn-shared"] = {"id": "kn-shared", "sha256": lib.sha(data), "status": "failed", "polls": 99,
                                            "error": READER_BROKEN, "upload": {"fileName": "manual.pdf"}}
        self.parse_all()
        statuses = {self.result(m["id"])["status"] for m in (first, second)}
        # The first does not remove the copy the other still uses: it is read for its words instead (a file of
        # its own). The copy is removed only by the one that is then alone with it.
        self.assertEqual(statuses, {"parsed"} if HAS_PYPDF else {"failed"})
        if HAS_PYPDF:
            self.assertEqual([u["part_filename"] for u in self.fake.uploads][0], "manual.md")

    def test_a_shared_copy_of_another_kind_of_document_just_fails(self):
        data = b"# shared notes\n" * 20
        first = self.upload(self.owner, "notes.md", data, model="A")
        second = self.upload(self.owner, "notes.md", data, model="B")
        material_parse._new_jobs(self.db)
        with self.db.transaction() as s:
            for row in s.query(MaterialParse).all():
                row.stage, row.knowledge_id, row.next_at = "indexing", "kn-shared", 0.0
        self.fake.knowledge["kn-shared"] = {"id": "kn-shared", "sha256": lib.sha(data), "status": "failed", "polls": 99,
                                            "error": "reader crashed", "upload": {"fileName": "notes.md"}}
        self.parse_all()
        self.assertEqual((self.fake.deleted, self.fake.uploads), ([], []))
        self.assertEqual({self.result(m["id"])["status"] for m in (first, second)}, {"failed"})


class APdfLargerThanTheServiceTakes(ParseCase):
    @unittest.skipUnless(HAS_PYPDF, "needs pypdf")
    def test_its_words_are_sent_instead(self):
        data = text_pdf(*[f"Page {n} of the long manual " + "x" * 60 for n in range(40)])
        self.settings.weknora_max_bytes = len(data) - 1
        result = self.upload_parsed("long.pdf", data)
        self.assertEqual(result["status"], "parsed")
        self.assertEqual([u["part_filename"] for u in self.fake.uploads], ["long.md"])
        self.assertLess(self.fake.uploads[0]["size"], len(data))
        self.assertTrue(any("超过解析服务接收的上限" in w and "云平台读出文字" in w for w in result["warnings"]), result["warnings"])

    def test_another_large_document_is_still_refused(self):
        self.settings.weknora_max_bytes = 100
        result = self.upload_parsed("big.md", b"# big\n" * 100)
        self.assertEqual(result["status"], "failed")
        self.assertIn("超过解析服务接收的上限", result["status_detail"])


class ThePdfReader(unittest.TestCase):
    def read(self, data: bytes, **limits):
        import os
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as handle:
            handle.write(data)
        self.addCleanup(os.unlink, handle.name)
        return material_sandbox.extract("pdf", handle.name, material_sandbox.Limits(**limits))

    @unittest.skipUnless(HAS_PYPDF, "needs pypdf")
    def test_pages_become_headed_sections(self):
        facts = self.read(text_pdf("alpha", "", "gamma"))
        self.assertEqual((facts["pages"], facts["empty_pages"], facts["truncated"]), (3, 1, False))
        self.assertEqual(facts["text"], "## 第 1 页\n\nalpha\n\n## 第 3 页\n\ngamma\n\n")

    @unittest.skipUnless(HAS_PYPDF, "needs pypdf")
    def test_a_long_pdf_is_cut(self):
        facts = self.read(text_pdf(*["line " + "y" * 80 for _ in range(30)]), pdf_text_bytes=600)
        self.assertTrue(facts["truncated"])
        self.assertLessEqual(len(facts["text"].encode()), 600)

    @unittest.skipUnless(HAS_PYPDF, "needs pypdf")
    def test_what_is_not_a_pdf_is_refused_not_a_crash(self):
        for data in (b"%PDF-1.4\nnot really\n%%EOF\n", b"plain text", b""):
            with self.subTest(data=data[:12]), self.assertRaises(material_sandbox.ExtractFailed) as failed:
                self.read(data)
            self.assertIn(failed.exception.code, ("pdf_unreadable",))

    @unittest.skipUnless(HAS_PYPDF, "needs pypdf")
    def test_the_child_loads_pypdf_and_nothing_else_from_its_folder(self):
        import subprocess
        import sys
        script = ("import sys\nfor name in ('PIL', 'cryptography', 'Crypto', '_cffi_backend'):\n    sys.modules[name] = None\n"
                  f"sys.path.append({material_sandbox.pdf_library()!r})\nimport pypdf, io\n"
                  "pypdf.PdfReader(io.BytesIO(sys.stdin.buffer.read())).pages[0].extract_text()\n"
                  "print(sorted(m.split('.')[0] for m in sys.modules if sys.modules[m] is not None and "
                  f"getattr(sys.modules[m], '__file__', None) and {material_sandbox.pdf_library()!r} in sys.modules[m].__file__)[-1])")
        done = subprocess.run([sys.executable, "-I", "-S", "-c", script], input=text_pdf("alpha"), capture_output=True)
        self.assertEqual((done.returncode, done.stdout.decode().strip()), (0, "pypdf"), done.stderr.decode()[-400:])

    @unittest.skipUnless(HAS_PYPDF, "needs pypdf")
    def test_characters_that_cannot_be_written_do_not_lose_the_pdf(self):
        facts = self.read(text_pdf("be\\001fore", "after"))
        self.assertIn("be fore", facts["text"])
        self.assertIn("after", facts["text"])

    @unittest.skipUnless(HAS_PYPDF, "needs pypdf")
    def test_a_pdf_gets_the_longer_cpu_time(self):
        seen = {}
        original = material_parse.extract
        material_parse.extract = lambda mode, path, limits: seen.update(mode=mode, cpu=limits.cpu_seconds, wall=limits.wall_seconds) or {"text": "x", "pages": 1}
        self.addCleanup(setattr, material_parse, "extract", original)

        class Settings:
            library_parse_wall_seconds, library_parse_cpu_seconds, library_parse_memory_bytes, library_parse_unpacked_bytes = 120, 60, 1 << 30, 1 << 30

        class Store:
            object_path = staticmethod(lambda org, sha: "/nowhere")
        job = material_parse._Job("m", "o", "document", "queued", 0, 0.0, "", "pdf", 1, "0" * 64, "a.pdf", "")
        material_parse._pdf_text(job, Settings, Store, "why")
        self.assertEqual(seen, {"mode": "pdf", "cpu": 120, "wall": 300})

    def test_a_pdf_over_the_size_limit_is_not_read(self):
        with self.assertRaises(material_sandbox.ExtractFailed) as failed:
            self.read(text_pdf("alpha"), pdf_bytes=10)
        self.assertEqual(failed.exception.code, "too_large")


class PackagesAndModels(ParseCase):
    weknora = False

    def test_a_source_archive_is_kept_not_failed(self):
        result = self.upload_parsed("sdk-main.zip", files.zip_bytes({"sdk-main/README.md": b"# sdk\n", "sdk-main/src/a.py": b"x = 1\n"}))
        self.assertEqual(result["status"], "stored")
        self.assertIn("已保存，可以下载", result["status_detail"])
        self.assertIn("名称、版本", result["status_detail"])
        self.assertEqual(result["missing"][:2], ["名称", "版本"])       # still shown; a person may fill them in

    def test_a_package_that_says_what_it_is_still_waits_for_confirmation(self):
        result = self.upload_parsed("demo.zip", files.zip_bytes({"demo/package.xml": files.package_xml(),
                                                                 "demo/lib/x.so": files.elf(0xB7)}))
        self.assertEqual(result["status"], "parsed")

    def test_a_package_that_cannot_be_opened_still_fails(self):
        self.settings.library_parse_unpacked_bytes = 8 * 1024 * 1024
        result = self.upload_parsed("bomb.tar.gz", files.zero_gzip_members(64))
        self.assertEqual(result["status"], "failed")                   # the parser failed: not "kept"

    def model(self, name: str, data: bytes, **labels) -> dict:
        material = self.upload(self.owner, name, data, kind="model", **labels)
        self.parse_all()
        return self.result(material["id"])

    def test_a_model_with_limits_missing_is_usable_and_says_what_is_missing(self):
        result = self.model("half.urdf", files.URDF_GAPS)
        self.assertEqual(result["status"], "usable")
        self.assertIn("仿真可以直接使用", result["status_detail"])
        self.assertIn("j2", result["status_detail"])
        self.assertIn("仿真里按默认值", result["status_detail"])
        self.assertTrue(result["missing"])

    def test_a_complete_model_is_usable_without_words(self):
        result = self.model("arm.urdf", files.URDF_OK)
        self.assertEqual((result["status"], result["status_detail"]), ("usable", ""))

    def test_a_model_that_cannot_be_read_still_fails(self):
        result = self.model("broken.urdf", b"<robot name='x'><link name='a'>")
        self.assertEqual(result["status"], "failed")

    def test_a_model_stays_usable_after_an_edit_and_under_another_brand(self):
        result = self.model("arm.urdf", files.URDF_OK)
        saved = self.ok(self.put(result["material"]["id"], {"revision": result["revision"], "values": {"robot_name": "renamed"}}))
        self.assertEqual(saved["status"], "usable")
        moved = self.ok(self.client.put(f"/api/v1/library/materials/{result['material']['id']}/product",
                                        json={"vendor": "Other", "model": "X9"}, headers=self.owner["headers"]))
        self.assertEqual(moved["status"], "usable")

    def test_a_urdf_uploaded_as_a_document_still_waits_for_a_person(self):
        result = self.upload_parsed("half.urdf", files.URDF_GAPS)
        self.assertEqual(result["status"], "failed")                   # limits are a reference for safety limits there


class WhatWasParsedBefore(ParseCase):
    def set_status(self, material_id: str, status: str, detail: str = "old words", **job):
        with self.db.transaction() as s:
            material = s.get(Material, material_id)
            material.status, material.status_detail = status, detail
            row = s.get(MaterialParse, material_id)
            for key, value in job.items():
                setattr(row, key, value)

    def test_models_and_packages_are_adopted_without_parsing_again(self):
        model = self.upload(self.owner, "half.urdf", files.URDF_GAPS, kind="model")
        waiting = self.upload(self.owner, "arm.urdf", files.URDF_OK, kind="model", model="B")
        package = self.upload(self.owner, "sdk.zip", files.zip_bytes({"sdk/README.md": b"# sdk\n"}))
        broken = self.upload(self.owner, "broken.urdf", b"<robot name='x'><link name='a'>", kind="model", model="C")
        self.parse_all()
        self.set_status(model["id"], "failed")
        self.set_status(waiting["id"], "parsed", "")
        self.set_status(package["id"], "failed")
        self.assertEqual(material_parse.adopt_readable(self.db), 3)
        self.assertEqual([self.result(m["id"])["status"] for m in (model, waiting, package, broken)],
                         ["usable", "usable", "stored", "failed"])
        self.assertEqual(material_parse.adopt_readable(self.db), 0)     # nothing to do the second time

    @unittest.skipUnless(HAS_PYPDF, "needs pypdf")
    def test_pdfs_the_service_did_not_read_are_parsed_again_once(self):
        self.fake.fail_parse = lambda upload: READER_BROKEN if upload["part_filename"].endswith(".pdf") else ""
        original = material_sandbox.pdf_library
        material_sandbox.pdf_library = lambda: ""                       # as before this issue: nothing reads the words
        result = self.upload_parsed("manual.pdf", text_pdf("Demo driver manual"))
        material_sandbox.pdf_library = original
        self.assertEqual(result["status"], "failed")
        with self.db.transaction() as s:                               # in the words a version before this issue left
            s.get(MaterialParse, result["material"]["id"]).error = "解析服务没有解析出这份文档：" + READER_BROKEN
        notes = self.upload_parsed("notes.md", b"# notes\n" * 30)
        self.assertEqual(material_parse.requeue_unread(self.db), 1)
        self.assertEqual(self.result(result["material"]["id"])["status"], "parsing")
        self.parse_all()
        again = self.result(result["material"]["id"])
        self.assertEqual(again["status"], "parsed")
        self.assertEqual(self.fake.uploads[-1]["part_filename"], "manual.md")
        self.assertEqual(self.result(notes["material"]["id"])["status"], "parsed")
        self.assertEqual(material_parse.requeue_unread(self.db), 0)

    def test_parsing_again_by_hand_does_not_re_arm_it_and_a_new_failure_is_not_taken_up(self):
        self.fake.fail_parse = lambda upload: READER_BROKEN
        original = material_sandbox.pdf_library
        material_sandbox.pdf_library = lambda: ""
        self.addCleanup(setattr, material_sandbox, "pdf_library", original)
        old = self.upload_parsed("old.pdf", text_pdf("Old manual"))
        with self.db.transaction() as s:                               # as a version before this issue left it
            s.get(MaterialParse, old["material"]["id"]).error = "解析服务没有解析出这份文档：" + READER_BROKEN
        self.assertEqual(material_parse.requeue_unread(self.db), 1)
        self.parse_all()
        self.assertEqual(self.result(old["material"]["id"])["status"], "failed")       # still no reader here
        self.assertEqual(material_parse.requeue_unread(self.db), 0)
        self.ok(self.post(f"/library/materials/{old['material']['id']}/parse/retry", {}, self.owner))
        self.parse_all()
        self.assertEqual(material_parse.requeue_unread(self.db), 0)
        new = self.upload_parsed("new.pdf", text_pdf("New manual"))                    # fails with this issue's own words
        self.assertIn("云平台自己读它的文字也没有成功", new["status_detail"])
        self.assertEqual(material_parse.requeue_unread(self.db), 0)

    def test_a_failed_pdf_somebody_edited_is_left_alone(self):
        self.fake.fail_parse = lambda upload: READER_BROKEN
        result = self.upload_parsed("scan.pdf", lib.pdf_bytes())
        self.assertEqual(result["status"], "failed")
        self.ok(self.put(result["material"]["id"], {"revision": result["revision"], "values": {"driver_name": "typed by hand"}}))
        self.assertEqual(material_parse.requeue_unread(self.db), 0)


if __name__ == "__main__":
    unittest.main()
