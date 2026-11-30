"""Issue #98 (cloud side): brands and models are kept by their full names and found in any spelling.

The owner's rule: no short spellings such as ``zs``; every brand and model is shown by its full name. The table
of names and other spellings is ``neuxmind_spec.product_names``."""
from __future__ import annotations

import parse_support as files
from test_material_parse import ParseCase

from neuxmind_cloud import skill_store
from neuxmind_cloud.library_models import Material


class FullNames(ParseCase):
    weknora = False

    def test_an_upload_under_a_short_spelling_is_kept_by_the_full_names(self):
        material = self.upload(self.owner, "dog.urdf", files.URDF_OK, vendor="zs", model="L2U")
        self.assertEqual((material["vendor"], material["model"]), ("智身科技", "钢镚 L2-U"))

    def test_the_same_file_under_two_spellings_of_one_brand_and_model_is_one_material(self):
        self.upload(self.owner, "dog.urdf", files.URDF_OK, vendor="智身科技", model="钢镚 L2-U")
        self.error(self.start_raw(self.owner, "dog.urdf", files.URDF_OK, vendor="ZSIBOT", model="l2 ultra"), 409, "material_exists")

    def test_the_list_finds_a_brand_and_model_in_any_spelling(self):
        material = self.upload(self.owner, "dog.urdf", files.URDF_OK, vendor="智身科技", model="钢镚 L2-U")
        self.upload(self.owner, "other.urdf", files.URDF_OK, vendor="智身科技", model="钢镚 L2-W")
        for query in ("vendor=zs&model=L2U", "vendor=%E6%99%BA%E8%BA%AB&model=L2%20Ultra", "vendor=ZSibot&model=%E9%92%A2%E9%95%9A%20L2-U"):
            listed = self.ok(self.get("/library/materials?" + query, self.owner))["materials"]
            self.assertEqual([m["id"] for m in listed], [material["id"]], query)
        both = self.ok(self.get("/library/materials?vendor=zs", self.owner))["materials"]
        self.assertEqual(len(both), 2)

    def test_a_row_stored_under_a_short_spelling_before_is_still_found_by_the_full_names(self):
        material = self.upload(self.owner, "dog.urdf", files.URDF_OK, vendor="智身科技", model="钢镚 L2-U")
        with self.db.transaction() as s:
            row = s.get(Material, material["id"])
            row.vendor, row.model = "zs", "L2U"
        listed = self.ok(self.get("/library/materials?vendor=%E6%99%BA%E8%BA%AB%E7%A7%91%E6%8A%80&model=%E9%92%A2%E9%95%9A%20L2-U", self.owner))["materials"]
        self.assertEqual([m["id"] for m in listed], [material["id"]])

    def test_a_brand_that_is_not_listed_stays_as_written_and_is_matched_without_case(self):
        material = self.upload(self.owner, "arm.urdf", files.URDF_OK, vendor="Acme Robotics", model="Go-7")
        self.assertEqual((material["vendor"], material["model"]), ("Acme Robotics", "Go-7"))
        listed = self.ok(self.get("/library/materials?vendor=acme%20robotics&model=GO-7", self.owner))["materials"]
        self.assertEqual([m["id"] for m in listed], [material["id"]])


class SkillProducts(ParseCase):
    weknora = False

    def test_a_request_names_the_brand_and_model_in_full(self):
        self.assertEqual(skill_store._product({"vendor": " ZS ", "model": "l2u"}), {"vendor": "智身科技", "model": "钢镚 L2-U"})
        self.assertEqual(skill_store._product({"vendor": "Acme", "model": "X1"}), {"vendor": "Acme", "model": "X1"})

    def test_a_release_from_before_under_a_short_spelling_is_the_same_brand_and_model(self):
        self.assertTrue(skill_store._same_product({"vendor": "智身科技", "model": "钢镚 L2-U"}, {"vendor": "zs", "model": "L2U"}))
        self.assertFalse(skill_store._same_product({"vendor": "智身科技", "model": "钢镚 L2-U"}, {"vendor": "zs", "model": "L2-W"}))
        self.assertFalse(skill_store._same_product(None, {"vendor": "zs", "model": "L2U"}))
        self.assertTrue(skill_store._same_product(None, None))
