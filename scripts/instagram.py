"""
Instagram posting for @haultimesnews (Instagram Graph API, content publishing).

Instagram does not take uploads: it fetches the picture or video from a public URL. So each
post takes two runs of the workflow:
  run 1  draw the picture (or copy the daily Reel) into data/ig/ + site/ig/, queue it      -> committed, deployed
  run 2  the file is live on haultimes.com: create the media container, publish it

What goes to Instagram mirrors the Facebook Page, so it inherits all of Facebook's choices
(importance, quality filters, checked summaries):
  - story posts Facebook made in the last 6 hours, as the tall 1080x1350 picture
  - the daily Freight Briefing Reel
Border alerts and other HaulTimes house posts stay on Facebook only.

Captions end with "Full story: link in bio", because links in Instagram captions are not clickable.

Secrets: IG_TOKEN (access token for haultimesnews), IG_USER_ID (17841438608917943).
Settings: social.json "instagram".
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import social as so  # noqa: E402
from common import load_json, save_json  # noqa: E402

STATE = "social_instagram.json"
import common  # noqa: E402

# Files live in data/ig (kept between runs) and are copied into site/ig by build_site.py, so the
# site rebuild every run does not delete them before Instagram has fetched them.
MEDIA_DIR = "ig"
HOSTS = ["https://graph.facebook.com/v25.0", "https://graph.instagram.com/v25.0"]
DEFAULTS = {"mode": "live", "max_per_day": 6, "min_gap_minutes": 90, "hours": [7, 22],
            "mirror_hours": 6, "min_score": 55, "reels": True, "keep_files_days": 3}


class IGError(Exception):
    def __init__(self, msg, code=None, retry=True):
        super().__init__(msg)
        self.code, self.retry = code, retry


def settings():
    try:
        with open(so.SETTINGS_FILE, encoding="utf-8") as f:
            raw = json.load(f).get("instagram") or {}
    except (OSError, ValueError):
        raw = {}
    out = dict(DEFAULTS)
    out.update({k: v for k, v in raw.items() if not k.startswith("_")})
    return out


def log(st, now, msg):
    st.setdefault("log", []).append({"at": now.isoformat(), "msg": msg})
    st["log"] = st["log"][-80:]
    print("instagram:", msg)


# ------------------------------------------------------------------ captions

def caption(s):
    """Headline, the opening of the checked summary (when there is one), attribution, link-in-bio line,
    hashtags (max 5). Without a summary the post is the headline and the publisher only, never invented text."""
    parts = [so.headline(s)]
    sents = so.summary_sentences(s)
    if sents:
        parts.append(" ".join(sents))
    parts.append("Reported by %s. Full story on haultimes.com (link in bio)." % so.publisher(s))
    parts.append(" ".join(so.facebook_hashtags(s)))
    return "\n\n".join(parts)


def reel_caption(fb_desc):
    """The Facebook Reel description, with the website line made bio-friendly."""
    return fb_desc.replace("Full stories and the original reporting: haultimes.com",
                           "Full stories and the original reporting: haultimes.com (link in bio)")


# ------------------------------------------------------------------ API

class Client:
    def __init__(self, user_id, token, http=so.http_request, host=None):
        self.user_id, self.token, self.http = user_id, token, http
        self.host = host or HOSTS[0]

    def _call(self, method, path, data=None):
        data = dict(data or {}, access_token=self.token)
        for attempt in range(2):
            url = "%s/%s" % (self.host, path)
            try:
                if method == "GET":
                    import urllib.parse
                    status, headers, body = self.http("GET", url + "?" + urllib.parse.urlencode(data))
                else:
                    status, headers, body = self.http("POST", url, data=data)
            except (urllib.error.URLError, OSError) as e:
                raise IGError("Instagram unreachable: %s" % e)
            err = (body or {}).get("error") if isinstance(body, dict) else None
            if status < 400 and not err:
                return body
            code = (err or {}).get("code")
            msg = (err or {}).get("message", "HTTP %s" % status)
            # A token made with Instagram login only works on graph.instagram.com: switch once and retry.
            if attempt == 0 and code in (190, 100) and ("parse" in msg.lower() or "oauth" in msg.lower()
                                                         or "session" in msg.lower() or "unsupported" in msg.lower()):
                other = [h for h in HOSTS if h != self.host]
                if other:
                    self.host = other[0]
                    continue
            if code in (4, 9, 32, 368) or status == 429:
                raise IGError("Instagram rate limit (%s): %s" % (code, msg), code, retry=True)
            if code == 190:
                raise IGError("Instagram token not accepted: %s" % msg, code, retry=False)
            raise IGError("Instagram error %s: %s" % (code, msg), code, retry=status >= 500)
        raise IGError("Instagram: no usable API host", None, retry=False)

    def check(self):
        return self._call("GET", self.user_id, {"fields": "username"})

    def create(self, item, media_url):
        if item["kind"] == "reel":
            data = {"media_type": "REELS", "video_url": media_url, "caption": item["caption"], "share_to_feed": "true"}
        else:
            data = {"image_url": media_url, "caption": item["caption"]}
        return self._call("POST", "%s/media" % self.user_id, data)["id"]

    def status(self, container):
        return self._call("GET", container, {"fields": "status_code,status"}).get("status_code")

    def publish(self, container):
        return self._call("POST", "%s/media_publish" % self.user_id, {"creation_id": container})["id"]


def url_live(url, opener=urllib.request.urlopen):
    """True once the file is deployed: Instagram has to be able to fetch it."""
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "HaulTimes/1.0"})
        with opener(req, timeout=15) as r:
            return r.status == 200 and "html" not in (r.headers.get("Content-Type") or "")
    except (urllib.error.URLError, OSError, ValueError):
        return False


# ------------------------------------------------------------------ preparing posts

def write_photo(s, key):
    import cards
    img = cards.photo_card({"kicker": so.CATEGORIES.get(s.get("category"), so.CATEGORIES["other"])[0],
                            "headline": s["title"], "sentences": so.summary_sentences(s), "source": so.publisher(s)})
    import io
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=90, optimize=True)
    rel = "%s/%s.jpg" % (MEDIA_DIR, key)
    store(rel, buf.getvalue())
    return rel


def store(rel, data):
    for root in (common.DATA, common.SITE):
        path = os.path.join(root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)


def queue_reel(video_path, fb_desc, now):
    """Called by reels.py after the Facebook Reel: keep a copy on the site for Instagram to fetch."""
    cfg = settings()
    if cfg.get("mode") != "live" or not cfg.get("reels"):
        return
    st = load_json(STATE, {})
    key = "reel-" + now.astimezone(so.EASTERN).date().isoformat()
    if any(p["key"] == key for p in st.get("pending", [])) or key in st.get("done", {}):
        return
    rel = "%s/%s.mp4" % (MEDIA_DIR, key)
    with open(video_path, "rb") as src:
        store(rel, src.read())
    st.setdefault("pending", []).insert(0, {"key": key, "kind": "reel", "media": rel, "caption": reel_caption(fb_desc),
                                            "queued_at": now.isoformat()})
    log(st, now, "queued today's Reel")
    save_json(STATE, st)


def posted_today(st, now):
    day = now.astimezone(so.EASTERN).date()
    return sum(1 for d in st.get("done", {}).values() if d.get("posted_at") and d.get("kind") == "photo"
               and datetime.fromisoformat(d["posted_at"]).astimezone(so.EASTERN).date() == day)


def pick_from_facebook(cfg, st, stories, now):
    """Newest story Facebook posted in the last few hours that Instagram has not had yet."""
    fb = load_json("social_facebook.json", {})
    by_id = {s["id"]: s for s in stories}
    cands = []
    for r in fb.get("items", {}).values():
        if r.get("status") != "posted" or r.get("house") or not r.get("posted_at"):
            continue
        if now - datetime.fromisoformat(r["posted_at"]) > timedelta(hours=cfg["mirror_hours"]):
            continue
        s = by_id.get(r["story_id"])
        key = "s-" + r["story_id"]
        if not s or key in st.get("done", {}) or any(p["key"] == key for p in st.get("pending", [])):
            continue
        cands.append((r["posted_at"], key, s))
    cands.sort(reverse=True)
    if cands:
        return cands[0]
    # Nothing new from Facebook: Instagram picks its own story (checked summary, recent, important enough).
    import editorial
    own = []
    for s in editorial.eligible(stories):
        key = "s-" + s["id"]
        if s.get("importance", 0) < cfg["min_score"] or s.get("kind", "news") not in ("news", "disruption"):
            continue
        if key in st.get("done", {}) or any(p["key"] == key for p in st.get("pending", [])):
            continue
        if not 0 <= (now - editorial._when(s)).total_seconds() <= cfg["mirror_hours"] * 3600:
            continue
        own.append((s.get("importance", 0), s.get("published", ""), key, s))
    own.sort(reverse=True)
    return (own[0][1], own[0][2], own[0][3]) if own else None


def due_for_photo(cfg, st, now):
    local = now.astimezone(so.EASTERN)
    lo, hi = cfg["hours"]
    if not (lo <= local.hour < hi):
        return False
    if cfg["max_per_day"] and posted_today(st, now) >= cfg["max_per_day"]:
        return False
    last = st.get("last_posted_at")
    return not last or now - datetime.fromisoformat(last) >= timedelta(minutes=cfg["min_gap_minutes"])


# ------------------------------------------------------------------ one run

def run(now=None, client=None, live=url_live, stories=None):
    now = now or datetime.now(timezone.utc)
    cfg = settings()
    st = load_json(STATE, {})
    st.setdefault("pending", [])
    st.setdefault("done", {})
    if cfg.get("mode") != "live":
        print("instagram: switched off in social.json")
        return st
    user_id, token = os.environ.get("IG_USER_ID", "").strip(), os.environ.get("IG_TOKEN", "").strip()
    if client is None:
        if not user_id or not token:
            print("instagram: IG_TOKEN / IG_USER_ID not set yet")
            return st
        client = Client(user_id, token, host=st.get("host"))
    if st.get("paused"):
        print("instagram: paused (%s)" % st["paused"])
        return st
    if st.get("backoff_until") and datetime.fromisoformat(st["backoff_until"]) > now:
        print("instagram: waiting until", st["backoff_until"])
        return st
    stories = stories if stories is not None else load_json("news.json", [])
    try:
        if not st.get("account"):  # first run with the secrets: confirm the token works before anything else
            st["account"] = client.check().get("username") or "ok"
            log(st, now, "connected to Instagram as @%s" % st["account"])
        _publish_ready(cfg, st, now, client, live)
        if not any(p["kind"] == "photo" for p in st["pending"]) and due_for_photo(cfg, st, now):
            pick = pick_from_facebook(cfg, st, stories, now)
            if pick:
                _, key, s = pick
                rel = write_photo(s, key)
                st["pending"].append({"key": key, "kind": "photo", "media": rel, "caption": caption(s),
                                      "story_id": s["id"], "queued_at": now.isoformat()})
                log(st, now, "queued %s (posts once the picture is live)" % key)
    except IGError as e:
        msg = so.scrub(str(e), [token])
        if not e.retry:
            st["paused"] = msg
        else:
            st["backoff_until"] = (now + timedelta(hours=24 if e.code == 368 else 1)).isoformat()
        log(st, now, msg)
    st["host"] = getattr(client, "host", st.get("host"))
    _cleanup(cfg, st, now)
    save_json(STATE, st)
    return st


def _publish_ready(cfg, st, now, client, live):
    for item in list(st["pending"]):
        age = now - datetime.fromisoformat(item["queued_at"])
        if age > timedelta(hours=12):
            st["pending"].remove(item)
            st["done"][item["key"]] = {"kind": item["kind"], "expired_at": now.isoformat(), "media": item["media"]}
            log(st, now, "gave up on %s (not published within 12 hours)" % item["key"])
            continue
        url = "%s/%s" % (so.load_config()["site_url"].rstrip("/"), item["media"])
        if not item.get("container"):
            if not live(url):
                continue  # not deployed yet; next run
            item["container"] = client.create(item, url)
            item["container_at"] = now.isoformat()
        code = client.status(item["container"])
        for _ in range(6 if item["kind"] == "reel" else 0):
            if code != "IN_PROGRESS":
                break
            time.sleep(10)
            code = client.status(item["container"])
        if code in ("ERROR", "EXPIRED"):
            item.pop("container", None)
            item["failures"] = item.get("failures", 0) + 1
            log(st, now, "Instagram could not process %s (%s)" % (item["key"], code))
            if item["failures"] >= 3:
                st["pending"].remove(item)
                st["done"][item["key"]] = {"kind": item["kind"], "failed_at": now.isoformat(), "media": item["media"]}
            continue
        if code not in (None, "FINISHED"):
            continue  # still processing (video): next run
        media_id = client.publish(item["container"])
        st["pending"].remove(item)
        st["done"][item["key"]] = {"kind": item["kind"], "posted_at": now.isoformat(), "media_id": media_id,
                                   "media": item["media"]}
        if item["kind"] == "photo":
            st["last_posted_at"] = now.isoformat()
        log(st, now, "posted %s" % item["key"])


def _cleanup(cfg, st, now):
    """Delete picture/video files Instagram no longer needs; forget old records."""
    keep = timedelta(days=cfg["keep_files_days"])
    for key, d in list(st["done"].items()):
        when = d.get("posted_at") or d.get("expired_at") or d.get("failed_at")
        if not when or now - datetime.fromisoformat(when) < keep:
            continue
        if d.get("media"):
            for root in (common.DATA, common.SITE):
                try:
                    os.remove(os.path.join(root, d["media"]))
                except OSError:
                    pass
            d.pop("media")
        if now - datetime.fromisoformat(when) > timedelta(days=30):
            del st["done"][key]


if __name__ == "__main__":
    run()
