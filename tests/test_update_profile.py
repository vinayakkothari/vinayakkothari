import re
import shutil
import tempfile
import unittest
from pathlib import Path

import importlib.util

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("up", HERE.parent / "scripts" / "update_profile.py")
up = importlib.util.module_from_spec(spec)
spec.loader.exec_module(up)


def repo(name, created, **kw):
    r = {"name": name, "html_url": f"https://github.com/u/{name}", "description": f"about {name}",
         "topics": ["portfolio"], "fork": False, "archived": False, "created_at": created}
    r.update(kw)
    return r


class UpdateProfileTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        (self.dir / "assets").mkdir()
        shutil.copy(HERE.parent / "README.md", self.dir / "README.md")
        shutil.copy(HERE.parent / "assets" / "terminal.template.svg", self.dir / "assets")
        up.README = self.dir / "README.md"
        up.TEMPLATE = self.dir / "assets" / "terminal.template.svg"
        up.ASSETS = self.dir / "assets"

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_fixture_keeps_only_tagged_own_active_repos(self):
        picked = up.load_fixture(HERE / "fixture.json")
        self.assertEqual(sorted(r["name"] for r in picked), ["recon2b", "throttle"])

    def test_writes_table_and_image_then_is_idempotent(self):
        projects = [repo("alpha", "2026-01-01", headline="fast"), repo("beta", "2026-02-01")]
        self.assertTrue(up.update(projects))
        readme = up.README.read_text()
        self.assertLess(readme.index("[**beta**]"), readme.index("[**alpha**]"), "newest first")
        self.assertIn("| about alpha | fast |", readme)
        self.assertIn("Projects: beta and alpha. Now:", readme)
        images = list(up.ASSETS.glob("terminal-*.svg"))
        self.assertEqual(len(images), 1)
        self.assertIn(f"assets/{images[0].name}", readme)
        svg = images[0].read_text()
        self.assertNotIn("{{", svg)
        self.assertIn('<tspan class="dir">beta/</tspan>', svg)
        self.assertFalse(up.update(projects), "a second run changes nothing")

    def test_new_content_gets_a_new_image_name(self):
        up.update([repo("alpha", "2026-01-01")])
        first = next(up.ASSETS.glob("terminal-*.svg")).name
        up.update([repo("alpha", "2026-01-01"), repo("gamma", "2026-03-01")])
        names = [p.name for p in up.ASSETS.glob("terminal-*.svg")]
        self.assertEqual(len(names), 1, "the old image is removed")
        self.assertNotEqual(first, names[0])

    def test_long_lists_fit_on_one_terminal_line(self):
        projects = [repo(f"project-number-{i}", f"2026-01-{i + 1:02d}") for i in range(12)]
        line = up.project_dirs(up.order(projects))
        visible = re.sub(r"<[^>]+>", "", line)
        self.assertLessEqual(len(visible), up.LINE_CHARS)
        self.assertIn("more", line)

    def test_escapes_table_cells_and_handles_no_projects(self):
        self.assertIn("a \\| b", up.table([repo("x", "2026", description="a | b")]))
        up.update([])
        self.assertIn("Nothing tagged `portfolio` yet", up.README.read_text())


if __name__ == "__main__":
    unittest.main()
