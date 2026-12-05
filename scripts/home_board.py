"""
Homepage top: the Rate board, the data strip and Fraud watch.

Rate board: lane rates in three tabs (US <-> Canada, US -> US, Canada -> Canada).
  - Official rows come from data we already collect: USDA reefer produce lanes (weekly, US$ per mile).
  - Reader rows come from /api/summary in the browser (static/board.js): a lane appears once it has
    5 reports from 3 different people in 7 days (same rules as the Freight Market page).
  - "Post a rate" sends to the existing /api/rate (anonymous, validated, rate-limited).
Data strip: US diesel (EIA weekly), Canadian diesel (newest weekly source, else monthly), truckload
  prices (BLS monthly), border waits now. A tile with no data is left out, never shown empty.
Fraud watch: up to 3 fraud / cargo theft / chameleon carrier stories from the last 14 days; hidden if none.
Every number carries its date and source.
"""

import re
from datetime import datetime, timedelta, timezone
from html import escape as E

import market_page

USDA_SHORT = [  # (text in the USDA district name, short label)
    ("NOGALES", "Nogales, AZ (Mexico)"), ("SOUTH TEXAS", "South Texas (Mexico)"), ("IMPERIAL", "Imperial Valley, CA"),
    ("KERN", "Kern District, CA"), ("OXNARD", "Oxnard, CA"), ("SALINAS", "Salinas, CA"), ("SANTA MARIA", "Santa Maria, CA"),
    ("SOUTH AND CENTRAL DISTRICT", "Central California"), ("GEORGIA", "Georgia"), ("FLORIDA", "Florida"),
    ("YAKIMA", "Yakima–Wenatchee, WA"), ("IDAHO", "Idaho"), ("MICHIGAN", "Michigan"), ("COLUMBIA BASIN", "Columbia Basin, WA"),
]
FRAUD_WORDS = re.compile(r"\b(fraud|double[- ]brok\w*|cargo theft|theft ring|stolen (?:load|cargo|freight)|chameleon|scam\w*|"
                         r"fictitious pickup|identity theft|imposter|impersonat\w*|hijack\w*)\b", re.I)


def _short_origin(name):
    up = (name or "").upper()
    for key, label in USDA_SHORT:
        if key in up:
            return label
    return market_page.tidy(name.split(",")[0])


def usda_rows(market):
    """Official reefer lanes from the USDA weekly report, one row per origin and destination."""
    u = market.get("usda_reefer") or {}
    rows, seen = [], set()
    for o in u.get("origins") or []:
        origin = _short_origin(o.get("origin", ""))
        for r in o.get("rates") or []:
            key = (origin, r.get("destination"))
            dist = r.get("distance") or 0
            if key in seen or not dist or dist < 250 or not r.get("rpm"):  # short hauls carry minimum charges
                continue
            seen.add(key)
            rows.append({"lane": "%s → %s" % (origin, r["destination"]), "miles": int(dist), "rpm": float(r["rpm"]),
                         "lo": r["low"] / dist, "hi": r["high"] / dist, "low": r["low"], "high": r["high"]})
    rows.sort(key=lambda x: -x["rpm"])
    return rows, u.get("week_ending")


def _day(iso):
    try:
        return datetime.fromisoformat(str(iso)[:10]).strftime("%b %-d")
    except ValueError:
        return ""


