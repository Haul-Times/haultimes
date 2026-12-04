"""Tests for Instagram posting (no network)."""
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import instagram as ig  # noqa: E402

NOW = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)  # 10 AM Eastern
SUMMARY = "FMCSA finalized the broker bond rule on Tuesday. It takes effect in 60 days. Carriers must comply."


def story(i="a1"):
    return {"id": i, "slug": i, "title": "FMCSA finalizes broker bond rule", "orig_title": "FMCSA finalizes broker bond rule",
            "source": "FreightWaves", "status": "ok", "importance": 80, "category": "regs", "labels": [],
            "summary": SUMMARY, "published": NOW.isoformat(), "link": "https://e.com/1"}


class FakeClient:
    host = "https://graph.facebook.com/v25.0"

    def __init__(self, status="FINISHED"):
        self.created, self.published, self.code = [], [], status

    def create(self, item, url):
        self.created.append((item["kind"], url, item["caption"]))
        return "C%d" % len(self.created)

    def status(self, c):
        return self.code

    def check(self):
        return {"username": "haultimesnews"}

    def publish(self, c):
        self.published.append(c)
        return "M" + c


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.data, self.site = os.path.join(self.tmp, "data"), os.path.join(self.tmp, "site")
        os.makedirs(self.data)
        os.makedirs(self.site)
        self.files = {}
        self.p = [mock.patch.object(common, "DATA", self.data), mock.patch.object(common, "SITE", self.site),
                  mock.patch.object(ig, "load_json", side_effect=lambda n, d: self.files.get(n, d)),
                  mock.patch.object(ig, "save_json", side_effect=lambda n, v: self.files.__setitem__(n, v)),
                  mock.patch.object(ig, "settings", return_value=dict(ig.DEFAULTS)),
                  mock.patch.object(ig.so, "load_config", return_value={"site_url": "https://haultimes.com"})]
        for x in self.p:
            x.start()
        self.files["social_facebook.json"] = {"items": {"x": {"story_id": "a1", "status": "posted",
                                                             "posted_at": (NOW - timedelta(minutes=20)).isoformat()}}}

    def tearDown(self):
        for x in self.p:
            x.stop()
        shutil.rmtree(self.tmp)


