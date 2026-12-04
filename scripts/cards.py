"""
Share images (1200x630) for Facebook/X link previews, drawn with Pillow in the site's own
fonts and colours. Four kinds: news headline, diesel, border delay, Freight Market promo.
Same input -> same bytes, so unchanged cards never show up as new commits.
"""

import hashlib
import html
import json
import os

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")
W, H = 1200, 630
PAD = 72

INK = (17, 20, 24)
NAVY = (16, 24, 38)
MUTED = (74, 82, 96)
RULE = (213, 217, 222)
AMBER = (255, 184, 0)
AMBER_INK = (154, 91, 0)
PAPER = (255, 255, 255)
WASH = (245, 246, 247)
GREEN = (30, 107, 69)
RED = (196, 38, 46)

_fonts = {}


def font(kind, size, weight=None, width=None):
    key = (kind, size, weight, width)
    if key not in _fonts:
        if kind == "serif":
            f = ImageFont.truetype(os.path.join(ASSETS, "fonts", "PlayfairDisplay.ttf"), size)
            f.set_variation_by_axes([weight or 900])
        else:
            f = ImageFont.truetype(os.path.join(ASSETS, "fonts", "Archivo.ttf"), size)
            f.set_variation_by_axes([weight or 700, width or 100])
        _fonts[key] = f
    return _fonts[key]


def _logo(color="navy", height=46):
    img = Image.open(os.path.join(ASSETS, "logo-%s.png" % color)).convert("RGBA")
    w = round(img.width * height / img.height)
    return img.resize((w, height), Image.LANCZOS)


def _wrap(draw, text, f, max_w):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=f) <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _fit(draw, text, kind, sizes, max_w, max_lines, **kw):
    """Largest size at which the text fits in max_lines; the last resort shortens with an ellipsis."""
    for size in sizes:
        f = font(kind, size, **kw)
        lines = _wrap(draw, text, f, max_w)
        if len(lines) <= max_lines:
            return f, lines
    f = font(kind, sizes[-1], **kw)
    lines = _wrap(draw, text, f, max_w)[:max_lines]
    while lines and draw.textlength(lines[-1] + "…", font=f) > max_w:
        lines[-1] = lines[-1].rsplit(" ", 1)[0]
    lines[-1] = lines[-1].rstrip(",;:—–-") + "…"
    return f, lines


def _spaced(draw, xy, text, f, fill, spacing=2.5):
    x, y = xy
    for ch in text:
        draw.text((x, y), ch, font=f, fill=fill)
        x += draw.textlength(ch, font=f) + spacing
    return x


def _frame(kicker, footer_left):
    """White card: logo top-left, amber kicker top-right, navy footer band."""
    img = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(img)
    logo = _logo("navy", 44)
    img.paste(logo, (PAD, 54), logo)
    # The label sits next to the logo on the left: Facebook covers the top-right corner with its (i) button.
    # Same size label on every card; long names shrink to fit the box instead of stretching it.
    BOX_W, BOX_H = 220, 36  # fixed: every label the same size, same text size
    bx, by = PAD + logo.width + 30, 58
    text = kicker.upper()
    for size in (16, 14, 13):  # 16 fits every HaulTimes category; smaller only for an unexpected long name
        kf = font("sans", size, 800, 100)
        kw = sum(d.textlength(c, font=kf) + 2 for c in text) - 2
        if kw <= BOX_W - 24:
            break
    d.rectangle([bx, by, bx + BOX_W, by + BOX_H], fill=AMBER)
    asc, desc = kf.getmetrics()
    _spaced(d, (bx + (BOX_W - kw) / 2, by + (BOX_H - asc - desc) / 2 + 1), text, kf, NAVY, spacing=2)
    d.line([PAD, 128, W - PAD, 128], fill=RULE, width=2)
    d.rectangle([0, H - 64, W, H], fill=NAVY)
    d.rectangle([0, H - 68, W, H - 64], fill=AMBER)
    ff = font("sans", 22, 600, 100)
    d.text((PAD, H - 44), footer_left, font=ff, fill=(220, 224, 230))
    site = "haultimes.com"
    d.text((W - PAD - d.textlength(site, font=font("sans", 22, 800)), H - 44), site, font=font("sans", 22, 800), fill=AMBER)
    return img, d


