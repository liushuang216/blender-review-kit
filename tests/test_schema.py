"""Plain-Python checks for the portable review format, including older projects."""

import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender_review_kit"))
import schema


class DocumentTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(
            id=1,
            text="回看",
            scene="Scene",
            target="",
            status="open",
            start=1,
            focus=1.5,
            end=2,
            ink=[],
            refs=[],
            replies=[],
            view=None,
        )
        self.doc = dict(format=schema.FORMAT, project="test", rev=2, serial=1, notes=[self.row])

    def test_legacy(self):
        self.row["refs"] = [
            dict(name="动作", video=True, start=0.0, end=0.0, path="media/clip.mp4")
        ]
        self.row["trail"] = dict(
            frames=[1, 2], before=[[0, 0, 0], [1, 0, 0]], after=[[0, 0, 0], [2, 0, 0]]
        )
        original = copy.deepcopy(self.doc)
        self.assertEqual(schema.validate(json.loads(json.dumps(self.doc))), original)
        self.assertEqual(list(schema.resources(self.doc)), ["media/clip.mp4"])
        self.row["more_trails"] = [dict(self.row["trail"], after=[])]
        with self.assertRaises(ValueError):
            schema.validate(self.doc)

    def test_identity(self):
        self.doc["notes"].append(copy.deepcopy(self.row))
        with self.assertRaises(ValueError):
            schema.validate(self.doc)

    def test_media(self):
        for bad in (
            "/tmp/image.png",
            "media//clip.mov",
            "media\\clip.png",
            "media/../draft.jpg",
            "media/a.png:aux",
            "media/./other.jpg",
            "file.mp4",
            "media/something.py",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                schema.media_path(bad)
        self.row["snapshot"] = "media/示例.png"
        schema.validate(self.doc)
        self.assertEqual(list(schema.resources(self.doc)), ["media/示例.png"])

    def test_frame(self):
        for f in [True, 0, 3, "1", float("inf"), float("nan")]:
            self.row["focus"] = f
            with self.subTest(f=f), self.assertRaises(ValueError):
                schema.validate(self.doc)

    def test_time(self):
        schema.clip_times(0, 0, 3)
        schema.clip_times(0, 3, 3)
        for a, b in ((-1, 2), (2, 1), (3, 0), (1, 3.1), (1, 1), (float("nan"), 0)):
            with self.subTest(a=a, b=b), self.assertRaises(ValueError):
                schema.clip_times(a, b, 3)

    def test_malformed(self):
        for doc in [
            None,
            [],
            {},
            dict(self.doc, rev=True),
            dict(self.doc, notes=[None]),
            dict(self.doc, notes=[dict(self.row, ink=[{"kind": "pen", "points": []}])]),
            dict(self.doc, notes=[dict(self.row, snapshot="media/clip.mp4")]),
        ]:
            with self.subTest(doc=doc), self.assertRaises(ValueError):
                schema.validate(doc)


if __name__ == "__main__":
    unittest.main()
