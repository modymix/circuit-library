"""Style kit for the circuit plate library.

One wood table, one light, one wire gauge, one chrome joint, one label system.
Everything on every plate comes from this file, so plates stay in one family.
"""
import re

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# ---------------------------------------------------------------- canvas ----
PLATE = 2048
SS = 2                  # supersampling for vector work
MARGIN = 96
FOOTER_H = 210
GRID = 32

# minimums, enforced by the checklist
MIN_BODY = 120          # shortest side of a component body
MIN_LEAD = 54
MIN_WIRE = 20           # wire stroke
MIN_LABEL = 34          # smallest label type size
MIN_CLEAR = 26

# ---------------------------------------------------------------- palette ---
INK = (26, 26, 28)
INK_SOFT = (92, 88, 84)
PAPER = (255, 255, 255)

WIRE_RED = (198, 30, 30)
WIRE_BLACK = (26, 26, 28)
WIRE_RED_HI = (255, 120, 110)
WIRE_BLACK_HI = (128, 130, 136)

CHIP_YELLOW = (246, 206, 52)
CHIP_BLUE = (26, 74, 156)
CHIP_RED = (196, 26, 26)
CHIP_BLACK = (22, 22, 24)
CHIP_WHITE = (250, 248, 244)

MAT = {
    "ceramic_orange": (222, 112, 40),
    "ceramic_cream": (236, 208, 188),
    "ceramic_beige": (206, 176, 126),
    "ceramic_white": (238, 236, 228),
    "ceramic_yellow": (222, 186, 62),
    "ceramic_black": (46, 46, 50),
    "plastic_blue": (30, 74, 168),
    "plastic_black": (32, 32, 36),
    "plastic_green": (26, 120, 64),
    "plastic_red": (188, 34, 30),
    "plastic_clear": (238, 242, 246),
    "metal": (188, 192, 198),
    "aluminium": (210, 213, 218),
    "solder": (200, 204, 210),
}

FONTS = {
    "sans": "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "sans_b": "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "sans_xb": "/usr/share/fonts/truetype/noto/NotoSans-ExtraBold.ttf",
    "sans_l": "/usr/share/fonts/truetype/noto/NotoSans-Light.ttf",
    "mono": "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "mono_b": "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "ar": "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
    "ar_b": "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf",
    "ar_m": "/usr/share/fonts/truetype/noto/NotoSansArabic-Medium.ttf",
}
_fc = {}


def font(name, size):
    k = (name, int(size))
    if k not in _fc:
        _fc[k] = ImageFont.truetype(FONTS[name], int(size))
    return _fc[k]


AR_MAP = {"sans": "ar", "sans_l": "ar", "sans_b": "ar_b", "sans_xb": "ar_b",
          "mono": "ar", "mono_b": "ar_b"}


def has_arabic(s):
    return any("\u0600" <= ch <= "\u06ff" for ch in s)


def pick_font(name, text):
    if has_arabic(text) and name in AR_MAP:
        return AR_MAP[name]
    return name



_AR = ("\u0621-\u065f\u0660-\u06d3\u06d6-\u06ed\u06fa-\u06ff"
       "\ufb50-\ufdff\ufe70-\ufeff")
_RUN = re.compile("([" + _AR + "]+)")


def split_runs(text):
    """Split into (chunk, is_arabic) runs so each script gets its own font."""
    out = []
    for chunk in _RUN.split(text):
        if not chunk:
            continue
        out.append((chunk, bool(_RUN.fullmatch(chunk))))
    return out


def rich_w(draw, text, size, weight="bold"):
    total = 0
    for chunk, ar in split_runs(text):
        nm = "ar_b" if (ar and weight == "bold") else "ar" if ar else (
            "sans_xb" if weight == "bold" else "sans")
        f = font(nm, size)
        if ar:
            b = draw.textbbox((0, 0), chunk, font=f, direction="rtl", language="ar")
        else:
            b = draw.textbbox((0, 0), chunk, font=f)
        total += b[2] - b[0]
    return total


def rich_h(draw, text, size, weight="bold"):
    """Real ink height of the tallest run, not the font size."""
    best = 0
    for chunk, ar in split_runs(text):
        nm = ("ar_b" if weight == "bold" else "ar") if ar else (
            "sans_xb" if weight == "bold" else "sans")
        f = font(nm, size)
        if ar:
            b = draw.textbbox((0, 0), chunk, font=f, direction="rtl", language="ar")
        else:
            b = draw.textbbox((0, 0), chunk, font=f)
        best = max(best, b[3] - b[1], b[1] * -1)
    return best or int(size * 0.75)