def news_card(spec):
    img, d = _frame(spec.get("kicker") or "Trucking news", "Reported by %s" % spec.get("source", ""))
    f, lines = _fit(d, spec["headline"], "serif", (70, 64, 58, 52, 46), W - 2 * PAD, 4, weight=900)
    lh = round(f.size * 1.16)
    top = 128 + (H - 68 - 128 - lh * len(lines)) // 2 - 6
    for i, line in enumerate(lines):
        d.text((PAD, top + i * lh), line, font=f, fill=INK)
    return img


def _arrow(d, x, y, size, up, fill):
    if up:
        d.polygon([(x, y + size), (x + size, y + size), (x + size / 2, y)], fill=fill)
    else:
        d.polygon([(x, y), (x + size, y), (x + size / 2, y + size)], fill=fill)


def stat_card(spec):
    """Big number + label, a change badge (dir up/down), and up to three detail lines."""
    img, d = _frame(spec.get("kicker", ""), spec.get("footer", ""))
    badge_w = 0
    cf = font("sans", 40, 800, 100)
    if spec.get("change"):
        badge_w = 34 + 26 + 12 + d.textlength(spec["change"], font=cf) + 34
    big = None
    for size in (164, 150, 136, 120, 104):
        big = font("sans", size, 900, 100)
        if d.textlength(spec["big"], font=big) + badge_w <= W - 2 * PAD:
            break
    y = 150
    asc = big.getbbox(spec["big"])
    d.text((PAD - 4, y), spec["big"], font=big, fill=INK)
    bx = PAD + d.textlength(spec["big"], font=big) + 34
    if spec.get("change"):
        up = spec.get("dir") == "up"
        col = RED if (up ^ bool(spec.get("up_is_good"))) else GREEN
        cy = y + asc[3] - 64
        cw = d.textlength(spec["change"], font=cf)
        d.rounded_rectangle([bx, cy, bx + cw + 26 + 12 + 36, cy + 64], radius=10, fill=col)
        _arrow(d, bx + 18, cy + 20, 24, up, PAPER)
        d.text((bx + 18 + 26 + 12, cy + 8), spec["change"], font=cf, fill=PAPER)
    if spec.get("label"):
        lf, ll = _fit(d, spec["label"], "sans", (34, 30, 28), W - 2 * PAD, 2, weight=600)
        for i, line in enumerate(ll):
            d.text((PAD, y + asc[3] + 22 + i * 42), line, font=lf, fill=MUTED)
    details = spec.get("details") or []
    if details:
        ty = 462
        d.line([PAD, ty - 20, W - PAD, ty - 20], fill=RULE, width=2)
        df = font("sans", 27, 600, 100)
        dfb = font("sans", 27, 800, 100)
        x = PAD
        for i, (k, v) in enumerate(details[:3]):
            if i:
                x += 40
            d.text((x, ty), k, font=df, fill=MUTED)
            x += d.textlength(k, font=df) + 10
            d.text((x, ty), v, font=dfb, fill=INK)
            x += d.textlength(v, font=dfb)
    return img


def promo_card(spec):
    img, d = _frame(spec.get("kicker", "Freight Market"), spec.get("footer", "Free · anonymous · US & Canada"))
    f, lines = _fit(d, spec["headline"], "serif", (92, 84, 76, 68, 60), W - 2 * PAD, 2, weight=900)
    lh = round(f.size * 1.14)
    sf, sl = _fit(d, spec.get("sub", ""), "sans", (32, 29, 26), W - 2 * PAD, 2, weight=500)
    block = lh * len(lines) + 22 + 42 * len(sl) + (90 if spec.get("chips") else 0)
    y = 128 + (H - 68 - 128 - block) // 2 - 10
    for i, line in enumerate(lines):
        d.text((PAD, y + i * lh), line, font=f, fill=INK)
    y += lh * len(lines) + 22
    for i, line in enumerate(sl):
        d.text((PAD, y + i * 42), line, font=sf, fill=MUTED)
    chips = spec.get("chips") or []
    cf = font("sans", 25, 700, 100)
    x, cy = PAD, y + 42 * len(sl) + 40
    for c in chips:
        cw = d.textlength(c, font=cf)
        d.rounded_rectangle([x, cy, x + cw + 36, cy + 50], radius=25, fill=WASH, outline=RULE, width=2)
        d.text((x + 18, cy + 11), c, font=cf, fill=NAVY)
        x += cw + 36 + 14
    return img


DRAW = {"news": news_card, "stat": stat_card, "promo": promo_card}


# ------------------------------------------------------------------ tall formats (Facebook/Instagram feed, Reels)

