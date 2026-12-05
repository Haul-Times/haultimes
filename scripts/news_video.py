"""
Animated news videos with a free voice-over (Piper), for Facebook and Instagram Reels.

Business-style motion graphics drawn here (no stock footage): a dusk highway seen from the cab, an ELD on
the dashboard, a big-number gauge, a bar chart, a "what it means" card and an end card with haultimes.com.
Captions follow the voice; a small source line stays at the bottom of the screen.

Preview mode (social.json "video": {"preview": true}): the next update run makes ONE sample video and
two short voice samples in data/video_preview/ and posts nothing. Later runs skip it.
"""
import json, math, os, random, subprocess, sys, tempfile, urllib.request, wave
from PIL import Image, ImageDraw, ImageFilter, ImageChops

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cards as C
from common import DATA, load_json, save_json

W, H, FPS = 1080, 1920, 30
NAVY = (12, 18, 32); AMBER = (255, 184, 0); WHITE = (255, 255, 255); ICE = (170, 186, 210); RED = (232, 64, 64); MINT = (53, 211, 154)
ease = lambda x: 1 - (1 - max(0.0, min(1.0, x))) ** 3
eio = lambda x: (lambda y: 3 * y * y - 2 * y ** 3)(max(0.0, min(1.0, x)))
F = lambda s, w=800: C.font("sans", s, w, 100)
SER = lambda s: C.font("serif", s, weight=900)

VOICES = {  # free Piper voices (rhasspy/piper-voices on Hugging Face)
    "ryan": "en/en_US/ryan/high/en_US-ryan-high",
    "lessac": "en/en_US/lessac/high/en_US-lessac-high",
    "amy": "en/en_US/amy/medium/en_US-amy-medium",
}
HF = "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
CACHE = os.path.join(tempfile.gettempdir(), "piper-voices")

# Sample story (facts from the checked HaulTimes summary of Heavy Duty Trucking's report on the CVSA study).
SAMPLE = {
    "source": "Heavy Duty Trucking",
    "lines": [
        ("A new safety study links E.L.D. tampering to more truck crashes.", "A new safety study links ELD tampering to more truck crashes."),
        ("The Commercial Vehicle Safety Alliance compared carriers cited for tampering with electronic logging devices, with carriers that were not.",
         "CVSA compared carriers cited for ELD tampering with carriers that were not."),
        ("The tampering group's estimated crash rate was fifty-five point seven percent higher.", "Their estimated crash rate was 55.7% higher."),
        ("At roadside inspections, their drivers were put out of service seven point three percent of the time, versus three point four percent for other carriers.",
         "Driver out-of-service rate: 7.31% vs 3.42%."),
        ("C.V.S.A. says the study shows a link, not proof that tampering caused the crashes.", "CVSA: a link, not proof that tampering caused the crashes."),
        ("Haul Times dot com.", "haultimes.com"),
    ],
}
LINES = SAMPLE["lines"]
SOURCE = SAMPLE["source"]


def _pip_piper():
    try:
        import piper  # noqa: F401
        return
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "piper-tts"], check=True)


def _voice_model(name):
    os.makedirs(CACHE, exist_ok=True)
    base = VOICES[name]
    out = os.path.join(CACHE, base.split("/")[-1] + ".onnx")
    for ext in (".onnx", ".onnx.json"):
        if not os.path.exists(out.replace(".onnx", ext) if ext == ".onnx.json" else out):
            urllib.request.urlretrieve(HF + base + ext, out + (".json" if ext == ".onnx.json" else ""))
    return out


def speak(text, path, voice="ryan"):
    """Text -> WAV with Piper. Tries the CLI forms of both Piper package generations."""
    _pip_piper()
    model = _voice_model(voice)
    tries = [[sys.executable, "-m", "piper", "--model", model, "--output_file", path],
             [sys.executable, "-m", "piper", "-m", model, "-f", path]]
    last = None
    for cmd in tries:
        r = subprocess.run(cmd, input=text.encode(), capture_output=True)
        if r.returncode == 0 and os.path.exists(path) and os.path.getsize(path) > 1000:
            return path
        last = r.stderr.decode(errors="replace")[-400:]
    raise RuntimeError("piper failed: %s" % last)


