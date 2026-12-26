from collections import Counter
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build import catalog, clips


class StudyMaterials(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = catalog()
        cls.groups = cls.data["sections"]
        cls.items = [item for group in cls.groups for item in group["sentences"]]

    def test_coverage(self):
        self.assertEqual(len(self.groups), 36)
        self.assertEqual(len({s["title"] for s in self.groups}), 36)
        self.assertTrue(all(len(s["sentences"]) == 10 for s in self.groups))
        self.assertEqual(Counter(s["area"] for s in self.groups for _ in s["sentences"]), {
            "渡航・到着": 40, "住生活": 40, "医療・健康": 50, "金融・契約": 40,
            "食生活・買い物": 40, "大学生活": 50, "人間関係": 40,
            "トラブル対応": 30, "コミュニケーション": 30,
        })
        self.assertEqual([i["id"] for i in self.items], [f"S{n:03}" for n in range(1, 361)])

    def test_dialogues(self):
        for field in ["english", "japanese", "prompt"]:
            self.assertEqual(len({i[field] for i in self.items}), 360)
        for i in self.items:
            for field in ["japanese", "translation", "note", "role"]:
                self.assertRegex(i[field], r"[ぁ-んァ-ヶ一-龥]", i["id"])
            for field in ["english", "prompt"]:
                self.assertRegex(i[field], r"[.?!]$", i["id"])
                self.assertNotRegex(i[field], r"[ぁ-んァ-ヶ一-龥]", i["id"])
            self.assertNotEqual(i["english"], i["prompt"])

    def test_recordings(self):
        paths = [p for p, voice, text in clips(self.data)]
        self.assertEqual(len(set(paths)), 1440)
        self.assertEqual(set(paths), set((ROOT / "audio").glob("*.mp3")))
        for path in paths:
            self.assertGreater(path.stat().st_size, 1024)