def rate_board(market):
    rows, week = usda_rows(market)
    if rows:
        lo = min(r["lo"] for r in rows)
        hi = max(r["hi"] for r in rows)
        span = (hi - lo) or 1
        body = "".join(
            '<tr data-m="US" data-eq="reefer"><td class="ln"><b>%s</b><span>%s mi</span></td><td class="rpm">$%.2f</td>'
            '<td class="rg"><span class="bar"><i style="left:%.1f%%;width:%.1f%%"></i></span></td>'
            '<td class="tot">$%s–%s</td><td class="sr2">USDA</td></tr>' % (
                E(r["lane"]), format(r["miles"], ","), r["rpm"], 100 * (r["lo"] - lo) / span, max(3, 100 * (r["hi"] - r["lo"]) / span),
                format(int(r["low"]), ","), format(int(r["high"]), ",")) for r in rows)
        usda_note = "Official: USDA produce reefer rates, week ending %s (US$, all-in per load). " % _day(week)
    else:
        body, usda_note = "", ""
    regions = market_page._region_options()
    today = datetime.now(timezone.utc).date()
    return """<section class="board" aria-labelledby="rb-h"><div class="wrap">
<div class="bh"><div><h2 id="rb-h">Rate board</h2><p>What lanes are paying right now — official rates plus rates shared anonymously by carriers, brokers and dispatchers.</p></div>
<div class="live" id="rb-live" hidden>Updated <span id="rb-upd"></span></div></div>
<div class="bcols"><div class="pane">
<div class="tabs" role="tablist" aria-label="Market">
<button role="tab" class="tab" data-m="XB" aria-selected="false">US ⇄ Canada <small id="n-XB"></small></button>
<button role="tab" class="tab" data-m="US" aria-selected="true">US → US <small id="n-US"></small></button>
<button role="tab" class="tab" data-m="CA" aria-selected="false">Canada → Canada <small id="n-CA"></small></button></div>
<div class="rb-filters"><label class="rb-search"><span aria-hidden="true">⌕</span><input id="rb-q" type="search" placeholder="Search a city, state or province" aria-label="Search lanes"></label>
<div class="eqs" role="group" aria-label="Equipment"><button class="chip on" data-eq="all">All</button><button class="chip" data-eq="van">Dry van</button>
<button class="chip" data-eq="reefer">Reefer</button><button class="chip" data-eq="flatbed">Flatbed</button></div></div>
<div class="lanes-box"><table class="lanes"><thead><tr><th>Lane</th><th>$/mile</th><th class="rg">Range</th><th class="tot">Total</th><th class="sr2">Source</th></tr></thead>
<tbody id="rb-body">{body}</tbody></table>
<div class="rb-empty" id="rb-empty" hidden></div>
<button class="rb-more" id="rb-more" hidden>Show all lanes</button></div>
<p class="src">{usda}Reader lanes show once a lane has 5 reports from 3 different people in 7 days; median and middle half shown. US and cross-border in US$, Canada in C$.</p>
</div>
<form class="pane post" id="rb-post" novalidate><h3>Post a rate · 20 seconds</h3><p>Anonymous. Your name and company are never collected.</p>
<div class="rb-two"><label>From<select name="o" required>{r}</select></label><label>To<select name="d" required>{r}</select></label></div>
<div class="seg" role="group" aria-label="Equipment"><button type="button" class="on" data-v="van">Dry van</button><button type="button" data-v="reefer">Reefer</button><button type="button" data-v="flatbed">Flatbed</button><button type="button" data-v="stepdeck">Step deck</button></div>
<div class="rb-two"><label>Rate for the load<span class="pair"><input name="amount" inputmode="decimal" placeholder="1850" required><select name="currency" aria-label="Currency"><option value="USD">US$</option><option value="CAD">C$</option></select></span></label>
<label>Loaded miles<span class="pair"><input name="distance" inputmode="numeric" placeholder="515" required><select name="unit" aria-label="Unit"><option value="mi">mi</option><option value="km">km</option></select></span></label></div>
<label>Load date<input name="date" type="date" value="{today}" max="{today}" min="{min}" required></label>
<input name="website" class="hp" tabindex="-1" autocomplete="off" aria-hidden="true">
<div class="calc" id="rb-calc" aria-live="polite"></div>
<button class="go" type="submit">Share rate</button>
<div class="out" id="rb-out" aria-live="polite"></div>
<p class="priv">Only combined figures are published. Outliers are rejected. <a href="/terms/">Terms</a></p></form>
</div></div></section>""".format(body=body, usda=E(usda_note), r=regions, today=today.isoformat(), min=(today - timedelta(days=13)).isoformat())


# ---------------------------------------------------------------- data strip

def _chg(d, unit_fmt, good_when_down=True):
    if d is None or abs(d) < 1e-9:
        return '<span class="flat">no change</span>'
    down = d < 0
    cls = "dn" if down == good_when_down else "up"
    return '<span class="%s">%s %s</span>' % (cls, "▼" if down else "▲", unit_fmt(abs(d)))


def canada_diesel(market):
    """Newest Canadian diesel figure we have: a weekly source first (with its week), else the monthly survey."""
    weekly = market.get("canada_diesel_weekly") or {}  # filled by fetch_market when the weekly provincial sources run
    if weekly.get("provinces"):
        return weekly
    o = market.get("ontario_diesel") or {}
    prices = o.get("prices") or {}
    avg = prices.get("Ontario Average/Moyenne provinciale")
    if avg:
        prev = (o.get("prev_prices") or {}).get("Ontario Average/Moyenne provinciale")
        return {"label": "Ontario diesel", "value": avg, "prev": prev, "week": o.get("week"),
                "src": "Ontario fuel price survey · weekly, Mondays",
                "extra": " · ".join("%s %.1f¢" % (k.split("/")[0], prices[k]) for k in ("Windsor", "Sudbury") if k in prices)}
    return None