def wav_seconds(path):
    with wave.open(path) as w:
        return w.getnframes() / float(w.getframerate())


def ffmpeg():
    import reels
    return reels.ffmpeg_path()


# ------------------------------------------------------------------ shared pieces

def vgrad(w, h, top, bot):
    g = Image.linear_gradient("L").resize((w, h))
    return Image.merge("RGB", [g.point(lambda v, i=i: int(top[i] + (bot[i] - top[i]) * v / 255)) for i in range(3)])


def glow(layer, r=18, k=1.0):
    g = layer.filter(ImageFilter.GaussianBlur(r))
    if k != 1.0:
        g = g.point(lambda v: min(255, int(v * k)))
    return g


def lower_third(img, text, t, y=1430):
    a = ease(t / 0.4)
    if a <= 0:
        return
    pan = Image.new("RGBA", (W, 300), (0, 0, 0, 0))
    d = ImageDraw.Draw(pan)
    f = F(46, 700)
    lines = C._wrap(d, text, f, W - 200)
    h = 52 + len(lines) * 62
    d.rounded_rectangle([60, 0, W - 60, h], 22, fill=(8, 12, 22, 215))
    d.rectangle([60, 18, 68, h - 18], fill=AMBER)
    for i, ln in enumerate(lines):
        d.text((100, 26 + i * 62), ln, font=f, fill=WHITE)
    pan.putalpha(pan.getchannel("A").point(lambda v: int(v * a)))
    img.paste(pan, (0, int(y + 24 * (1 - a))), pan)


def brand(img, kicker, dark=True):
    d = ImageDraw.Draw(img)
    l = C._logo("white" if dark else "navy", 52)
    img.paste(l, (60, 72), l)
    kf = F(24, 800)
    kw = d.textlength(kicker, font=kf) + 40
    d.rounded_rectangle([W - 60 - kw, 78, W - 60, 124], 8, fill=AMBER)
    d.text((W - 60 - kw + 20, 88), kicker, font=kf, fill=NAVY)


def source_bar(img):
    d = ImageDraw.Draw(img)
    d.rectangle([0, H - 96, W, H], fill=(6, 10, 18))
    d.rectangle([0, H - 99, W, H - 96], fill=AMBER)
    d.text((60, H - 64), "Source: %s" % SOURCE, font=F(26, 600), fill=ICE)
    t = "haultimes.com"
    d.text((W - 60 - d.textlength(t, font=F(28)), H - 64), t, font=F(28), fill=AMBER)


# ------------------------------------------------------------------ scene 1: dusk highway, driver's-eye perspective

SKY = vgrad(W, 900, (14, 22, 44), (210, 120, 70))
random.seed(3)
HILLS = Image.new("RGBA", (W * 2, 300), (0, 0, 0, 0))
hd = ImageDraw.Draw(HILLS)
pts = [(0, 300)] + [(x, 120 + 60 * math.sin(x / 140) + 30 * math.sin(x / 47)) for x in range(0, W * 2 + 20, 20)] + [(W * 2, 300)]
hd.polygon(pts, fill=(22, 26, 40, 255))
HZ, VX = 900, W // 2


