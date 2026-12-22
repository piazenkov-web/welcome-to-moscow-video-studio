import copy
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import factory as f


class ContractTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.review = {"reviewer":"DEMO QA", "reference":"test"}
        self.catalog = {}
        for aid,kind in [("clip","video"),("voice","audio")]:
            p = self.root / aid
            p.write_bytes(aid.encode())
            self.catalog[aid] = dict(path=aid,kind=kind,commercial_use=False,demo_only=True,
                origin="Synthetic test fixture", license="test only",rights_review=self.review)
        self.plan = dict(demo=True,paid_api_budget=0,publication=False,episodes=[
            dict(id="test-1",story_id="story-1",title="Test",locale="ru",scenes=[
                dict(clip="clip",voice="voice",seconds=8,text="Проверка",role="Mr. Welcome"),
                dict(clip="clip",voice="voice",seconds=8,text="Вторая сцена",role="Mr. Happy")])])
        self.day="2026-12-22"
    def tearDown(self):
        self.temp.cleanup()
    def prepare(self):
        f.write_json(self.root/"plan.json",self.plan)
        f.write_json(self.root/"catalog.json",self.catalog)
        return f.prepare(self.root/"plan.json",self.root/"catalog.json",self.day)
    def test_idempotent(self):
        e=self.prepare(); q=f.Queue(self.root/"out")
        q.plan(self.day,e); q.plan(self.day,e)
        self.assertEqual(len(q.rows(self.day)),1)
        self.assertEqual(q.report(self.day)["paid_api_spend"],0)
        q.db.close()
    def test_duplicate_story_and_dialogue(self):
        e=copy.deepcopy(self.plan["episodes"][0]); e["id"]="test-2"
        self.plan["episodes"].append(e)
        with self.assertRaisesRegex(ValueError,"Duplicate"): self.prepare()
        e["story_id"]="other"
        with self.assertRaisesRegex(ValueError,"Repeated"): self.prepare()
    def test_paid_and_publication_fail_closed(self):
        self.plan["paid_api_budget"]=1
        with self.assertRaises(ValueError): self.prepare()
        self.plan["paid_api_budget"]=0; self.plan["publication"]=True
        with self.assertRaises(ValueError): self.prepare()
    def test_no_unconfirmed_cta(self):
        self.plan["episodes"][0]["cta"]="Join"
        with self.assertRaisesRegex(ValueError,"confirmed registration"): self.prepare()
    def test_review_required(self):
        self.plan["demo"]=False
        with self.assertRaisesRegex(ValueError,"native-language review"): self.prepare()
    def test_asset_change(self):
        e=self.prepare()[0]
        (self.root/"clip").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"Asset changed"): f.verify_asset(e["scenes"][0]["clip"])
    def test_path_escape(self):
        self.catalog["clip"]["path"]="../escape"
        with self.assertRaisesRegex(ValueError,"outside catalog"): self.prepare()
    def test_revision_and_cross_day_reuse(self):
        q=f.Queue(self.root/"out"); e=self.prepare(); q.plan(self.day,e)
        self.plan["episodes"][0]["title"]="Changed"
        with self.assertRaisesRegex(ValueError,"different revision"): q.plan(self.day,self.prepare())
        self.plan["episodes"][0]["title"]="Test"; self.plan["episodes"][0]["id"]="new-id"
        with self.assertRaisesRegex(ValueError,"already queued"): q.plan("2026-12-23",self.prepare())
        q.db.close()
    def test_approval_demo_block(self):
        q=f.Queue(self.root/"out"); q.plan(self.day,self.prepare())
        q.db.execute("UPDATE jobs SET status='qa_passed'"); q.db.commit()
        with self.assertRaisesRegex(ValueError,"DEMO"): f.approve(q,"test-1","reviewer")
        q.db.close()
    def test_repeated_utm_replaced(self):
        url=f.registration_link("https://example.test/club?foo=1&utm_content=old","new","zh")
        self.assertIn("foo=1",url); self.assertIn("utm_content=new",url); self.assertNotIn("old",url)
    def test_30_cap(self):
        for i in range(1,31):
            e=copy.deepcopy(self.plan["episodes"][0])
            e.update(id=f"test-{i+1}",story_id=f"story-{i+1}")
            e["scenes"][0]["text"]=f"Unique {i}"
            self.plan["episodes"].append(e)
        with self.assertRaisesRegex(ValueError,"1–30"): self.prepare()

    def test_daily_plan_30_and_idempotence(self):
        original = self.plan["episodes"][0]
        self.plan["episodes"] = []
        for i in range(30):
            e=copy.deepcopy(original)
            e.update(id=f"test-{i}",story_id=f"story-{i}")
            e["scenes"][0]["text"]=f"Unique test {i}"
            self.plan["episodes"].append(e)
        q=f.Queue(self.root/"out"); episodes=self.prepare()
        q.plan(self.day,episodes); q.plan(self.day,episodes)
        self.assertEqual(len(q.rows(self.day)),30)
        q.db.close()
    def test_retry_limit(self):
        q=f.Queue(self.root/"out"); q.plan(self.day,self.prepare())
        with patch.object(f,"render",side_effect=RuntimeError("test failure")) as mocked:
            self.assertEqual(f.run_day(q,self.day,1,2),1)
            self.assertEqual(f.run_day(q,self.day,1,2),1)
            self.assertEqual(f.run_day(q,self.day,1,2),0)
            self.assertEqual(mocked.call_count,2)
        self.assertEqual(q.rows(self.day)[0]["attempts"],2)
        q.db.close()
    def test_metrics_reject_demo(self):
        q=f.Queue(self.root/"out"); q.plan(self.day,self.prepare())
        csv=self.root/"m.csv"
        csv.write_text("episode_id,platform,post_id,snapshot,source_reference,views\ntest-1,test,post,2026-12-22T00:00:00+00:00,test,3\n")
        with self.assertRaisesRegex(ValueError,"approved, non-DEMO"): f.import_metrics(q,csv)
        self.assertEqual(f.metrics_report(q)["latest_per_post"],[])
        q.db.close()
    def test_piper_cache_mocked(self):
        model=self.root/"voice.onnx"
        model.write_bytes(b"test model")
        Path(str(model)+".json").write_text("{}")
        piper=self.root/"piper"
        piper.write_bytes(b"mock executable")
        a=f.resource(dict(kind="piper",path=model.name,origin="fixture",license="test",
            rights_review=self.review,demo_only=True),self.root,"piper",True)
        cache=self.root/"cache";cache.mkdir()
        def fake_command(*args,**kwargs):
            Path(args[-1]).write_bytes(b"mock wav")
        with patch.object(f.shutil,"which",return_value=str(piper)), patch.object(f,"command",side_effect=fake_command) as mocked, patch.object(f,"duration",return_value=1):
            first=f.voice_file(a,"test",cache)
            self.assertEqual(first,f.voice_file(a,"test",cache))
            self.assertEqual(mocked.call_count,1)
            self.assertNotEqual(first,f.voice_file(a,"new text",cache))
            self.assertEqual(mocked.call_count,2)


if __name__=="__main__":
    unittest.main()
