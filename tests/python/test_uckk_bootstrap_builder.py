"""Engine-only checks. The separate packaged-instance tests stay mandatory."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


def load_builder():
    source = Path(__file__).resolve().parents[2] / "05_TOOLS" / "Build-UckkBootstrapManifest.py"
    spec = importlib.util.spec_from_file_location("uckk_bootstrap_builder", source)
    assert spec and spec.loader
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    return builder


builder = load_builder()


def synthetic_tree():
    entries = []

    def add(kind, ref, parent):
        entries.append({
            "kind": kind,
            "kristal_ref": ref,
            "title": ref,
            "parent_kristal_ref": parent,
            "path": f"local/uckk/atlas/kristals/{ref}.json",
        })

    add("university", "uni", None)
    for v in range(10):
        add("voie", f"v{v}", "uni")
        for c in range(10):
            add("course", f"v{v}-c{c}", f"v{v}")
    return entries


class UckkTopology(unittest.TestCase):
    def setUp(self):
        self.entries = synthetic_tree()

    def test_builder_loads_an_out_of_order_complete_tree_and_rejects_bad_counts(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            document = {
                "root_kristal_ref": "uni",
                "entries": self.entries[::-1],
                "counts": {
                    "total_kristals": 111, "university_kristals": 1,
                    "voie_kristals": 10, "course_kristals": 100,
                },
            }
            for item in self.entries:
                ref = item["kristal_ref"]
                stub = {
                    "kristal_id": ref,
                    "kind": item["kind"],
                    "target": {"portable_contract": "kristal_state/6.0", "kristall_baseline": "7.0.0-draft.3.2"},
                }
                (root / f"{ref}.json").write_text(json.dumps(stub), encoding="utf-8")
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps(document), encoding="utf-8")
            items, _ = builder.build_kristals(root)
            self.assertEqual(len(items), 111)
            self.assertEqual(len({row["catalog_uuid"] for row in items}), 111)
            self.assertTrue(all(row["kristal_ref"] != row["media_uuid"] != row["catalog_uuid"] for row in items))
            document["counts"]["course_kristals"] = 99
            manifest.write_text(json.dumps(document), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "count mismatch"):
                builder.build_kristals(root)

    def test_same_total_with_unbalanced_branches_is_rejected(self):
        self.entries[2]["parent_kristal_ref"] = "v1"
        with self.assertRaisesRegex(ValueError, "ten courses each"):
            builder.validate_topology(self.entries, "uni")

    def test_root_and_parent_kinds_are_checked(self):
        for index, wrong in ((0, "v0"), (1, "v0"), (2, "uni"), (2, None), (2, "v0-c0"), (2, "absent")):
            with self.subTest(index=index, wrong=wrong):
                entries = synthetic_tree()
                entries[index]["parent_kristal_ref"] = wrong
                with self.assertRaises(ValueError):
                    builder.validate_topology(entries, "uni")
        with self.assertRaisesRegex(ValueError, "university root"):
            builder.validate_topology(self.entries, "elsewhere")

    def test_ambiguous_identifiers_are_rejected(self):
        for value in ("v0-c1", " v0-c0", None, ""):
            with self.subTest(value=value):
                self.entries[2]["kristal_ref"] = value
                with self.assertRaisesRegex(ValueError, "kristal_ref"):
                    builder.validate_topology(self.entries, "uni")
