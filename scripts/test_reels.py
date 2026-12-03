"""Tests for the daily Reel (no network, no ffmpeg needed except the one render test)."""
import os
import shutil
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import reels  # noqa: E402
import social as so  # noqa: E402

MORNING = datetime(2026, 12, 3, 13, 0, tzinfo=timezone.utc)   # 8 AM Eastern
CFG = dict(reels.DEFAULTS)


def story(i, title, hours=2, imp=80, src="FreightWaves", kind="news"):
    return {"id": "r%d" % i, "slug": "r%d" % i, "title": title, "orig_title": title, "source": src, "status": "ok",
            "importance": imp, "kind": kind, "published": (MORNING - timedelta(hours=hours)).isoformat(),
            "category": "regs", "labels": [], "link": "https://e.com/%d" % i}


class Due(unittest.TestCase):
    def test_once_a_day_in_the_morning(self):
        with mock.patch.object(reels, "load_json", return_value={}):
            self.assertTrue(reels.due(CFG, {}, MORNING)[0])
            self.assertFalse(reels.due(CFG, {"last_date": "2026-12-03"}, MORNING)[0])
            self.assertFalse(reels.due(CFG, {}, MORNING + timedelta(hours=8))[0], "afternoon")
            self.assertFalse(reels.due(dict(CFG, facebook="off"), {}, MORNING)[0])

    def test_waits_while_facebook_is_paused(self):
        with mock.patch.object(reels, "load_json", return_value={"paused": {"reason": "x"}}):
            self.assertFalse(reels.due(CFG, {}, MORNING)[0])


class Pick(unittest.TestCase):
    def test_top_three_recent_news(self):
        st = [story(1, "FMCSA finalizes broker bond rule for freight brokers", imp=90),
              story(2, "Diesel prices fall for third week across the US", imp=80),
              story(3, "Old story about trucking rates from last week", hours=40, imp=99),
              story(4, "Trucker arrested after crash on Highway 401", imp=95, kind="crime"),
              story(5, "Spot truckload rates rise ahead of the holidays", imp=70),
              story(6, "Small trucking item of note for carriers", imp=50)]
        got = [s["id"] for s in reels.pick(st, MORNING)]
        self.assertEqual(got, ["r1", "r2", "r5"])


class Publish(unittest.TestCase):
    def test_start_upload_finish(self):
        calls = []

        def http(method, url, data=None, headers=None, json_body=None, timeout=25):
            calls.append((url, data))
            if data.get("upload_phase") == "start":
                return 200, {}, {"video_id": "V1", "upload_url": "x"}
            return 200, {}, {"success": True}

        def raw(method, url, body, headers, timeout=120):
            calls.append((url, headers))
            self.assertEqual(headers["file_size"], str(len(body)))
            return 200, {}, {"success": True}

        path = os.path.join(os.path.dirname(__file__), "..", "README.md")
        vid = reels.publish("P", "TOK", path, "desc", http=http, raw=raw)
        self.assertEqual(vid, "V1")
        self.assertIn("/P/video_reels", calls[0][0])
        self.assertTrue(calls[1][0].endswith("/V1"))
        self.assertEqual(calls[2][1]["video_state"], "PUBLISHED")

    def test_spam_block_is_rate_limit(self):
        def http(*a, **k):
            return 400, {}, {"error": {"code": 368, "message": "We limit how often you can post"}}
        with self.assertRaises(so.RateLimited):
            reels.publish("P", "T", __file__, "d", http=http, raw=None)


class Caption(unittest.TestCase):
    def test_numbered_with_sources_and_site(self):
        c = reels.caption([story(1, "FMCSA finalizes broker bond rule"), story(2, "Diesel falls")], MORNING)
        self.assertIn("1. FMCSA finalizes broker bond rule (FreightWaves)", c)
        self.assertIn("haultimes.com", c)
        self.assertTrue(c.rstrip().endswith("#HaulTimes"))


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not installed")
class Render(unittest.TestCase):
    def test_makes_a_vertical_video(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = reels.make_video([story(1, "FMCSA finalizes broker bond rule"), story(2, "Diesel falls"),
                                  story(3, "Rates rise")], "Thursday, December 3", os.path.join(d, "r.mp4"))
            self.assertGreater(os.path.getsize(p), 10000)


if __name__ == "__main__":
    unittest.main()
