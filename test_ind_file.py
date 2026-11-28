#!/usr/bin/env python3
"""Tests for the industry file format and the editor's safe-save behaviour."""

import tempfile
import unittest
from pathlib import Path

import ind_file
from run8industryEditor import SaveConflict, assign_shades, open_industry_file, save_industry_file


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


if __name__ == "__main__":
    unittest.main()
