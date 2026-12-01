import unittest
from datetime import datetime
from scripts import sync_draws as sync


class DrawSyncTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 1, 10, 0, tzinfo=sync.ZONE)
        self.old = sync.build_record("26136", "2026-11-28", [1,12,24,28,32], [1,8], "old")
        self.new = sync.build_record("26137", "2026-11-30", [1,6,10,17,26], [2,5], "official")
        self.existing = {"26136": self.old}

    def test_provincial_table_strictly_reads_result_rows(self):
        html = """<table><tr><th>发布日期</th><th>期号</th><th>开奖号码</th><th>详细</th></tr>
        <tr><td>2026-11-30</td><td>26137</td><td><span>01</span> 06 10 17 26 02 05</td><td>详细</td></tr>
        <tr><td>2026-11-28</td><td>26136</td><td>01 12 24 28 32 01 08</td><td>详细</td></tr></table>"""
        parsed = sync.parse_provincial(html, sync.PROVINCIAL_URLS[0])
        self.assertEqual(sync.fingerprint(parsed["26137"]), sync.fingerprint(self.new))
        self.assertEqual(len(parsed), 2)
        with self.assertRaises(ValueError):
            sync.parse_provincial(html.replace("01</span> 06", "01</span> 01"), sync.PROVINCIAL_URLS[0])
        with self.assertRaises(ValueError):
            sync.parse_provincial("<html>26137 01 06 10 17 26 02 05</html>", sync.PROVINCIAL_URLS[0])

    def test_recovery_appends_and_preserves_old_record(self):
        merged, _, blocked = sync.merge_recent(self.existing, [("official", {"26137": self.new}, True)], self.now)
        self.assertFalse(blocked)
        self.assertEqual(merged["26136"], self.old)
        self.assertEqual(merged["26137"], self.new)
        self.assertFalse(sync.due(merged["26137"], self.now))
        self.assertTrue(sync.due(self.old, self.now))

    def test_mirror_alone_cannot_advance(self):
        merged, _, blocked = sync.merge_recent(self.existing, [("mirror", {"26137": self.new}, False)], self.now)
        self.assertEqual(merged, self.existing)
        self.assertTrue(blocked)

    def test_conflict_blocks_and_never_rewrites(self):
        wrong = {**self.new, "front": "02 06 10 17 26"}
        merged, _, blocked = sync.merge_recent(self.existing, [("official", {"26137": self.new}, True), ("mirror", {"26137": wrong}, False)], self.now)
        self.assertEqual(merged, self.existing)
        self.assertTrue(blocked)
        wrong_old = {**self.old, "front": "02 12 24 28 32"}
        merged, _, blocked = sync.merge_recent(self.existing, [("official", {"26136": wrong_old, "26137": self.new}, True)], self.now)
        self.assertEqual(merged, self.existing)
        self.assertTrue(blocked)

    def test_gap_and_future_draw_blocked(self):
        future = {**self.new, "issue": "26138", "date": "2026-12-02"}
        merged, _, blocked = sync.merge_recent(self.existing, [("official", {"26138": future}, True)], self.now)
        self.assertEqual(merged, self.existing)
        self.assertTrue(blocked)
        before_draw = datetime(2026,11,30,21,0,tzinfo=sync.ZONE)
        merged, _, blocked = sync.merge_recent(self.existing, [("official", {"26137": self.new}, True)], before_draw)
        self.assertEqual(merged, self.existing)
        self.assertTrue(blocked)

    def test_grace_period(self):
        self.assertFalse(sync.due(self.old, datetime(2026,11,30,22,29,tzinfo=sync.ZONE)))
        self.assertTrue(sync.due(self.old, datetime(2026,11,30,22,30,tzinfo=sync.ZONE)))


if __name__ == "__main__":
    unittest.main()