def _label_box(d, x, y, text, w, h, size):
    d.rectangle([x, y, x + w, y + h], fill=AMBER)
    t = text.upper()
    for s in (size, size - 2, size - 4):
        f = font("sans", s, 800, 100)
        tw = sum(d.textlength(c, font=f) + 2 for c in t) - 2
        if tw <= w - 24:
            break
    a, ds = f.getmetrics()
    _spaced(d, (x + (w - tw) / 2, y + (h - a - ds) / 2 + 1), t, f, NAVY, spacing=2)


def photo_card(spec):
    """4:5 feed picture (1080x1350): topic, big headline, the opening of the checked summary, publisher.
    spec: kicker, headline, sentences (list, already checked against the source), source."""
    import re as _re
    Wp, Hp, P = 1080, 1350, 64
    img = Image.new("RGB", (Wp, Hp), PAPER)
    d = ImageDraw.Draw(img)
    logo = _logo("navy", 54)
    img.paste(logo, (P, 64), logo)
    _label_box(d, P + logo.width + 30, 68, spec.get("kicker") or "Trucking news", 260, 46, 21)
    d.line([P, 158, Wp - P, 158], fill=RULE, width=3)
    sizes = (84, 76, 68, 60, 54) if spec.get("sentences") else (104, 96, 88, 80, 72, 64)
    f, lines = _fit(d, spec["headline"], "serif", sizes, Wp - 2 * P, 6, weight=900)
    lh = round(f.size * 1.15)
    y = 210 if spec.get("sentences") else max(210, 158 + (Hp - 102 - 158 - len(lines) * lh) // 2 - 20)  # headline only: centred
    for line in lines:
        d.text((P, y), line, font=f, fill=INK)
        y += lh
    y += 40
    bf = font("sans", 36, 500, 100)
    for snt in spec.get("sentences") or []:
        bl = _wrap(d, snt, bf, Wp - 2 * P - 40)
        if y + len(bl) * 50 > Hp - 150:
            break
        d.rectangle([P, y + 8, P + 8, y + len(bl) * 50 - 8], fill=AMBER)
        for line in bl:
            d.text((P + 36, y), line, font=bf, fill=MUTED)
            y += 50
        y += 24
    d.rectangle([0, Hp - 96, Wp, Hp], fill=NAVY)
    d.rectangle([0, Hp - 102, Wp, Hp - 96], fill=AMBER)
    ff = font("sans", 30, 600, 100)
    left = "Reported by %s" % spec.get("source", "")
    site, sf = "haultimes.com", font("sans", 30, 800)
    while d.textlength(left, font=ff) > Wp - 2 * P - d.textlength(site, font=sf) - 40 and len(left) > 20:
        left = left[:-2].rstrip() + "…" if not left.endswith("…") else left[:-2].rstrip() + "…"
    d.text((P, Hp - 66), left, font=ff, fill=(220, 224, 230))
    d.text((Wp - P - d.textlength(site, font=sf), Hp - 66), site, font=sf, fill=AMBER)
    return img


def png_bytes(img):
    import io
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


RW, RH = 1080, 1920


def reel_layers(stories, date_label, title="DAILY FREIGHT BRIEFING"):
    """Pieces of the daily Reel: background with logo and title, one block per story, the end card.
    stories: [{"headline", "source"}] (up to 3)."""
    P = 72
    base = Image.new("RGB", (RW, RH), NAVY)
    head = Image.new("RGBA", (RW, 420), (0, 0, 0, 0))
    d = ImageDraw.Draw(head)
    logo = _logo("white", 64)
    head.paste(logo, ((RW - logo.width) // 2, 150), logo)
    f = font("sans", 58, 800, 100)
    d.text(((RW - d.textlength(title, font=f)) // 2, 290), title, font=f, fill=AMBER)
    fs = font("sans", 36, 600, 100)
    d.text(((RW - d.textlength(date_label, font=fs)) // 2, 370), date_label, font=fs, fill=(200, 206, 214))
    blocks, y = [], 520
    for i, s in enumerate(stories[:3], 1):
        blk = Image.new("RGBA", (RW, 360), (0, 0, 0, 0))
        bd = ImageDraw.Draw(blk)
        bd.rectangle([P, 0, P + 90, 90], fill=AMBER)
        nf = font("serif", 68, weight=900)
        bd.text((P + 45 - bd.textlength(str(i), font=nf) / 2, -2), str(i), font=nf, fill=NAVY)
        hf, lines = _fit(bd, s["headline"], "serif", (54, 48, 44), RW - 2 * P - 130, 4, weight=900)
        lh = round(hf.size * 1.18)
        for j, line in enumerate(lines):
            bd.text((P + 130, j * lh), line, font=hf, fill=PAPER)
        src = font("sans", 30, 600, 100)
        yy = len(lines) * lh + 14
        bd.text((P + 130, yy), "Reported by " + s.get("source", ""), font=src, fill=(160, 170, 184))
        h = yy + 50
        blocks.append((blk.crop((0, 0, RW, h)), y))
        y += h + 60
    end = Image.new("RGBA", (RW, 300), (0, 0, 0, 0))
    ed = ImageDraw.Draw(end)
    t1, f1 = "Full stories:", font("sans", 44, 700, 100)
    t2, f2 = "haultimes.com", font("sans", 64, 800, 100)
    ed.text(((RW - ed.textlength(t1, font=f1)) // 2, 40), t1, font=f1, fill=(220, 224, 230))
    ed.text(((RW - ed.textlength(t2, font=f2)) // 2, 110), t2, font=f2, fill=AMBER)
    ed.rectangle([(RW - 300) // 2, 205, (RW + 300) // 2, 215], fill=AMBER)
    return base, head, blocks, end


def reel_frames(stories, date_label, fps=30):
    """Yield RGB frames: title fades in, each story slides in from the right and stays, then the end card."""
    base, head, blocks, end = reel_layers(stories, date_label)
    intro, per, outro = 1.2, 4.0, 3.5
    total = intro + per * len(blocks) + outro
    n = int(total * fps)
    ease = lambda x: 1 - (1 - max(0.0, min(1.0, x))) ** 3
    for k in range(n):
        t = k / fps
        fr = base.copy()
        a = ease(t / 0.8)
        fr.paste(head, (0, round(40 * (1 - a))), head.point(lambda v: v * a) if False else _alpha(head, a))
        for i, (blk, y) in enumerate(blocks):
            start = intro + per * i
            if t < start:
                continue
            p = ease((t - start) / 0.55)
            fr.paste(blk, (round(RW * 0.6 * (1 - p)), y), _alpha(blk, p))
        es = intro + per * len(blocks)
        if t >= es:
            p = ease((t - es) / 0.7)
            fr.paste(end, (0, RH - 520 + round(30 * (1 - p))), _alpha(end, p))
        yield fr


def _alpha(layer, a):
    """The layer's own transparency scaled by a (0..1), for fading."""
    if a >= 1:
        return layer
    return layer.getchannel("A").point(lambda v: int(v * a))


def render(spec):
    return DRAW[spec["type"]](spec)


def card_name(spec):
    return hashlib.sha1(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:10]


def save(img, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.quantize(32, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE).save(path, "PNG", optimize=True)  # ~20 KB, text stays sharp


def write_card(site_dir, rel_dir, spec):
    """Write the card once per distinct content; returns its site-relative path."""
    rel = "%s/%s.png" % (rel_dir.strip("/"), card_name(spec))
    path = os.path.join(site_dir, rel)
    if not os.path.exists(path):
        save(render(spec), path)
    return "/" + rel


def share_page(base, hid, entry, image_path):
    """A tiny page whose only job is to give Facebook the right title/description/image,
    then send people on to the real page."""
    E = lambda s: html.escape(s or "", quote=True)
    target = entry["target"]
    path, frag = (target.split("#", 1) + [""])[:2]
    return """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{t}</title><meta name="robots" content="noindex, follow">
<link rel="canonical" href="{b}{p}">
<meta property="og:type" content="website"><meta property="og:site_name" content="HaulTimes">
<meta property="og:title" content="{t}"><meta property="og:description" content="{d}">
<meta property="og:url" content="{b}/s/{h}/">
<meta property="og:image" content="{b}{img}"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<script>location.replace({pj} + location.search + {fj});</script>
</head><body style="font-family:system-ui,sans-serif;padding:24px">
<p><a href="{p}{fh}">Continue to HaulTimes ›</a></p></body></html>""".format(
        t=E(entry["title"]), d=E(entry.get("desc")), b=base, h=E(hid), img=image_path, p=E(path),
        fh=E("#" + frag if frag else ""), pj=json.dumps(path), fj=json.dumps("#" + frag if frag else ""))


def write_share(site_dir, base, hid, entry):
    img = write_card(site_dir, "s/%s" % hid, entry["card"])
    out = os.path.join(site_dir, "s", hid, "index.html")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(share_page(base, hid, entry, img))
    return "/s/%s/" % hid
