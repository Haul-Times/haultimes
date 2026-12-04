"""
Daily Freight Briefing Reel for the HaulTimes Facebook Page.

Once per Eastern day, inside the morning window set in social.json ("reels"), this picks the
three most important stories of the last 24 hours, draws a short animated video (cards.py,
encoded with ffmpeg) and publishes it with Facebook's Reels API.

    python scripts/reels.py          # post today's Reel if it is due
    python scripts/reels.py --due    # exit 0 if a Reel is due now, 1 if not
    python scripts/reels.py --sample out.mp4   # only make the video, post nothing

social.py runs this at the end of every update. The video is written to a temporary file and never committed.
"""

import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import editorial  # noqa: E402
import social as so  # noqa: E402
from common import load_json, save_json  # noqa: E402

STATE = "reels.json"
DEFAULTS = {"facebook": "live", "after_hour": 7, "until_hour": 12, "min_stories": 3}
RUPLOAD = "https://rupload.facebook.com/video-upload/v25.0"


def settings():
    try:
        with open(so.SETTINGS_FILE, encoding="utf-8") as f:
            raw = json.load(f).get("reels") or {}
    except (OSError, ValueError):
        raw = {}
    out = dict(DEFAULTS)
    out.update({k: v for k, v in raw.items() if not k.startswith("_")})
    return out


def due(cfg, st, now):
    """(is_due, reason)."""
    if cfg.get("facebook") != "live":
        return False, "Reels are switched off in social.json"
    local = now.astimezone(so.EASTERN)
    if st.get("last_date") == local.date().isoformat():
        return False, "today's Reel is already done"
    if st.get("backoff_until") and datetime.fromisoformat(st["backoff_until"]) > now:
        return False, "Facebook asked us to wait until %s" % st["backoff_until"]
    if not (cfg["after_hour"] <= local.hour < cfg["until_hour"]):
        return False, "outside the morning window"
    fb = load_json("social_facebook.json", {})
    if fb.get("paused"):
        return False, "Facebook posting is paused"
    return True, ""


def pick(stories, now, n=3):
    """Most important stories of the last 24 hours that could lead the homepage, one per event."""
    live = editorial.eligible(stories)
    fresh = [s for s in live if 0 <= (now - editorial._when(s)).total_seconds() <= 24 * 3600
             and editorial.lead_eligible(s) and s.get("kind", "news") in ("news", "disruption")]
    fresh.sort(key=lambda s: editorial.rank_score(s, now), reverse=True)
    return fresh[:n]


def date_label(now):
    d = now.astimezone(so.EASTERN)
    return d.strftime("%A, %B ") + str(d.day)


