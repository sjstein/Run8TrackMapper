#!/usr/bin/env python3
"""Tests for the industry file format and the editor's safe-save behaviour."""

import tempfile
import unittest
from pathlib import Path

import ind_file
from run8industryEditor import (SaveConflict, assign_shades, open_industry_file,
                                save_industry_file, verify_industries)


def sample_doc():
    return {"version": 1, "industries": [{
        "reserved": 1, "name": "Ace Warehouse", "local_name": "LSB1", "tag": "ACE", "blocks": 1,
        "tracks": [{"reserved": 1, "route": 150, "section": 42, "direction": 2}],
        "producers": [{"version": 2, "car_type": 5, "empties": 0, "hours": 24, "capacity": 3,
                       "tags": ["ATL NOL", "Ünï"], "filters": ["R8_Car One.xml"]}],
    }]}


class FormatTests(unittest.TestCase):
    def test_round_trip(self):
        doc = sample_doc()
        data = ind_file.dumps(doc)
        self.assertEqual(ind_file.loads(data), doc)
        self.assertEqual(ind_file.dumps(ind_file.loads(data)), data)

    def test_string_encoding_matches_r8lib(self):
        from r8lib import encode_run8string
        self.assertEqual(ind_file._string("Ace 1")[4:], bytes(encode_run8string("Ace 1")))

    def test_version_1_rule_has_no_filter_list(self):
        doc = sample_doc()
        rule = doc["industries"][0]["producers"][0]
        rule.update(version=1, filters=[])
        legacy = ind_file.dumps(doc)
        self.assertEqual(ind_file.loads(legacy), doc)
        rule["filters"] = ["a.xml"]   # adding a filter upgrades the record
        upgraded = ind_file.loads(ind_file.dumps(doc))
        self.assertEqual(upgraded["industries"][0]["producers"][0]["version"], 2)

    def test_bad_data_is_rejected(self):
        data = ind_file.dumps(sample_doc())
        for bad in (data[:-3], data + b"\0", b"\x07\0\0\0\0\0\0\0", b""):
            with self.assertRaises(ind_file.IndFileError):
                ind_file.loads(bad)
        doc = sample_doc()
        doc["industries"][0]["producers"][0]["hours"] = 2 ** 40
        with self.assertRaises(ind_file.IndFileError):
            ind_file.dumps(doc)


class SaveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "Config.ind"
        self.path.write_bytes(ind_file.dumps(sample_doc()))
        self.original = self.path.read_bytes()

    def tearDown(self):
        self.temp.cleanup()

    def test_save_keeps_backups(self):
        opened = open_industry_file(str(self.path))
        doc = opened["doc"]
        doc["industries"][0]["name"] = "First edit"
        first = save_industry_file(str(self.path), doc, opened["mtime"])
        first_bytes = self.path.read_bytes()
        doc["industries"][0]["name"] = "Second edit"
        save_industry_file(str(self.path), doc, first["mtime"])
        self.assertEqual(Path(str(self.path) + ".orig").read_bytes(), self.original)
        self.assertEqual(Path(str(self.path) + ".bak").read_bytes(), first_bytes)

    def test_conflicts_need_force(self):
        with self.assertRaises(SaveConflict):          # existing file never opened
            save_industry_file(str(self.path), sample_doc())
        with self.assertRaises(SaveConflict):          # changed on disk
            save_industry_file(str(self.path), sample_doc(), mtime="0")
        save_industry_file(str(self.path), sample_doc(), mtime="0", force=True)

    def test_invalid_input_leaves_file_alone(self):
        with self.assertRaises(ValueError):
            save_industry_file(str(self.path.with_suffix(".txt")), sample_doc())
        with self.assertRaises(ind_file.IndFileError):
            save_industry_file(str(self.path), {"industries": [{}]}, force=True)
        self.assertEqual(self.path.read_bytes(), self.original)


class ShadeTests(unittest.TestCase):
    def test_touching_sections_differ(self):
        paths = {1: [[(0, 0), (10, 0)]], 2: [[(10, 0), (20, 0)]], 3: [[(20.5, 0), (30, 0)]],
                 4: [[(10, 0), (20, 5)]]}
        shades = assign_shades(paths)
        for a, b in ((1, 2), (1, 4), (2, 4), (2, 3)):
            self.assertNotEqual(shades[a], shades[b])


class VerifyTests(unittest.TestCase):
    # 1 -- [10] -- 2 (leg 0, straight)        10's leg 1 leads to switch 11,
    #         \-- [11] -- 3 (leg 0)           whose routes lead to 3 and 4.
    #                 \-- 4 (leg 1)
    TOPOLOGY = {7: {
        10: {"sides": [[1], [2], [11]], "diverging": [False, True]},
        11: {"sides": [[10], [3], [4]], "diverging": [False, True]},
    }}

    def check(self, *entries):
        tracks = [{"route": 7, "section": s, "direction": d} for s, d in entries]
        return {i["section"]: i["problem"]
                for i in verify_industries([{"tracks": tracks}], self.TOPOLOGY)}

    def test_lined_switch_passes(self):
        self.assertEqual(self.check((1, 0), (10, 1), (2, 0)), {})

    def test_missing_and_wrong_route(self):
        self.assertIn("not listed", self.check((1, 0), (2, 0))[10])
        self.assertIn("Listed diverging", self.check((1, 0), (10, 2), (2, 0))[10])

    def test_both_routes(self):
        self.assertIn("only straight", self.check((1, 0), (10, 0), (2, 0), (11, 0), (3, 0))[10])
        self.assertEqual(self.check((1, 0), (10, 0), (10, 2), (2, 0), (11, 0), (3, 0)), {})

    def test_back_to_back_switches_are_followed(self):
        problems = self.check((1, 0), (4, 0))
        self.assertEqual(sorted(problems), [10, 11])
        self.assertIn("diverging", problems[10])

    def test_track_butting_up_to_a_switch(self):
        self.assertIn("butts up to the switch", self.check((1, 0))[10])      # points side
        self.assertIn("straight route, but the switch is not listed", self.check((2, 0))[10])
        self.assertIn("listed diverging", self.check((2, 0), (10, 2))[10])
        self.assertEqual(self.check((2, 0), (10, 0)), {})
        self.assertNotIn(10, self.check((1, 0), (10, 2)))                   # either route
        # a listed switch is industry track too, on its listed route only
        self.assertEqual(sorted(self.check((10, 2))), [11])
        self.assertEqual(self.check((10, 0)), {})

    def test_both_legs_without_points_need_only_one_listing(self):
        self.assertIn("butts up to the switch", self.check((3, 0), (4, 0))[11])
        self.assertNotIn(11, self.check((3, 0), (4, 0), (11, 0)))

    def test_distant_track_alone_is_not_reported(self):
        self.assertEqual(sorted(self.check((3, 0))), [11])

    def test_unknown_route_is_skipped(self):
        self.assertEqual(verify_industries(
            [{"tracks": [{"route": 99, "section": 1, "direction": 0}]}], self.TOPOLOGY), [])


if __name__ == "__main__":
    unittest.main()