def chip_size(draw, title, sub, size=62, sub_size=34, pad=(28, 18), gap=10):
    tw = rich_w(draw, title, size, "bold")
    th = rich_h(draw, title, size, "bold")
    if sub:
        sw = rich_w(draw, sub, sub_size, "regular")
        sh = rich_h(draw, sub, sub_size, "regular")
    else:
        sw = sh = 0
    w = max(tw, sw) + pad[0] * 2
    h = pad[1] * 2 + th + ((gap + sh) if sub else 0)
    return w, h, th, sh, gap


def draw_rich(draw, xy, text, size, fill, anchor="la", weight="bold",
              line_gap=0):
    """Draw mixed Arabic/Latin text with the right font per run.

    anchor: "la" left, "ma" centre, "ra" right. RTL order is preserved.
    """
    w = rich_w(draw, text, size, weight)
    x, y = xy
    if anchor == "ma":
        x -= w / 2
    elif anchor == "ra":
        x -= w
    runs = split_runs(text)
    if has_arabic(text):
        runs = list(reversed(runs))
        for chunk, ar in runs:
            nm = ("ar_b" if weight == "bold" else "ar") if ar else (
                "sans_xb" if weight == "bold" else "sans")
            f = font(nm, size)
            if ar:
                b = draw.textbbox((0, 0), chunk, font=f, direction="rtl", language="ar")
            else:
                b = draw.textbbox((0, 0), chunk, font=f)
            cw = b[2] - b[0]
            draw.text((x + cw, y), chunk, font=f, fill=fill, anchor="ra",
                      direction="rtl" if ar else "ltr",
                      language="ar" if ar else "en")
            x += cw
    else:
        for chunk, ar in runs:
            nm = "sans_xb" if weight == "bold" else "sans"
            f = font(nm, size)
            b = draw.textbbox((0, 0), chunk, font=f)
            cw = b[2] - b[0]
            draw.text((x, y), chunk, font=f, fill=fill, anchor="la")
            x += cw
    return w


def draw_text(draw, xy, text, name="sans", size=32, fill=INK, anchor="la",
              rtl=False, stroke=0, stroke_fill=None):
    name = pick_font(name, text)
    rtl = rtl or has_arabic(text)
    f = font(name, size)
    kw = dict(font=f, fill=fill, anchor=anchor)
    if stroke:
        kw["stroke_width"] = stroke
        kw["stroke_fill"] = stroke_fill or fill
    if rtl or name.startswith("ar"):
        draw.text(xy, text, direction="rtl", language="ar", **kw)
    else:
        draw.text(xy, text, **kw)


def text_w(draw, text, name="sans", size=32, rtl=False):
    name = pick_font(name, text)
    rtl = rtl or has_arabic(text)
    f = font(name, size)
    if rtl or name.startswith("ar"):
        b = draw.textbbox((0, 0), text, font=f, direction="rtl", language="ar")
    else:
        b = draw.textbbox((0, 0), text, font=f)
    return b[2] - b[0], b[3] - b[1]


# ------------------------------------------------------------- geometry ----
def sdf_rrect(x, y, w, h, r):
    r = min(r, w / 2, h / 2)
    qx = np.abs(x) - (w / 2 - r)
    qy = np.abs(y) - (h / 2 - r)
    return (np.hypot(np.maximum(qx, 0), np.maximum(qy, 0))
            + np.minimum(np.maximum(qx, qy), 0) - r)


def sdf_disc(x, y, r):
    return np.hypot(x, y) - r


def mask_of(size, fn, scale=SS):
    w, h = int(size[0] * scale), int(size[1] * scale)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = fn(xx - w / 2.0, yy - h / 2.0)
    return d <= 0