def ffmpeg_path():
    """The system ffmpeg, or the one bundled with the imageio-ffmpeg package (requirements.txt)."""
    import shutil
    found = shutil.which("ffmpeg")
    if found:
        return found
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def make_video(stories, label, path):
    import cards
    p = subprocess.Popen(
        [ffmpeg_path(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (cards.RW, cards.RH),
         "-r", "30", "-i", "-", "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000", "-shortest",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
         "-c:a", "aac", "-b:a", "64k", path], stdin=subprocess.PIPE)
    try:
        for fr in cards.reel_frames([{"headline": s["title"], "source": so.publisher(s)} for s in stories], label):
            p.stdin.write(fr.tobytes())
    finally:
        p.stdin.close()
    if p.wait() != 0:
        raise RuntimeError("ffmpeg failed")
    return path


def caption(stories, now):
    d = now.astimezone(so.EASTERN)
    lines = ["Daily Freight Briefing, %s %d: the key developments for carriers, brokers and shippers." % (d.strftime("%b"), d.day), ""]
    for i, s in enumerate(stories, 1):
        lines.append("%d. %s (%s)" % (i, so.headline(s).rstrip("."), so.publisher(s)))
    lines += ["", "Full stories and the original reporting: haultimes.com", "", "#Trucking #TruckingNews #FreightNews #HaulTimes"]
    return "\n".join(lines)


def publish(page_id, token, video_path, description, http=so.http_request, raw=so.http_raw):
    """Facebook Reels API: start an upload, send the file, publish it. Returns the video id."""
    fb = so.FacebookClient(page_id, token, http)
    status, headers, body = http("POST", "%s/%s/video_reels" % (so.GRAPH, page_id),
                                 data={"upload_phase": "start", "access_token": token})
    body = fb._check(status, headers, body, sent=False)
    vid = body.get("video_id")
    if not vid:
        raise so.Temporary("Facebook did not start the upload")
    with open(video_path, "rb") as f:
        data = f.read()
    status, headers, body = raw("POST", "%s/%s" % (RUPLOAD, vid), data,
                                {"Authorization": "OAuth " + token, "offset": "0", "file_size": str(len(data))})
    fb._check(status, headers, body, sent=False)
    status, headers, body = http("POST", "%s/%s/video_reels" % (so.GRAPH, page_id),
                                 data={"upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED",
                                       "description": description, "access_token": token})
    body = fb._check(status, headers, body, sent=True)
    if body.get("success") is False:
        raise so.Uncertain("Facebook did not confirm the Reel")
    return vid


def log(st, now, msg):
    st.setdefault("log", []).append({"at": now.isoformat(), "msg": msg})
    st["log"] = st["log"][-60:]
    print("reels:", msg)


def main(argv):
    now = datetime.now(timezone.utc)
    cfg = settings()
    st = load_json(STATE, {})
    stories = load_json("news.json", [])
    if "--sample" in argv:
        out = argv[argv.index("--sample") + 1]
        make_video(pick(stories, now), date_label(now), out)
        print("sample written to", out)
        return 0
    ok, why = due(cfg, st, now)
    if "--due" in argv:
        print("reels:", "due" if ok else why)
        return 0 if ok else 1
    if not ok:
        print("reels:", why)
        return 0
    top = pick(stories, now)
    if len(top) < cfg["min_stories"]:
        log(st, now, "only %d strong stories in the last 24 hours; no Reel yet" % len(top))
        save_json(STATE, st)
        return 0
    page_id, token = os.environ.get("FB_PAGE_ID"), os.environ.get("FB_PAGE_TOKEN")
    if not page_id or not token:
        log(st, now, "Facebook credentials missing")
        save_json(STATE, st)
        return 0
    desc = caption(top, now)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            video = make_video(top, date_label(now), os.path.join(tmp, "reel.mp4"))
            vid = publish(page_id, token, video, desc)
            try:  # same video for Instagram (posted there once it is live on the site)
                import instagram
                instagram.queue_reel(video, desc, now)
            except Exception as e:
                print("reels: Instagram copy skipped:", type(e).__name__, e)
    except so.RateLimited as e:
        st["backoff_until"] = e.retry_at.isoformat()
        log(st, now, "Facebook asked us to wait: %s" % so.scrub(str(e), [token]))
    except Exception as e:  # never let the Reel break the site update; try again on the next run
        log(st, now, "failed: %s" % so.scrub("%s: %s" % (type(e).__name__, e), [token])[:300])
        st["failures_today"] = (st.get("failures_today", 0) + 1) if st.get("failure_date") == now.astimezone(so.EASTERN).date().isoformat() else 1
        st["failure_date"] = now.astimezone(so.EASTERN).date().isoformat()
        if st["failures_today"] >= 3:  # three failed tries in one morning: skip today, try tomorrow
            st["last_date"] = st["failure_date"]
            log(st, now, "giving up for today after 3 failed tries")
    else:
        st["last_date"] = now.astimezone(so.EASTERN).date().isoformat()
        st.setdefault("posted", []).append({"at": now.isoformat(), "video_id": vid, "stories": [s["id"] for s in top]})
        st["posted"] = st["posted"][-30:]
        log(st, now, "posted Reel %s" % vid)
    save_json(STATE, st)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
