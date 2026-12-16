import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import plan2dxf as p


class PlanTests(unittest.TestCase):
    def test_single_room_outline(self):
        lines = p.wall_outline(*p.wall_cells(p.parse("wall 100\nroom A 0 0 1000 1000")))
        self.assertEqual(len(lines), 8)

    def test_example_builds(self):
        source = (ROOT / "examples" / "apartment.txt").read_text(encoding="utf-8")
        dxf = p.to_dxf(p.build(p.parse(source)))
        self.assertTrue(dxf.endswith("EOF\n"))
        self.assertIn("18.90 m2", dxf)
        dxf.encode("ascii")

    def test_errors(self):
        for bad in ("room A 0 0 10 10\nroom B 5 5 10 10",
                    "room A 0 0 1000 1000\ndoor A north 500 900",
                    "room A 0 0 1000 1000\ndoor B north 0 500",
                    "wall -1", "nonsense", ""):
            with self.subTest(bad=bad), self.assertRaises(p.PlanError):
                p.parse(bad)


if __name__ == "__main__":
    unittest.main()
