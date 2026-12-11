"""Draws the ArcadeRacers icon in a 90s arcade-racing logo style: heavy black
italic "AR" lettering on white, a waving checkered flag and red pennant above,
and a dry orange-red brush stroke underneath.

    python make_icon.py <out-folder> [original|night]

"night" draws white letters on a near-black card; its files end in -night.

Writes ArcadeRacers.ico (16-256 px), a 1024 px and a 512 px PNG, and a preview
sheet of every size on light and dark backgrounds."""
import math
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = Path(sys.argv[1])
THEME = sys.argv[2] if len(sys.argv) > 2 else "original"
SUFFIX = "" if THEME == "original" else "-" + THEME
OUT.mkdir(parents=True, exist_ok=True)

SS = 2048
K = SS / 1024
FONT = r"C:\Windows\Fonts\ariblk.ttf"
INK = (8, 14, 24)
WHITE = (255, 255, 255)
THEMES = {
    #           card top        card bottom    letters  letter keyline  flag gap      card edge
    "original": ((255, 255, 255), (228, 233, 242), INK, WHITE, WHITE, INK),
    "night": ((26, 30, 48), (6, 7, 14), WHITE, (14, 16, 28), (14, 16, 28), (70, 78, 100)),
}
BG_TOP, BG_BOT, LETTERS, HALO, FLAG_GAP, EDGE = THEMES[THEME]
BRUSH = (255, 66, 0)


def u(v):
    return v * K


def blank_l():
    return Image.new("L", (SS, SS), 0)