class TwoRunFlow(Base):
    def test_queue_then_publish_when_live(self):
        c = FakeClient()
        st = ig.run(NOW, client=c, live=lambda u: False, stories=[story()])
        self.assertEqual(len(st["pending"]), 1)
        self.assertTrue(os.path.exists(os.path.join(self.data, "ig", "s-a1.jpg")))
        self.assertTrue(os.path.exists(os.path.join(self.site, "ig", "s-a1.jpg")))
        self.assertEqual(c.created, [], "not live yet: nothing sent to Instagram")
        st = ig.run(NOW + timedelta(minutes=10), client=c, live=lambda u: True, stories=[story()])
        self.assertEqual(c.created[0][1], "https://haultimes.com/ig/s-a1.jpg")
        cap = c.created[0][2]
        self.assertIn("link in bio", cap)
        self.assertNotIn("https://", cap)
        self.assertLessEqual(len([w for w in cap.split() if w.startswith("#")]), 5)
        self.assertEqual(st["pending"], [])
        self.assertIn("posted_at", st["done"]["s-a1"])

    def test_not_posted_twice(self):
        c = FakeClient()
        ig.run(NOW, client=c, live=lambda u: True, stories=[story()])
        ig.run(NOW + timedelta(minutes=10), client=c, live=lambda u: True, stories=[story()])
        ig.run(NOW + timedelta(hours=3), client=c, live=lambda u: True, stories=[story()])
        self.assertEqual(len(c.published), 1)

    def test_house_posts_not_mirrored_but_own_pick_works(self):
        self.files["social_facebook.json"]["items"]["x"]["house"] = "border"
        low = dict(story(), importance=40)
        st = ig.run(NOW, client=FakeClient(), live=lambda u: True, stories=[low])
        self.assertEqual(st["pending"], [], "below Instagram's own threshold")
        st = ig.run(NOW, client=FakeClient(), live=lambda u: True, stories=[story()])
        self.assertEqual(st["pending"][0]["key"], "s-a1", "important recent story picked without Facebook")
        self.assertEqual(st["account"], "haultimesnews")

    def test_night_hours_wait(self):
        st = ig.run(NOW.replace(hour=6), client=FakeClient(), live=lambda u: True, stories=[story()])  # 1 AM Eastern
        self.assertEqual(st["pending"], [])

    def test_bad_token_pauses_rate_limit_waits(self):
        class Bad(FakeClient):
            def create(self, item, url):
                raise ig.IGError("token", 190, retry=False)
        ig.run(NOW, client=FakeClient(), live=lambda u: False, stories=[story()])
        st = ig.run(NOW, client=Bad(), live=lambda u: True, stories=[story()])
        self.assertTrue(st["paused"])
        self.files["social_instagram.json"]["paused"] = None

        class Busy(FakeClient):
            def create(self, item, url):
                raise ig.IGError("limit", 368, retry=True)
        st = ig.run(NOW, client=Busy(), live=lambda u: True, stories=[story()])
        self.assertGreater(datetime.fromisoformat(st["backoff_until"]), NOW + timedelta(hours=23))

    def test_reel_copied_and_published(self):
        vid = os.path.join(self.tmp, "r.mp4")
        open(vid, "wb").write(b"0" * 100)
        ig.queue_reel(vid, "Daily Freight Briefing...\n\nFull stories and the original reporting: haultimes.com", NOW)
        c = FakeClient()
        st = ig.run(NOW, client=c, live=lambda u: True, stories=[])
        self.assertEqual(c.created[0][0], "reel")
        self.assertIn("(link in bio)", c.created[0][2])
        self.assertIn("reel-2026-12-04", st["done"])

    def test_files_removed_after_a_few_days(self):
        c = FakeClient()
        ig.run(NOW, client=c, live=lambda u: True, stories=[story()])
        ig.run(NOW + timedelta(minutes=10), client=c, live=lambda u: True, stories=[story()])
        self.assertTrue(os.path.exists(os.path.join(self.data, "ig", "s-a1.jpg")))
        ig.run(NOW + timedelta(days=4), client=c, live=lambda u: True, stories=[])
        self.assertFalse(os.path.exists(os.path.join(self.data, "ig", "s-a1.jpg")))

    def test_story_without_summary_is_headline_only(self):
        s = dict(story(), summary="")
        c = FakeClient()
        ig.run(NOW, client=c, live=lambda u: True, stories=[s])
        ig.run(NOW + timedelta(minutes=10), client=c, live=lambda u: True, stories=[s])
        cap = c.created[0][2]
        self.assertTrue(cap.startswith("FMCSA finalizes broker bond rule"))
        self.assertNotIn("FMCSA finalized", cap)
        self.assertIn("Reported by FreightWaves", cap)

    def test_no_secrets_no_calls(self):
        with mock.patch.dict(os.environ, {"IG_TOKEN": "", "IG_USER_ID": ""}):
            st = ig.run(NOW, stories=[story()])
        self.assertEqual(st["pending"], [])


class ClientHosts(unittest.TestCase):
    def test_switches_to_instagram_host_once(self):
        calls = []

        def http(method, url, data=None, **k):
            calls.append(url)
            if "graph.facebook.com" in url:
                return 400, {}, {"error": {"code": 190, "message": "Invalid OAuth access token - Cannot parse access token"}}
            return 200, {}, {"id": "C1"}
        c = ig.Client("U", "T", http=http)
        self.assertEqual(c.create({"kind": "photo", "caption": "x"}, "https://h/i.jpg"), "C1")
        self.assertIn("graph.instagram.com", c.host)
        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
