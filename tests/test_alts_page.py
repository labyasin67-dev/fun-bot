"""Alt Detection page: flags log is compressed and sits below Whitelist (no Discord, no network)."""
from __future__ import annotations
import os, unittest

TEMPLATE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "dashboard", "templates", "alts.html")

class AltsPageTests(unittest.TestCase):
    def setUp(self):
        with open(TEMPLATE, encoding="utf-8") as f:
            self.html = f.read()

    def test_flags_sit_below_whitelist(self):
        self.assertLess(self.html.find("Whitelist"), self.html.find('id="flags"'))
        self.assertLess(self.html.find("Save settings"), self.html.find("Whitelist"))

    def test_flags_are_compressed(self):
        self.assertIn("flags-compact", self.html)
        self.assertIn("signals-compact", self.html)
        self.assertIn("reasons | join(' \u00b7 ')", self.html)
        self.assertNotIn("<ul>", self.html)
        self.assertIn("{{ item.handle }} \u00b7 ID {{ item.user_id }}", self.html)

    def test_flags_still_fully_actionable(self):
        for needle in ('name="q"', 'name="risk"', "pager", 'name="flag_id"',
                       "'kick'", "'ban'", "'timeout'", "'safe'", "csrf_token"):
            self.assertIn(needle, self.html, needle)

    def test_jump_links(self):
        self.assertIn('href="#flags"', self.html)
        self.assertIn("Back to top", self.html)

if __name__ == "__main__":
    unittest.main()