def fill(mask, colour, alpha=255):
    layer = Image.new("RGBA", (SS, SS), tuple(colour[:3]) + (0,))
    layer.putalpha(mask.point(lambda v: v * alpha // 255))
    return layer


def clip(img, mask):
    out = img.copy()
    out.putalpha(Image.fromarray((np.asarray(img.getchannel("A"), np.uint16)
                                  * np.asarray(mask, np.uint16) // 255).astype(np.uint8)))
    return out


def italic_text(text, size, x, y, slant=0.22, tracking=-0.06):
    """Heavy text as a mask, letters set tight, sheared forward."""
    font = ImageFont.truetype(FONT, int(size))
    m = blank_l()
    d = ImageDraw.Draw(m)
    cx = x
    for ch in text:
        d.text((cx, y), ch, font=font, fill=255)
        cx += d.textlength(ch, font=font) + tracking * size
    bbox = m.getbbox()
    base = bbox[3]
    # x_src = x_dst + slant * (y_dst - base): leans forward, bottom edge stays put
    return m.transform((SS, SS), Image.AFFINE, (1, slant, -slant * base, 0, 1, 0),
                       resample=Image.BICUBIC), bbox


def waving_flag(x0, y0, w, h, skew, amp, waves, phase, colours, nx, ny, sub=6):
    """A flag in perspective, waving along its length. colours(i, j) -> rgb or None.
    Returns an RGBA layer."""
    layer = Image.new("RGBA", (SS, SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    def pt(s, t):
        wave = amp * math.sin(2 * math.pi * waves * s + phase) * (0.25 + 0.75 * s)
        return (x0 + s * w + t * skew, y0 + t * h + wave - s * h * 0.18)

    for i in range(nx):
        for j in range(ny):
            col = colours(i, j)
            if col is None:
                continue
            for a in range(sub):
                s0 = (i + a / sub) / nx
                s1 = (i + (a + 1) / sub) / nx
                t0, t1 = j / ny, (j + 1) / ny
                d.polygon([pt(s0, t0), pt(s1 + 0.002, t0), pt(s1 + 0.002, t1 + 0.002),
                           pt(s0, t1 + 0.002)], fill=tuple(col) + (255,))
    return layer


def brush_stroke(path, width, strands=70, seed=7):
    """A dry-brush stroke along `path` (list of points): a solid head that breaks
    into ragged strands toward the tail."""
    rnd = random.Random(seed)
    m = blank_l()
    d = ImageDraw.Draw(m)
    # resample path evenly
    pts = np.array(path, np.float32)
    seg = np.sqrt(((pts[1:] - pts[:-1]) ** 2).sum(1))
    cum = np.concatenate([[0], np.cumsum(seg)])
    total = cum[-1]
    N = 400
    ts = np.linspace(0, total, N)
    xs = np.interp(ts, cum, pts[:, 0])
    ys = np.interp(ts, cum, pts[:, 1])
    tx, ty = np.gradient(xs), np.gradient(ys)
    nl = np.sqrt(tx ** 2 + ty ** 2) + 1e-6
    nx, ny = -ty / nl, tx / nl
    for k in range(strands):
        off = (k / (strands - 1) - 0.5)
        # width tapers toward the tail; strands near the edges end sooner
        end = 1.0 - abs(off) * rnd.uniform(0.3, 0.9) - rnd.uniform(0, 0.25)
        start = abs(off) ** 2 * rnd.uniform(0.05, 0.2)
        n0, n1 = int(start * N), max(int(end * N), int(start * N) + 2)
        line = []
        for q in range(n0, n1):
            p = q / (N - 1)
            wq = width * (1.0 - 0.55 * p)
            jitter = rnd.uniform(-0.01, 0.01) * width
            line.append((xs[q] + nx[q] * (off * wq + jitter), ys[q] + ny[q] * (off * wq + jitter)))
        # break strands into pieces toward the tail (dry brush)
        piece, pieces = [], []
        for idx, ptq in enumerate(line):
            p = (n0 + idx) / (N - 1)
            if p > 0.3 and rnd.random() < 0.02 + 0.06 * p:
                if len(piece) > 1:
                    pieces.append(piece)
                piece = []
                continue
            piece.append(ptq)
        if len(piece) > 1:
            pieces.append(piece)
        for pc in pieces:
            d.line(pc, fill=255, width=max(2, int(width / strands * 1.5)), joint="curve")
    # a rounded, solid head
    hw = width * 0.5
    d.ellipse((xs[0] - hw * 0.95, ys[0] - hw * 0.95, xs[0] + hw * 0.95, ys[0] + hw * 0.95), fill=255)
    # ragged edges: blur, add blocky noise, threshold
    nrng = np.random.default_rng(seed)
    noise = Image.fromarray((nrng.random((SS // 8, SS // 8)) * 255).astype(np.uint8), "L")
    noise = np.asarray(noise.resize((SS, SS), Image.BILINEAR), np.float32)
    b = np.asarray(m.filter(ImageFilter.GaussianBlur(width / 60)), np.float32)
    rough = np.clip((b + (noise - 128) * 0.5 - 100) * 4, 0, 255).astype(np.uint8)
    return Image.fromarray(rough).filter(ImageFilter.GaussianBlur(1.2))


def draw(simple=False):
    pad = u(36 if simple else 52)
    box = (pad, pad, SS - pad, SS - pad)
    radius = u(200)
    tile = blank_l()
    ImageDraw.Draw(tile).rounded_rectangle(box, radius=radius, fill=255)

    # White card with a faint cool shade toward the bottom.
    y = np.linspace(0, 1, SS, dtype=np.float32)[:, None, None]
    top, bot = np.array(BG_TOP, np.float32), np.array(BG_BOT, np.float32)
    bg = Image.fromarray((top * (1 - y) + bot * y).repeat(SS, axis=1).astype(np.uint8),
                         "RGB").convert("RGBA")
    img = clip(bg, tile)

    # Brush stroke: a fast swoosh under the letters, solid on the left,
    # breaking into dry strands to the right.
    if simple:
        path = [(u(110), u(870)), (u(400), u(840)), (u(700), u(790)), (u(960), u(740))]
        bw = u(170)
    else:
        path = [(u(130), u(845)), (u(360), u(815)), (u(610), u(760)), (u(820), u(700)),
                (u(975), u(650))]
        bw = u(150)
    brush = brush_stroke(path, bw, strands=50 if simple else 110)
    img = Image.alpha_composite(img, clip(fill(brush, BRUSH), tile))

    # Flags: a waving checkered flag with a red pennant behind it.
    if not simple:
        red = waving_flag(u(440), u(130), u(330), u(160), u(-70), u(40), 1.3, 0.2,
                          lambda i, j: (232, 24, 32), 1, 1, sub=60)
        chk = waving_flag(u(560), u(205), u(380), u(180), u(-80), u(42), 1.25, 1.2,
                          lambda i, j: INK if (i + j) % 2 == 0 else (255, 255, 255), 6, 3)
        # white edge on the checkered flag so it separates from the red one
        img = Image.alpha_composite(img, red)
        outline = chk.getchannel("A").filter(ImageFilter.GaussianBlur(u(5)))
        outline = outline.point(lambda v: 255 if v > 8 else 0)
        img = Image.alpha_composite(img, fill(outline, FLAG_GAP))
        key = chk.getchannel("A").filter(ImageFilter.GaussianBlur(u(2.5)))
        key = key.point(lambda v: 255 if v > 20 else 0)
        img = Image.alpha_composite(img, fill(key, INK))
        img = Image.alpha_composite(img, chk)

    # Lettering: heavy black italic "AR", tight, with a white keyline so it
    # sits cleanly over the brush stroke.
    if simple:
        text, bbox = italic_text("AR", u(540), u(80), u(40), slant=0.18, tracking=-0.07)
    else:
        text, bbox = italic_text("AR", u(470), u(110), u(240), slant=0.22, tracking=-0.06)
    halo = text.filter(ImageFilter.GaussianBlur(u(9 if simple else 7)))
    halo = halo.point(lambda v: 255 if v > 6 else 0)
    img = Image.alpha_composite(img, clip(fill(halo, HALO), tile))
    img = Image.alpha_composite(img, clip(fill(text, LETTERS), tile))

    # Keyline around the card so it reads on white desktops.
    edge = Image.new("RGBA", (SS, SS), (0, 0, 0, 0))
    ImageDraw.Draw(edge).rounded_rectangle(box, radius=radius, outline=EDGE + (255,),
                                           width=int(u(14 if simple else 10)))
    return Image.alpha_composite(img, edge)


full = draw(simple=False)
small = draw(simple=True)

master = full.resize((1024, 1024), Image.LANCZOS)
master.save(OUT / f"ArcadeRacers-icon-1024{SUFFIX}.png")
master.resize((512, 512), Image.LANCZOS).save(OUT / f"ArcadeRacers-icon-512{SUFFIX}.png")

frames = {s: (full if s >= 40 else small).resize((s, s), Image.LANCZOS)
          for s in (256, 128, 96, 64, 48, 40, 32, 24, 20, 16)}
order = sorted(frames, reverse=True)
frames[order[0]].save(OUT / f"ArcadeRacers{SUFFIX}.ico", format="ICO", sizes=[(s, s) for s in order],
                      append_images=[frames[s] for s in order[1:]])

W = sum(order) + 20 * (len(order) + 1)
sheet = Image.new("RGBA", (W, 600), (24, 26, 34, 255))
ImageDraw.Draw(sheet).rectangle((0, 0, W, 300), fill=(238, 240, 245, 255))
x = 20
for s in order:
    for top in (0, 300):
        sheet.alpha_composite(frames[s], (x, top + (300 - s) // 2))
    x += s + 20
sheet.save(OUT / f"preview-sizes{SUFFIX}.png")

print("ico sizes:", sorted(Image.open(OUT / f"ArcadeRacers{SUFFIX}.ico").info.get("sizes", [])))