def down(img, factor=SS):
    w, h = img.size
    return img.resize((max(1, w // factor), max(1, h // factor)), Image.LANCZOS)


LIGHT = np.array([-0.42, -0.66, 0.62]); LIGHT /= np.linalg.norm(LIGHT)
HALF = LIGHT + np.array([0, 0, 1.0]); HALF /= np.linalg.norm(HALF)


def shade(mask, base, bevel=12, ambient=0.44, diffuse=0.86, spec=0.60,
          shininess=44, tex=0.0, seed=0, rim=0.84):
    """Shade a boolean mask into RGBA with the library's single light."""
    h, w = mask.shape
    m = mask.astype(np.float32)
    b = np.array(Image.fromarray((m * 255).astype(np.uint8)).filter(
        ImageFilter.GaussianBlur(max(1.0, bevel * SS * 0.55))), np.float32) / 255.0
    t = np.clip((b - 0.50) * 2.2, 0, 1)
    height = np.sqrt(np.clip(1 - (1 - t) ** 2, 0, 1))
    gy, gx = np.gradient(height)
    nx, ny = -gx * bevel * SS * 1.9, -gy * bevel * SS * 1.9
    nz = np.full_like(nx, 0.60)
    ln = np.sqrt(nx ** 2 + ny ** 2 + nz ** 2) + 1e-6
    nx, ny, nz = nx / ln, ny / ln, nz / ln
    diff = np.clip(nx * LIGHT[0] + ny * LIGHT[1] + nz * LIGHT[2], 0, 1)
    hdot = np.clip(nx * HALF[0] + ny * HALF[1] + nz * HALF[2], 0, 1)
    spec_v = (hdot ** shininess) * spec
    if tex:
        rng = np.random.default_rng(seed or 7)
        grain = rng.normal(0, 1, (h, w)).astype(np.float32)
        grain = np.array(Image.fromarray(((grain * .5 + .5) * 255).clip(0, 255)
                                         .astype(np.uint8))
                         .filter(ImageFilter.GaussianBlur(.7)), np.float32)
        grain = (grain / 255.0 - 0.5) * 2.0
    else:
        grain = 0.0
    col = np.array(base, np.float32)
    out = np.zeros((h, w, 3), np.float32)
    for i in range(3):
        v = col[i] * (ambient + diffuse * diff) + 255 * spec_v
        if tex:
            v = v * (1.0 + grain * tex)
        out[..., i] = v
    out *= (rim + (1 - rim) * np.clip(height * 1.25, 0, 1))[..., None]
    alpha = np.clip(b * 1.7, 0, 1)[..., None] * 255
    return Image.fromarray(np.dstack([np.clip(out, 0, 255), alpha])
                           .astype(np.uint8), "RGBA")


def soft_shadow(size, mask, offset=(10, 18), blur=16, opacity=0.30):
    pad = blur * 3
    big = Image.new("L", (size[0] + pad * 2, size[1] + pad * 2), 0)
    big.paste(Image.fromarray((mask * 255).astype(np.uint8)), (pad, pad))
    big = big.filter(ImageFilter.GaussianBlur(blur))
    a = np.array(big, np.float32) / 255.0 * opacity
    out = np.zeros((big.size[1], big.size[0], 4), np.uint8)
    out[..., 0:3] = 24
    out[..., 3] = (a * 255).astype(np.uint8)
    return Image.fromarray(out, "RGBA").crop(
        (pad - offset[0], pad - offset[1],
         pad - offset[0] + size[0], pad - offset[1] + size[1]))


def place_part(canvas, part, xy, shadow=(10, 20), blur=15, opacity=0.34):
    """Drop a rendered part on the plate with a contact shadow."""
    a = np.array(part.split()[-1]) / 255.0
    sh = soft_shadow(part.size, a > 0.45, shadow, blur, opacity)
    canvas.alpha_composite(sh, (int(xy[0]), int(xy[1])))
    canvas.alpha_composite(part, (int(xy[0]), int(xy[1])))


# ------------------------------------------------------------------ wood ----
def wood_background(size, seed=11):
    """Warm oak table: straight grain, long pores, faint plank seams."""
    w, h = size
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    small = rng.normal(0, 1, (max(2, h // 96), max(2, w // 10))).astype(np.float32)
    warp = np.array(Image.fromarray(((small * .25 + .5) * 255).clip(0, 255)
                                    .astype(np.uint8)).resize((w, h), Image.BICUBIC),
                    np.float32) / 255.0 - 0.5
    warp = np.array(Image.fromarray(((warp * .5 + .5) * 255).clip(0, 255)
                                    .astype(np.uint8))
                    .filter(ImageFilter.GaussianBlur(3)), np.float32) / 255.0 - 0.5
    u = xx / 19.0 + warp * 5.2 + yy * 0.004
    grain = np.sin(u * np.pi)
    grain = np.sign(grain) * np.abs(grain) ** 0.6
    u2 = xx / 71.0 + warp * 2.4 + yy * 0.002
    grain2 = np.sin(u2 * np.pi)
    streak = rng.normal(0, 1, (1, w)).astype(np.float32)
    streak = np.array(Image.fromarray(((streak * .2 + .5) * 255).clip(0, 255)
                                      .astype(np.uint8)).resize((w, h), Image.BICUBIC),
                      np.float32) / 255.0 - 0.5
    pores = rng.normal(0, 1, (h, w)).astype(np.float32)
    pores = np.array(Image.fromarray(((pores * .5 + .5) * 255).clip(0, 255)
                                     .astype(np.uint8))
                     .filter(ImageFilter.GaussianBlur(0.5)), np.float32) / 255.0 - 0.5
    base = np.array([196, 132, 84], np.float32)
    dark = np.array([150, 92, 52], np.float32)
    k = np.clip(0.30 + grain * 0.30 + grain2 * 0.10 + streak * 0.55
                + pores * 0.30, 0, 1)[..., None]
    img = base * (1 - k) + dark * k
    seam = np.zeros((h, w), np.float32)
    for sx in (w * 0.34, w * 0.72):
        seam += np.exp(-((xx - sx) ** 2) / (2 * 3.0 ** 2))
    img *= (1 - 0.30 * np.clip(seam, 0, 1))[..., None]
    lx = (xx / w - 0.34) ** 2 + (yy / h - 0.28) ** 2
    img *= (1.05 - 0.26 * np.clip(lx, 0, 1.7))[..., None]
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB").convert("RGBA")


# ----------------------------------------------------------------- wires ----
def wire_layer(size, paths, width=MIN_WIRE):
    """Render all wires at once so joints merge cleanly.

    paths: list of (points, color). Rounded joins and caps, shadow, top light.
    """
    S = SS
    W, H = size[0] * S, size[1] * S
    body = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(body)
    for pts, col in paths:
        p = [(x * S, y * S) for x, y in pts]
        d.line(p, fill=col + (255,), width=int(width * S), joint="curve")
        r = width * S / 2
        for q in (p[0], p[-1]):
            d.ellipse([q[0] - r, q[1] - r, q[0] + r, q[1] + r], fill=col + (255,))
    body = down(body, S)
    # shadow under the wires
    a = np.array(body.split()[-1], np.float32) / 255.0
    sh = soft_shadow(body.size, a > 0.4, (8, 16), 12, 0.38)
    out = Image.new("RGBA", size, (0, 0, 0, 0))
    out.alpha_composite(sh, (0, 0))
    out.alpha_composite(body, (0, 0))
    # specular stripe along the top of the insulation
    hi = Image.new("RGBA", size, (0, 0, 0, 0))
    dh = ImageDraw.Draw(hi)
    for pts, col in paths:
        top = tuple(int(min(255, c + 105)) for c in col) + (110,)
        off = -width * 0.24
        dh.line([(x, y + off) for x, y in pts], fill=top,
                width=max(2, int(width * 0.22)), joint="curve")
    hi = hi.filter(ImageFilter.GaussianBlur(1.6))
    hi.putalpha(Image.composite(hi.split()[-1], Image.new("L", size, 0),
                                body.split()[-1].point(lambda v: 255 if v > 200 else 0)))
    out.alpha_composite(hi, (0, 0))
    return out


def chrome_ball(diameter=58, seed=3):
    """Polished steel sphere used at every electrical joint."""
    S = 3
    n = int(diameter * S)
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    cx = cy = n / 2.0
    r = n / 2.0 - 1
    nx = (xx - cx) / r
    ny = (yy - cy) / r
    d2 = nx ** 2 + ny ** 2
    inside = d2 <= 1.0
    nz = np.sqrt(np.clip(1 - d2, 0, 1))
    L = np.array([-0.42, -0.55, 0.72]); L /= np.linalg.norm(L)
    diff = np.clip(nx * L[0] + ny * L[1] + nz * L[2], 0, 1)
    Hv = L + np.array([0, 0, 1.0]); Hv /= np.linalg.norm(Hv)
    hd = np.clip(nx * Hv[0] + ny * Hv[1] + nz * Hv[2], 0, 1)
    spec = hd ** 60
    # environment reflection band: warm table below, cool sky above
    env = np.clip(ny * 0.6 + 0.5, 0, 1)
    base = np.array([150, 154, 160], np.float32) * (0.35 + 0.85 * diff)[..., None]
    base = base + np.array([240, 232, 220], np.float32) * (env ** 2)[..., None] * 0.22
    base = base + 255 * (spec ** 1.0)[..., None] * 0.95
    rim = np.clip((1 - nz) * 3.2, 0, 1) ** 2
    base = base * (1 - rim[..., None] * 0.35) + np.array([70, 74, 82]) * rim[..., None] * 0.35
    alpha = np.clip((1.0 - d2) * n, 0, 255)
    im = Image.fromarray(np.dstack([np.clip(base, 0, 255), alpha])
                         .astype(np.uint8), "RGBA")
    return down(im, S)


# ---------------------------------------------------------------- labels ----
CHIP_STYLES = {
    "value": (CHIP_YELLOW, (24, 20, 10), (150, 104, 0)),
    "name": (CHIP_BLUE, CHIP_WHITE, (10, 34, 78)),
    "polar": (CHIP_RED, CHIP_WHITE, (110, 12, 12)),
    "plain": (CHIP_BLACK, CHIP_WHITE, (0, 0, 0)),
    "light": (CHIP_WHITE, (28, 28, 30), (188, 184, 176)),
}


def chip(draw, box, title, sub=None, style="value", size=54, sub_size=30,
         pad=(28, 18), radius=22, align="center"):
    """Draw a label chip. Returns the box actually used."""
    x0, y0, x1, y1 = box
    bg, fg, edge = CHIP_STYLES[style]
    w = x1 - x0
    tw, th = text_w(draw, title, "sans_xb", size)
    sw, sh = (0, 0)
    if sub:
        sw, sh = text_w(draw, sub, "sans_b", sub_size)
    need_w = max(tw, sw) + pad[0] * 2
    need_h = th + (sh + 10 if sub else 0) + pad[1] * 2
    box = (x0, y0, max(x1, x0 + need_w), max(y1, y0 + need_h))
    # shadow + body
    sh_img = Image.new("RGBA", (int(box[2] - box[0]) + 40, int(box[3] - box[1]) + 40),
                       (0, 0, 0, 0))
    ImageDraw.Draw(sh_img).rounded_rectangle(
        [18, 22, 18 + box[2] - box[0], 22 + box[3] - box[1]],
        radius=radius, fill=(20, 14, 8, 90))
    return box, (bg, fg, edge, tw, th, sw, sh)


def draw_chip(canvas, box, title, sub=None, style="value", size=54,
              sub_size=30, pad=(28, 18), radius=22, outline=5):
    """Draw a label chip sized by measured text, never by the font size."""
    bg, fg, edge = CHIP_STYLES[style]
    d0 = ImageDraw.Draw(canvas)
    w, h, th, sh, gap = chip_size(d0, title, sub, size, sub_size, pad)
    x0, y0 = box[0], box[1]
    sh_img = Image.new("RGBA", (int(w) + 60, int(h) + 60), (0, 0, 0, 0))
    ImageDraw.Draw(sh_img).rounded_rectangle(
        [26, 30, 26 + w, 30 + h], radius=radius, fill=(24, 16, 8, 105))
    sh_img = sh_img.filter(ImageFilter.GaussianBlur(7))
    canvas.alpha_composite(sh_img, (int(x0) - 26, int(y0) - 26))
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle([x0, y0, x0 + w, y0 + h], radius=radius, fill=bg,
                        outline=edge, width=outline)
    cx = x0 + w / 2
    draw_rich(d, (cx, y0 + pad[1]), title, size, fg, anchor="ma", weight="bold")
    if sub:
        draw_rich(d, (cx, y0 + pad[1] + th + gap), sub, sub_size, fg,
                  anchor="ma", weight="regular")
    return (x0, y0, x0 + w, y0 + h)


def leader(draw, start, end, color=(255, 255, 255), width=7, head=26,
           outline=(40, 26, 14)):
    """Straight pointer with a solid head, from a chip edge to the part."""
    sx, sy = start
    ex, ey = end
    dx, dy = ex - sx, ey - sy
    ln = max(1e-3, (dx * dx + dy * dy) ** 0.5)
    ux, uy = dx / ln, dy / ln
    tip = (ex, ey)
    base = (ex - ux * head, ey - uy * head)
    left = (base[0] - uy * head * 0.42, base[1] + ux * head * 0.42)
    right = (base[0] + uy * head * 0.42, base[1] - ux * head * 0.42)
    draw.line([start, (base[0], base[1])], fill=outline, width=width + 6,
              joint="curve")
    draw.line([start, (base[0], base[1])], fill=color, width=width, joint="curve")
    draw.polygon([tip, left, right], fill=color, outline=outline)