def data_strip(market, border):
    tiles = []
    e = market.get("eia_diesel") or {}
    us = (e.get("prices") or {}).get("US")
    if us:
        prev = (e.get("prev_prices") or {}).get("US")
        tiles.append('<div class="tile"><div class="k">US diesel</div><div class="big">$%.3f</div>%s<div class="date">Week of %s · US EIA · updated Mondays</div></div>' % (
            us, _chg(us - prev if prev else None, lambda v: "%.1f¢ vs last week" % (v * 100)), _day(e.get("week"))))
    c = canada_diesel(market)
    if c and c.get("value"):
        tiles.append('<div class="tile"><div class="k">%s</div><div class="big">%.1f¢/L</div>%s<div class="date">Week of %s · %s%s</div></div>' % (
            E(c["label"]), c["value"], _chg(c["value"] - c["prev"] if c.get("prev") else None, lambda v: "%.1f¢ vs last week" % v),
            _day(c.get("week")), E(c["src"]), (" · " + E(c["extra"])) if c.get("extra") else ""))
    b = market.get("bls_truckload") or {}
    if b.get("value") and b.get("prev"):
        pct = 100 * (b["value"] / b["prev"] - 1)
        mon = datetime.strptime(b["period"], "%Y-%m").strftime("%B")
        tiles.append('<div class="tile"><div class="k">Truckload prices</div><div class="big">%+.1f%%</div>%s<div class="date">Producer price index · US BLS · monthly</div></div>' % (
            pct, '<span class="%s">%s %s vs the month before</span>' % ("up" if pct > 0 else "dn", "▲" if pct > 0 else "▼", mon)))
    waits = []
    for x in (border or {}).get("crossings", []):
        for side, arrow in (("south", "→ US"), ("north", "→ Canada")):
            w = (x.get(side) or {}).get("wait")
            if w is not None:
                waits.append((w, "%s %s" % (x["name"].replace(" Bridge", "").split("–")[0], arrow)))
    if waits:
        waits.sort(key=lambda t: -t[0])
        rows = "".join('<tr><td>%s</td><td class="r"><span class="w %s">%s</span></td></tr>' % (
            E(n), "w1" if w >= 15 else "w0", "%d min" % w if w else "no delay") for w, n in waits[:4])
        tiles.append('<a class="tile" href="/border-wait-times/"><div class="k">Border now · trucks</div><table class="s">%s</table>'
                     '<div class="date">CBP / CBSA · every 10 min · all crossings ›</div></a>' % rows)
    if not tiles:
        return ""
    return '<section class="strip" aria-label="Market numbers">%s</section>' % "".join(tiles)


# ---------------------------------------------------------------- fraud watch

def fraud_watch(stories, now, story_url, src, time_tag, days=14, n=3):
    pool = [s for s in stories if FRAUD_WORDS.search(s.get("orig_title") or s["title"])
            and s.get("kind", "news") in ("news", "disruption", "announcement")
            and (now - datetime.fromisoformat(s["published"])).total_seconds() <= days * 86400]
    pool.sort(key=lambda s: (s.get("importance", 0), s["published"]), reverse=True)
    if not pool:
        return ""
    items = "".join('<li><a href="%s">%s</a><small>%s · %s</small></li>' % (story_url(s), E(s["title"]), src(s), time_tag(s)) for s in pool[:n])
    return ('<section class="fraud" aria-labelledby="fw-h"><h2 id="fw-h" class="sec-title">Fraud watch</h2>'
            '<p class="note">Freight fraud, double brokering and cargo theft · last %d days</p><ul>%s</ul></section>') % (days, items)


# ---------------------------------------------------------------- crashes and closures

LAW_SOURCE = re.compile(r"law firm|law group|lawyer|attorney|injury|accident law|& frenkel|legal", re.I)
CRASH_SKIP = re.compile(r"blu-ray|review:|movie|film", re.I)


def crashes(stories, now, story_url, src, time_tag, hours=72, n=6):
    """Truck crashes, rollovers, spills and highway closures in the US and Canada, newest first.
    Injury-lawyer marketing pages are left out."""
    pool = [s for s in stories if s.get("kind") in ("incident", "disruption")
            and not LAW_SOURCE.search(s.get("source", "")) and not CRASH_SKIP.search(s["title"]) and s.get("importance", 0) >= 15
            and (now - datetime.fromisoformat(s["published"])).total_seconds() <= hours * 3600]
    pool.sort(key=lambda s: s["published"], reverse=True)
    if not pool:
        return ""
    items = "".join('<li><a href="%s">%s</a><small>%s · %s</small></li>' % (story_url(s), E(s["title"]), src(s), time_tag(s)) for s in pool[:n])
    return ('<section class="crashes" aria-labelledby="cr-h"><h2 id="cr-h" class="sec-title">Crashes &amp; closures</h2>'
            '<p class="note">Truck crashes, rollovers and highway closures in the US and Canada · last %d hours</p><ul>%s</ul></section>') % (hours, items)


# ---------------------------------------------------------------- what the homepage headlines show

PEOPLE = re.compile(r"\b(names|named|appoints|appointed|elected president|to retire|retires|promoted|joins .* as|new (?:ceo|president))\b", re.I)


def niche(s):
    """Homepage headlines: what a small carrier, owner-operator or broker acts on.
    Product launches, company press releases and minor equipment news stay on topic pages."""
    if s.get("pinned"):
        return True
    if s.get("kind", "news") in ("press_release", "announcement", "sponsored", "feature", "roundup", "event"):
        return False
    if s.get("category") == "equip" and s.get("importance", 0) < 60:
        return False
    if s.get("importance", 0) < 50 or PEOPLE.search(s["title"]):
        return False
    return True