def road_scene(t, speed=1.0):
    img = Image.new("RGB", (W, H), (10, 12, 18))
    img.paste(SKY, (0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse([700, 640, 860, 800], fill=(255, 196, 120, 255))
    sun_g = Image.new("L", (W, H), 0); ImageDraw.Draw(sun_g).ellipse([660, 600, 900, 840], fill=160)
    img.paste((255, 170, 90), (0, 0), sun_g.filter(ImageFilter.GaussianBlur(60)))
    off = int(t * 30 * speed) % W
    img.paste(HILLS.crop((off, 0, off + W, 300)), (0, HZ - 290), HILLS.crop((off, 0, off + W, 300)))
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle([0, HZ, W, H], fill=(28, 30, 36))
    # road surface with perspective
    d.polygon([(VX - 30, HZ), (VX + 30, HZ), (W + 380, H), (-380, H)], fill=(44, 46, 52))
    d.polygon([(VX - 6, HZ), (VX + 6, HZ), (W * 0.62, H), (W * 0.38, H)], fill=(40, 42, 48))
    # edge lines
    d.line([(VX - 30, HZ), (-380, H)], fill=(230, 230, 230, 200), width=8)
    d.line([(VX + 30, HZ), (W + 380, H)], fill=(230, 230, 230, 200), width=8)
    # lane dashes moving toward the viewer
    for k in range(10):
        z = ((k / 10) + t * 0.55 * speed) % 1.0
        for side in (-1, 1):
            y1 = HZ + (H - HZ) * z ** 2.2
            y2 = HZ + (H - HZ) * min(1, z + 0.045) ** 2.2
            x1 = VX + side * (8 + (W * 0.36) * z ** 2.2)
            x2 = VX + side * (8 + (W * 0.36) * min(1, z + 0.045) ** 2.2)
            w1, w2 = 1 + 7 * z ** 2.2, 1 + 7 * min(1, z + 0.045) ** 2.2
            d.polygon([(x1 - w1, y1), (x1 + w1, y1), (x2 + w2, y2), (x2 - w2, y2)], fill=(250, 214, 120, 230))
    # traffic ahead: tail lights with glow
    lights = Image.new("RGB", (W, H), (0, 0, 0))
    ld = ImageDraw.Draw(lights)
    for j, (lane, ph) in enumerate([(-0.18, 0.1), (0.18, 0.55), (-0.18, 0.8)]):
        z = 0.08 + 0.12 * ((ph + t * 0.02) % 1.0)
        y = HZ + (H - HZ) * z ** 1.6
        x = VX + lane * W * z ** 1.6 * 2.2
        s = 4 + 40 * z
        ld.rectangle([x - s * 1.6, y - s * 0.4, x - s * 1.1, y], fill=(255, 40, 40))
        ld.rectangle([x + s * 1.1, y - s * 0.4, x + s * 1.6, y], fill=(255, 40, 40))
    img = ImageChops.add(img, glow(lights, 10, 2.0))
    img = ImageChops.add(img, lights)
    # vignette
    v = Image.new("L", (W, H), 0); ImageDraw.Draw(v).ellipse([-300, -200, W + 300, H + 200], fill=255)
    img = Image.composite(img, Image.new("RGB", (W, H), (0, 0, 0)), v.filter(ImageFilter.GaussianBlur(180)))
    return img


def s1(t, dur):
    img = road_scene(t)
    brand(img, "SAFETY STUDY")
    d = ImageDraw.Draw(img)
    a = ease((t - 0.2) / 0.7)
    f = SER(96)
    for i, ln in enumerate(C._wrap(d, "ELD tampering linked to more truck crashes", f, W - 140)):
        al = ease((t - 0.2 - i * 0.15) / 0.6)
        lay = Image.new("RGBA", (W, 120), (0, 0, 0, 0))
        ImageDraw.Draw(lay).text((70, 0), ln, font=f, fill=WHITE)
        lay.putalpha(lay.getchannel("A").point(lambda v: int(v * al)))
        img.paste(lay, (0, 230 + i * 112 + int(30 * (1 - al))), lay)
    return img


# ------------------------------------------------------------------ scene 2: ELD tablet on the dashboard

def tablet(t, glitch):
    w, h = 820, 540
    dev = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(dev)
    d.rounded_rectangle([0, 0, w - 1, h - 1], 40, fill=(30, 32, 38))
    d.rounded_rectangle([6, 6, w - 7, h - 7], 36, outline=(70, 74, 84), width=3)
    scr = vgrad(w - 70, h - 70, (16, 30, 44) if not glitch else (60, 10, 16), (8, 14, 24) if not glitch else (28, 4, 8))
    sd = ImageDraw.Draw(scr)
    col = MINT if not glitch else (255, 96, 96)
    sd.text((30, 24), "HOURS OF SERVICE", font=F(26, 800), fill=col)
    sd.text((30, 64), "Driving time left", font=F(24, 500), fill=ICE)
    left = max(0, 10.75 - t * 0.12)
    txt = "%d:%02d" % (int(left), int(left % 1 * 60)) if not glitch else "".join(random.choice("0123456789:?#") for _ in range(5))
    sd.text((30, 96), txt, font=F(150, 800), fill=col)
    for i, (lab, frac) in enumerate([("Drive", 0.62), ("On duty", 0.48), ("Cycle", 0.71)]):
        y = 300 + i * 50
        sd.text((30, y), lab, font=F(22, 600), fill=ICE)
        sd.rounded_rectangle([170, y + 6, w - 120, y + 22], 8, fill=(30, 40, 56))
        sd.rounded_rectangle([170, y + 6, 170 + (w - 290) * frac, y + 22], 8, fill=col)
    if glitch:
        for _ in range(9):
            y = random.randint(0, scr.size[1] - 40); hh = random.randint(6, 34)
            sl = scr.crop((0, y, scr.size[0], y + hh)); scr.paste(sl, (random.randint(-70, 70), y))
    dev.paste(scr, (35, 35))
    glare = Image.new("L", (w, h), 0); ImageDraw.Draw(glare).polygon([(80, 35), (330, 35), (140, h - 35), (35, h - 35), (35, 200)], fill=28)
    dev.paste((255, 255, 255), (0, 0), glare)
    return dev


def s2(t, dur):
    bg = road_scene(t + 4, speed=1.4).filter(ImageFilter.GaussianBlur(10))
    img = Image.blend(bg, Image.new("RGB", (W, H), (0, 0, 0)), 0.45)
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle([0, 1150, W, H], fill=(14, 15, 18, 255))            # dashboard
    d.rectangle([0, 1140, W, 1160], fill=(34, 36, 42, 255))
    g = 1 if t > dur * 0.45 else 0
    random.seed(int(t * 24))
    dev = tablet(t, g)
    shake = (random.randint(-10, 10), random.randint(-5, 5)) if g and t < dur * 0.45 + 0.5 else (0, 0)
    sh = Image.new("RGBA", (dev.width + 80, dev.height + 80), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([40, 50, dev.width + 40, dev.height + 50], 40, fill=(0, 0, 0, 170))
    sh = sh.filter(ImageFilter.GaussianBlur(24))
    x, y = (W - dev.width) // 2 + shake[0], 620 + shake[1]
    img.paste(sh, (x - 40, y - 40), sh)
    img.paste(dev, (x, y), dev)
    if g:
        a = ease((t - dur * 0.45) / 0.4)
        f = F(54, 900)
        s = "! LOG TAMPERING"
        tw = d.textlength(s, font=f)
        d.rounded_rectangle([(W - tw) / 2 - 30, 470, (W + tw) / 2 + 30, 560], 14, fill=(200, 30, 40, int(230 * a)))
        d.text(((W - tw) / 2, 482), s, font=f, fill=(255, 255, 255, int(255 * a)))
    brand(img, "SAFETY STUDY")
    return img


# ------------------------------------------------------------------ scene 3: big number with ring gauge

def s3(t, dur):
    img = vgrad(W, H, (10, 16, 32), (20, 32, 58))
    d = ImageDraw.Draw(img, "RGBA")
    for i in range(0, W, 60):                                       # faint grid
        d.line([(i, 0), (i, H)], fill=(255, 255, 255, 10))
    for j in range(0, H, 60):
        d.line([(0, j), (W, j)], fill=(255, 255, 255, 10))
    cx, cy, r = W // 2, 760, 360
    p = eio(t / 1.8)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(40, 52, 80), width=34)
    ring = Image.new("RGB", (W, H), (0, 0, 0))
    ImageDraw.Draw(ring).arc([cx - r, cy - r, cx + r, cy + r], -90, -90 + 360 * 0.557 * p, fill=AMBER, width=34)
    img = ImageChops.add(img, glow(ring, 16, 1.2)); img = ImageChops.lighter(img, ring)
    d = ImageDraw.Draw(img)
    v = "+%.1f%%" % (55.7 * p)
    f = SER(150)
    d.text((cx - d.textlength(v, font=f) / 2, cy - 105), v, font=f, fill=WHITE)
    f2 = F(42, 700)
    for i, s in enumerate(["estimated crash rate", "carriers cited for tampering"]):
        al = ease((t - 0.8 - i * 0.2) / 0.5)
        d.text((cx - d.textlength(s, font=f2) / 2, cy + r + 70 + i * 56), s, font=f2, fill=tuple(int(c * al) for c in ICE))
    brand(img, "THE NUMBERS")
    return img


# ------------------------------------------------------------------ scene 4: bar comparison

def s4(t, dur):
    img = vgrad(W, H, (244, 246, 249), (226, 231, 238))
    d = ImageDraw.Draw(img)
    d.text((70, 240), "Driver out-of-service rate", font=SER(70), fill=(17, 20, 24))
    d.text((70, 340), "Roadside inspections, May 12–14, 2026", font=F(32, 500), fill=(74, 82, 96))
    base = 1150; maxh = 640; scale = 8.0
    for i, (lab, val, col, delay) in enumerate([("Cited for tampering", 7.31, (200, 38, 48), 0.2), ("Other carriers", 3.42, (120, 132, 150), 0.5)]):
        p = eio((t - delay) / 1.2)
        x = 170 + i * 420; bw = 300
        h = maxh * val / scale * p
        if h > 12:
            sh = Image.new("RGBA", (bw + 60, int(h) + 60), (0, 0, 0, 0))
            ImageDraw.Draw(sh).rounded_rectangle([30, 36, bw + 30, int(h) + 30], 18, fill=(0, 0, 0, 60))
            sh = sh.filter(ImageFilter.GaussianBlur(14))
            img.paste(sh, (x - 30, int(base - h) - 30), sh)
        d = ImageDraw.Draw(img)
        if h > 20:
            bar = vgrad(bw, max(1, int(h)), tuple(min(255, c + 40) for c in col), col)
            m = Image.new("L", bar.size, 0); ImageDraw.Draw(m).rounded_rectangle([0, 0, bw - 1, int(h) + 18], 18, fill=255)
            img.paste(bar, (x, int(base - h)), m)
        d = ImageDraw.Draw(img)
        s = "%.2f%%" % (val * p)
        f = F(64, 900)
        d.text((x + bw / 2 - d.textlength(s, font=f) / 2, base - h - 90), s, font=f, fill=(17, 20, 24))
        f2 = F(32, 700)
        d.text((x + bw / 2 - d.textlength(lab, font=f2) / 2, base + 24), lab, font=f2, fill=(74, 82, 96))
    d.line([(120, base), (W - 120, base)], fill=(170, 178, 190), width=3)
    brand(img, "INSPECTIONS", dark=False)
    return img


# ------------------------------------------------------------------ scene 5: caution card

def s5(t, dur):
    img = road_scene(t + 9, speed=0.6).filter(ImageFilter.GaussianBlur(14))
    img = Image.blend(img, Image.new("RGB", (W, H), (8, 12, 22)), 0.55)
    d = ImageDraw.Draw(img, "RGBA")
    a = ease(t / 0.5)
    card = [90, 560, W - 90, 1120]
    d.rounded_rectangle(card, 30, fill=(255, 255, 255, int(235 * a)))
    d.rounded_rectangle([card[0], card[1], card[0] + 14, card[3]], 8, fill=(255, 184, 0, int(255 * a)))
    if a > 0.3:
        d.text((150, 620), "WHAT IT MEANS", font=F(30, 900), fill=(154, 91, 0))
        f = SER(84)
        for i, ln in enumerate(["A link,", "not proof."]):
            d.text((150, 690 + i * 100), ln, font=f, fill=(17, 20, 24))
        f2 = F(36, 500)
        for i, ln in enumerate(C._wrap(d, "CVSA says the data shows an association; it does not prove tampering caused the crashes.", f2, W - 320)):
            d.text((150, 920 + i * 48), ln, font=f2, fill=(74, 82, 96))
    brand(img, "WHAT IT MEANS")
    return img


def s6(t, dur):
    img = road_scene(t + 12, speed=0.8)
    img = Image.blend(img, Image.new("RGB", (W, H), (8, 12, 22)), 0.35)
    d = ImageDraw.Draw(img)
    a = ease(t / 0.6)
    l = C._logo("white", int(120 * (0.85 + 0.15 * a)))
    img.paste(l, ((W - l.width) // 2, 640), l)
    s, f = "haultimes.com", F(96, 900)
    al = ease((t - 0.3) / 0.5)
    if al > 0:
        d.text(((W - d.textlength(s, font=f)) / 2, 840), s, font=f, fill=tuple(int(c * al) for c in AMBER))
    return img


SCENES = [s1, s2, s3, s4, s5, s6]


def frame(i, t, dur):
    img = SCENES[i](t, dur)
    if i < 5:
        lower_third(img, LINES[i][1], t)
    source_bar(img)
    if t < 0.3:
        img = Image.blend(Image.new("RGB", (W, H), (0, 0, 0)), img, t / 0.3)
    if t > dur - 0.25 and i < 5:
        img = Image.blend(img, Image.new("RGB", (W, H), (0, 0, 0)), min(1, (t - (dur - 0.25)) / 0.25) * 0.6)
    return img


def render(path, voice="ryan"):
    """Render the sample video with a Piper voice-over to `path`."""
    tmp = tempfile.mkdtemp()
    ff = ffmpeg()
    durs = []
    for i, (spoken, _) in enumerate(LINES):
        w = os.path.join(tmp, "l%d.wav" % i)
        speak(spoken, w, voice)
        durs.append(wav_seconds(w))
    scene_durs = [d + 0.6 for d in durs]
    scene_durs[0] += 0.4
    scene_durs[-1] += 1.2
    files = []
    for i, sd in enumerate(scene_durs):
        out = os.path.join(tmp, "s%d.mp4" % i)
        p = subprocess.Popen([ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H), "-r", str(FPS), "-i", "-",
                              "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", out], stdin=subprocess.PIPE)
        for k in range(int(sd * FPS)):
            p.stdin.write(frame(i, k / FPS, sd).tobytes())
        p.stdin.close()
        if p.wait() != 0:
            raise RuntimeError("ffmpeg failed on scene %d" % i)
        files.append(out)
    with open(os.path.join(tmp, "list.txt"), "w") as f:
        f.write("".join("file '%s'\n" % x for x in files))
    parts = []
    for i, sd in enumerate(scene_durs):
        pth = os.path.join(tmp, "p%d.wav" % i)
        subprocess.run([ff, "-loglevel", "error", "-y", "-i", os.path.join(tmp, "l%d.wav" % i), "-af", "adelay=300|300,apad", "-t", "%.3f" % sd,
                        "-ar", "48000", "-ac", "2", pth], check=True)
        parts.append("file '%s'\n" % pth)
    with open(os.path.join(tmp, "alist.txt"), "w") as f:
        f.write("".join(parts))
    subprocess.run([ff, "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", os.path.join(tmp, "alist.txt"), os.path.join(tmp, "voice.wav")], check=True)
    subprocess.run([ff, "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", os.path.join(tmp, "list.txt"), "-i", os.path.join(tmp, "voice.wav"),
                    "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", path], check=True)
    return sum(scene_durs)


def preview():
    """Once: make the sample video plus two short voice samples in data/video_preview/. Posts nothing."""
    try:
        with open(os.path.join(os.path.dirname(DATA), "social.json"), encoding="utf-8") as f:
            cfg = json.load(f).get("video") or {}
    except (OSError, ValueError):
        cfg = {}
    if not cfg.get("preview"):
        return
    out_dir = os.path.join(DATA, "video_preview")
    state = load_json("video_preview/state.json", {})
    if state.get("done") or state.get("tries", 0) >= 3:
        return
    os.makedirs(out_dir, exist_ok=True)
    state["tries"] = state.get("tries", 0) + 1
    try:
        secs = render(os.path.join(out_dir, "preview-ryan.mp4"), "ryan")
        ff = ffmpeg()
        for v in ("lessac", "amy"):
            w = os.path.join(out_dir, "voice-%s.wav" % v)
            speak(LINES[0][0] + " " + LINES[2][0], w, v)
            subprocess.run([ff, "-loglevel", "error", "-y", "-i", w, "-b:a", "96k", w.replace(".wav", ".mp3")], check=True)
            os.remove(w)
        state.update(done=True, seconds=round(secs, 1), error=None)
        print("video preview made: %.1f s" % secs)
    except Exception as e:  # never break the site update
        state["error"] = "%s: %s" % (type(e).__name__, str(e)[:400])
        print("video preview failed:", state["error"])
    save_json("video_preview/state.json", state)


if __name__ == "__main__":
    if "--local" in sys.argv:  # make the video here with whatever voice works (for testing the drawing)
        render(sys.argv[-1], sys.argv[-2] if len(sys.argv) > 3 else "ryan")
    else:
        preview()
