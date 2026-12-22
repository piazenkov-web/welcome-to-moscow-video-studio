import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import review_dashboard as d


class ReviewDashboardTests(unittest.TestCase):
    def test_hash_and_candidates(self):
        self.assertEqual(d.dhash(bytes(range(72))),0)
        self.assertEqual(d.dhash(bytes(reversed(range(72)))),2**64-1)
        a={"sha256":"a","fingerprint":[0]*5}
        self.assertEqual(d.compare(a,dict(a)),"exact")
        self.assertEqual(d.compare(a,{"sha256":"b","fingerprint":[255]*5}),"visual_candidate")
        self.assertIsNone(d.compare(a,{"sha256":"c","fingerprint":[2**64-1]*5}))
        self.assertIsNone(d.compare(a,{"sha256":"d"}))

    def test_cache_and_content_change(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            a=root/"a.mp4"; b=root/"b.mp4"
            a.write_bytes(b"same");b.write_bytes(b"same")
            fake={"qa":{"technical":"not_passed"},"fingerprint":[0]*5}
            with patch.object(d,"inspect",return_value=fake) as inspect:
                rows,pairs,cache,reused=d.scan([root],{})
                self.assertEqual((len(rows),len(pairs),reused,inspect.call_count),(2,1,1,1))
                self.assertEqual(pairs[0]["kind"],"exact")
                self.assertEqual(d.scan([root],cache)[3],2)
                b.write_bytes(b"changed")
                self.assertEqual(d.scan([root],cache)[3],1)
                self.assertEqual(inspect.call_count,2)

    def test_readonly_queue_and_html_escape(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); path=root/"factory.sqlite3"
            with sqlite3.connect(path) as con:
                con.execute("CREATE TABLE jobs(id,day,status,attempts,error,payload)")
                con.execute("INSERT INTO jobs VALUES(?,?,?,?,?,?)",
                            ("<script>","2026-12-23","failed",1,"<bad>",json.dumps({"demo":True})))
            before=path.read_bytes()
            jobs=d.jobs(root)
            self.assertEqual(before,path.read_bytes())
            self.assertTrue(jobs[0]["demo"])
            page=d.report_html({"media":[],"duplicate_pairs":[],"jobs":jobs,
                "generated":"now","technical_passed":0,"cache_hits":0},root)
            self.assertIn("&lt;script&gt;",page)
            self.assertNotIn("<script>",page)
            self.assertIn("DEMO",page)


if __name__=="__main__":
    unittest.main()
