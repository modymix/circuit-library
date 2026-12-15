"""Component renderers.

Every part is built from the material kit: same light, same tinned metal, same
printed-ink colour. Each part is exported once as a transparent PNG; the
generator only ever places assets and reads their pin coordinates.
"""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageChops

import mat
from style import font, text_w

BAND = {
    "black": (30, 30, 32), "brown": (96, 60, 34), "red": (182, 28, 28),
    "orange": (228, 112, 28), "yellow": (236, 198, 56), "green": (34, 120, 62),
    "blue": (34, 76, 168), "violet": (110, 60, 150), "grey": (142, 142, 146),
    "white": (238, 236, 230), "gold": (200, 158, 72), "silver": (196, 200, 206),
}

CERAMIC_BODY = {
    "carbon": (208, 178, 126),
    "metalfilm": (58, 96, 168),
    "cement": (232, 228, 216),
    "wirewound": (226, 220, 206),
}


class Part:
    def __init__(self, img, pins, body, name="", meta=None):
        self.img = img
        self.pins = pins
        self.body = body
        self.name = name
        self.meta = meta or {}

    @property
    def size(self):
        return self.img.size


def _rot90_pins(pins, size, turns):
    """Rotate pin coordinates clockwise by 90*turns, returning new size."""
    w, h = size
    out = {}
    for k, (x, y) in pins.items():
        for _ in range(turns % 4):
            x, y = h - 1 - y, x
            w, h = h, w
        out[k] = (x, y)
    return out, (w, h)


def rotate(part, turns):
    turns %= 4
    if not turns:
        return part
    img = part.img.rotate(-90 * turns, expand=True)
    pins, size = _rot90_pins(part.pins, part.img.size, turns)
    # body box rotates too
    x0, y0, x1, y1 = part.body
    for _ in range(turns):
        w, h = part.img.size
        x0, y0, x1, y1 = h - y1, x0, h - x0, y1
        x1, y1 = x1, y1
    return Part(img, pins, (0, 0, img.size[0], img.size[1]), part.name, part.meta)


# ------------------------------------------------------------- resistor ----
def resistor(bands=("brown", "black", "orange", "gold"), body="carbon",
             w=470, h=180, body_frac=0.64):
    bw, bh = int(w * body_frac), int(h * 0.68)
    ll = (w - bw) // 2
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cy = h // 2
    lead = mat.metal_lead(ll + 14, 20, "h")
    img.alpha_composite(lead, (0, cy - 10))
    img.alpha_composite(lead.transpose(Image.FLIP_LEFT_RIGHT), (w - ll - 14, cy - 10))
    bodyimg = mat.cyl((bw, bh), CERAMIC_BODY[body], axis="h", amb=0.46,
                      diff=0.86, spec=0.34, shin=30, grain=0.03)
    img.alpha_composite(bodyimg, (ll, cy - bh // 2))
    # colour bands
    mask = Image.new("L", (bw, bh), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, bw - 1, bh - 1], radius=bh / 2, fill=255)
    layer = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    step = bw * 0.56 / max(1, len(bands))
    for i, b in enumerate(bands):
        x0 = bw * 0.20 + step * i
        d.rectangle([x0, 0, x0 + step * 0.60, bh], fill=BAND[b] + (255,))
    # band edges get a slight cylinder shade so they wrap the body
    yy = np.arange(bh)[:, None].astype(np.float32) / bh * 2 - 1
    sh = np.clip(1 - 0.30 * np.abs(yy) ** 2, 0, 1)
    arr = np.array(layer, np.float32)
    arr[..., :3] *= sh[..., None] * 0.92 + 0.08
    layer = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA")
    layer.putalpha(ImageChops.multiply(layer.split()[-1], mask))
    img.alpha_composite(layer, (ll, cy - bh // 2))
    img = mat.gloss(img, (ll + bw * 0.06, cy - bh * 0.34, ll + bw * 0.94, cy - bh * 0.12),
                    opacity=54, radius=10)
    pins = {"1": (6, cy), "2": (w - 6, cy)}
    return Part(img, pins, (ll, cy - bh // 2, ll + bw, cy + bh // 2), "resistor")


# ------------------------------------------------------------------ LDR ----
def ldr(w=340, h=520, disc=280):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cx = w // 2
    top = 6
    r = disc // 2
    lead_len = h - disc - 26
    for dx in (-r * 0.40, r * 0.40):
        img.alpha_composite(mat.metal_lead(lead_len, 19, "v"),
                            (int(cx + dx - 9), int(top + disc - 30)))
    body = mat.disc((disc, disc), (228, 118, 42), amb=0.46, diff=0.74, spec=0.34,
                    shin=22, grain=0.04, seed=2, bulge=0.55)
    img.alpha_composite(body, (cx - r, top))
    fw, fh = int(disc * 0.76), int(disc * 0.82)
    fx0, fy0 = int(cx - fw / 2), int(top + (disc - fh) / 2)
    face = mat.disc((fw, fh), (238, 216, 198), amb=0.54, diff=0.66, spec=0.20,
                    shin=16, grain=0.03, seed=5)
    img.alpha_composite(face, (fx0, fy0))
    # serpentine track: even zig-zag with round turns
    track = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(track)
    tx0, tx1 = fx0 + fw * 0.22, fx0 + fw * 0.78
    ty0, ty1 = fy0 + fh * 0.26, fy0 + fh * 0.74
    n = 4
    step = (ty1 - ty0) / n
    pts = [(tx1, ty0 - fh * 0.14), (tx1, ty0)]
    y = ty0
    left = True
    for i in range(n):
        x = tx0 if left else tx1
        pts += [(x, y), (x, y + step)]
        y += step
        left = not left
    pts.append((tx1 if not left else tx0, y))
    pts.append((tx1 if not left else tx0, y + fh * 0.12))
    d.line(pts, fill=(148, 42, 30, 255), width=int(disc * 0.050), joint="curve")
    d.line(pts, fill=(198, 76, 54, 135), width=int(disc * 0.017), joint="curve")
    face_mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(face_mask).ellipse([fx0 + 5, fy0 + 5, fx0 + fw - 5, fy0 + fh - 5],
                                      fill=255)
    track.putalpha(ImageChops.multiply(track.split()[-1], face_mask))
    img.alpha_composite(track)
    pins = {"1": (int(cx - r * 0.40), h - 6), "2": (int(cx + r * 0.40), h - 6)}
    return Part(img, pins, (cx - r, top, cx + r, top + disc), "ldr")


# --------------------------------------------------------------- battery ----
def battery(w=340, h=900, colour=(28, 72, 168), text=("3.7 Volt", "Battery"),
            terminal=True):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cx = w // 2
    bw = int(w * 0.80)
    cap_h = int(h * 0.050)
    x0 = cx - bw // 2
    top = cap_h
    bh = h - cap_h * 2
    img.alpha_composite(mat.cyl((bw, bh), colour, axis="v", amb=0.38, diff=0.94,
                                spec=0.62, shin=20, grain=0.02), (x0, top))
    # metal shoulders top and bottom
    for y in (top - cap_h // 2, top + bh - cap_h // 2):
        img.alpha_composite(mat.box((bw, cap_h), (202, 206, 212), radius=3,
                                    amb=0.55, diff=0.55, spec=0.8, shin=20,
                                    bevel=4), (x0, y))
    # top face ellipse for a cylinder read
    face = mat.disc((bw, int(bw * 0.14)), (218, 222, 228), amb=0.62, diff=0.6,
                    spec=0.6, shin=14, bulge=0.5)
    img.alpha_composite(face, (x0, top - cap_h - int(bw * 0.035)))
    if terminal:
        nub = mat.cyl((int(bw * 0.30), int(cap_h * 0.85)), (208, 212, 218),
                      axis="v", amb=0.55, spec=0.9)
        img.alpha_composite(nub, (int(cx - bw * 0.15), int(top - cap_h - cap_h * 0.75)))
    # printed wrap: two measured lines, no overlap possible
    lab = Image.new("RGBA", (int(bh * 0.80), int(bw * 0.86)), (0, 0, 0, 0))
    dl = ImageDraw.Draw(lab)
    fs1, fs2 = int(bw * 0.24), int(bw * 0.28)
    b1 = dl.textbbox((0, 0), text[0], font=font("sans_b", fs1))
    b2 = dl.textbbox((0, 0), text[1], font=font("sans_xb", fs2))
    h1, h2 = b1[3] - b1[1], b2[3] - b2[1]
    gap = 14
    total = h1 + gap + h2
    y = (lab.size[1] - total) / 2 - b1[1]
    dl.text((lab.size[0] / 2, y), text[0], font=font("sans_b", fs1),
            fill=(244, 244, 250, 255), anchor="ma")
    y = y + b1[3] + gap - b2[1]
    dl.text((lab.size[0] / 2, y), text[1], font=font("sans_xb", fs2),
            fill=(244, 244, 250, 255), anchor="ma")
    lab = lab.rotate(90, expand=True)
    body_mask = Image.new("L", (bw, bh), 0)
    ImageDraw.Draw(body_mask).rounded_rectangle([0, 0, bw - 1, bh - 1],
                                                radius=bw * 0.14, fill=255)
    lab.putalpha(ImageChops.multiply(lab.split()[-1], body_mask))
    img.alpha_composite(lab, (x0, top))
    d = ImageDraw.Draw(img)
    d.text((cx, top + bh * 0.055), "+", font=font("sans_xb", int(bw * 0.26)),
           fill=(250, 250, 252), anchor="mm")
    d.text((cx, top + bh * 0.955), "–", font=font("sans_xb", int(bw * 0.26)),
           fill=(250, 250, 252), anchor="mm")
    img = mat.gloss(img, (x0 + bw * 0.05, top, x0 + bw * 0.24, top + bh),
                    opacity=52, radius=bw * 0.10)
    pins = {"+": (cx, 6), "-": (cx, h - 6)}
    return Part(img, pins, (x0, top, x0 + bw, top + bh), "battery")


# ------------------------------------------------------------------- LED ----
def led(w=240, h=470, colour=(212, 30, 28), lens=210):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cx = w // 2
    top = 4
    dw = int(w * 0.78)
    for dx, ln in ((-dw * 0.19, h - lens - 4), (dw * 0.19, h - lens - 50)):
        img.alpha_composite(mat.metal_lead(int(ln), 16, "v"),
                            (int(cx + dx - 8), int(top + lens - 18)))
    # lens: straight cylinder with a hemispherical top
    body = Image.new("RGBA", (dw, lens + dw // 2), (0, 0, 0, 0))
    body.alpha_composite(mat.cyl((dw, int(lens * 0.72)), colour, axis="v",
                                 amb=0.30, diff=0.95, spec=0.85, shin=40),
                         (0, int(lens * 0.28)))
    dome = mat.disc((dw, dw), colour, amb=0.30, diff=0.95, spec=0.85, shin=40)
    dome = dome.crop((0, 0, dw, dw // 2))
    body.alpha_composite(dome, (0, 0))
    a = np.array(body, np.float32)
    hh, ww = a.shape[:2]
    yy, xx = np.mgrid[0:hh, 0:ww].astype(np.float32)
    glow = np.exp(-(((xx - ww * 0.50) / (ww * 0.26)) ** 2 +
                    ((yy - hh * 0.46) / (hh * 0.16)) ** 2))
    a[..., :3] = np.clip(a[..., :3] + glow[..., None] * np.array([255, 236, 196]) * 0.75,
                         0, 255)
    body = Image.fromarray(a.astype(np.uint8), "RGBA")
    img.alpha_composite(body, (cx - dw // 2, top))
    fl = mat.cyl((int(dw * 1.02), int(lens * 0.07)), colour, axis="v", amb=0.26,
                 spec=0.55)
    img.alpha_composite(fl, (int(cx - dw * 0.53), int(top + lens - lens * 0.05)))
    pins = {"A": (int(cx - dw * 0.19), h - 6), "K": (int(cx + dw * 0.19), h - 6)}
    return Part(img, pins, (cx - dw // 2, top, cx + dw // 2, top + lens), "led")


# ------------------------------------------------------------ transistor ----
def transistor(w=300, h=420, label="BC547"):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cx = w // 2
    bw, bh = int(w * 0.72), int(h * 0.44)
    top = 10
    leg_len = h - bh - top + 22
    for dx in (-bw * 0.30, 0, bw * 0.30):
        img.alpha_composite(mat.metal_lead(int(leg_len), 15, "v"),
                            (int(cx + dx - 7), int(top + bh - 18)))
    body = mat.box((bw, bh), (38, 38, 42), radius=int(bw * 0.42), amb=0.40,
                   diff=0.60, spec=0.42, shin=26, bevel=8)
    img.alpha_composite(body, (cx - bw // 2, top))
    d = ImageDraw.Draw(img)
    d.text((cx, top + bh * 0.55), label, font=font("sans_b", int(bh * 0.19)),
           fill=(206, 208, 214), anchor="mm")
    d.rounded_rectangle([cx - bw * 0.34, top + bh * 0.20, cx + bw * 0.34,
                         top + bh * 0.235], radius=3, fill=(96, 98, 104, 110))
    pins = {"1": (int(cx - bw * 0.30), h - 6), "2": (cx, h - 6),
            "3": (int(cx + bw * 0.30), h - 6)}
    return Part(img, pins, (cx - bw // 2, top, cx + bw // 2, top + bh), "transistor")


# ---------------------------------------------------------------- switch ----
def switch(w=420, h=300, label=("I", "O")):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    bw, bh = int(w * 0.58), int(h * 0.60)
    x0, y0 = (w - bw) // 2, int(h * 0.18)
    for x in (0, x0 + bw - 12):
        img.alpha_composite(mat.metal_lead((w - bw) // 2 + 16, 20, "h"),
                            (x, y0 + bh // 2 - 10))
    body = mat.box((bw, bh), (30, 30, 34), radius=14, amb=0.44, diff=0.55,
                   spec=0.34, shin=24, bevel=6)
    img.alpha_composite(body, (x0, y0))
    lw, lh = int(bw * 0.26), int(bh * 0.56)
    lev = mat.box((lw, lh), (62, 62, 68), radius=10, amb=0.52, spec=0.7,
                  shin=30, bevel=5)
    img.alpha_composite(lev, (x0 + bw // 2 - lw // 2, y0 + bh // 2 - lh // 2))
    d = ImageDraw.Draw(img)
    d.text((x0 + bw * 0.17, y0 + bh * 0.5), label[0], font=font("sans_b", int(bh * 0.28)),
           fill=(226, 226, 230), anchor="mm")
    d.text((x0 + bw * 0.83, y0 + bh * 0.5), label[1], font=font("sans_b", int(bh * 0.28)),
           fill=(226, 226, 230), anchor="mm")
    pins = {"1": (6, y0 + bh // 2), "2": (w - 6, y0 + bh // 2)}
    return Part(img, pins, (x0, y0, x0 + bw, y0 + bh), "switch")


# ------------------------------------------------------- electrolytic cap ----
def capacitor(w=310, h=470, label=("1000µF", "25V", "105°C"),
              colour=(34, 34, 38)):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cx = w // 2
    bw = int(w * 0.66)
    bh = int(h * 0.54)
    top = int(h * 0.13)
    lead_len = h - bh - top + 24
    for dx in (-bw * 0.20, bw * 0.20):
        img.alpha_composite(mat.metal_lead(int(lead_len), 16, "v"),
                            (int(cx + dx - 8), int(top + bh - 18)))
    body = mat.cyl((bw, bh), colour, axis="v", amb=0.32, diff=0.95, spec=0.75,
                   shin=22)
    img.alpha_composite(body, (cx - bw // 2, top))
    img.alpha_composite(mat.disc((bw, int(bw * 0.15)), (62, 62, 68), amb=0.6,
                                 diff=0.65, spec=0.55, shin=14, bulge=0.5),
                        (cx - bw // 2, top - int(bw * 0.045)))
    d = ImageDraw.Draw(img)
    d.rectangle([cx - bw * 0.40, top + bh * 0.09, cx - bw * 0.18, top + bh * 0.91],
                fill=(198, 200, 206, 235))
    for i, line in enumerate(label):
        d.text((cx + bw * 0.12, top + bh * (0.30 + 0.20 * i)), line,
               font=font("sans_b", int(bw * 0.135)), fill=(236, 236, 240), anchor="mm")
    img = mat.gloss(img, (cx - bw * 0.10, top, cx + bw * 0.18, top + bh),
                    opacity=40, radius=8)
    pins = {"+": (int(cx - bw * 0.20), h - 6), "-": (int(cx + bw * 0.20), h - 6)}
    return Part(img, pins, (cx - bw // 2, top, cx + bw // 2, top + bh), "capacitor")


# ------------------------------------------------------------ ceramic cap ----
def ceramic(w=280, h=360, code="104"):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cx = w // 2
    disc = int(w * 0.76)
    top = 6
    for dx in (-disc * 0.18, disc * 0.18):
        img.alpha_composite(mat.metal_lead(h - disc - 6, 15, "v"),
                            (int(cx + dx - 7), int(top + disc - 22)))
    body = mat.disc((disc, disc), (226, 122, 44), amb=0.48, diff=0.72,
                    spec=0.32, shin=20, grain=0.05, seed=3, bulge=0.55)
    img.alpha_composite(body, (cx - disc // 2, top))
    d = ImageDraw.Draw(img)
    d.text((cx, top + disc * 0.52), code, font=font("sans_b", int(disc * 0.20)),
           fill=(84, 44, 18), anchor="mm")
    pins = {"1": (int(cx - disc * 0.18), h - 6), "2": (int(cx + disc * 0.18), h - 6)}
    return Part(img, pins, (cx - disc // 2, top, cx + disc // 2, top + disc), "ceramic")


# ------------------------------------------------------------------ discs ----
def disc_part(kind="ntc", w=300, h=400):
    glaze = {"ntc": (44, 44, 48), "ptc": (226, 190, 64), "mov": (36, 64, 152)}[kind]
    mark = {"ntc": "NTC 10K", "ptc": "PTC", "mov": "MOV 275V"}[kind]
    ink = (238, 238, 242) if kind != "ptc" else (72, 52, 20)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cx = w // 2
    disc = int(w * 0.78)
    top = 6
    for dx in (-disc * 0.18, disc * 0.18):
        img.alpha_composite(mat.metal_lead(h - disc - 8, 15, "v"),
                            (int(cx + dx - 7), int(top + disc - 22)))
    body = mat.disc((disc, disc), glaze, amb=0.46, diff=0.72, spec=0.30,
                    shin=20, grain=0.05, seed=4, bulge=0.55)
    img.alpha_composite(body, (cx - disc // 2, top))
    d = ImageDraw.Draw(img)
    d.text((cx, top + disc * 0.52), mark, font=font("sans_b", int(disc * 0.125)),
           fill=ink, anchor="mm")
    pins = {"1": (int(cx - disc * 0.18), h - 6), "2": (int(cx + disc * 0.18), h - 6)}
    return Part(img, pins, (cx - disc // 2, top, cx + disc // 2, top + disc), kind)


def trimmer(w=330, h=340):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cx = w // 2
    bw, bh = int(w * 0.68), int(h * 0.58)
    top = int(h * 0.08)
    body = mat.box((bw, bh), (36, 78, 158), radius=12, amb=0.44, diff=0.6,
                   spec=0.5, shin=26, bevel=6)
    img.alpha_composite(body, (cx - bw // 2, top))
    screw = mat.disc((int(bw * 0.50), int(bw * 0.50)), (206, 208, 214), amb=0.5,
                     diff=0.9, spec=0.9, shin=18)
    img.alpha_composite(screw, (int(cx - bw * 0.25), int(top + bh * 0.08)))
    d = ImageDraw.Draw(img)
    d.line([cx - bw * 0.12, top + bh * 0.28, cx + bw * 0.10, top + bh * 0.28],
           fill=(96, 98, 104), width=5)
    for dx in (-bw * 0.30, 0, bw * 0.30):
        img.alpha_composite(mat.metal_lead(int(h * 0.34), 14, "v"),
                            (int(cx + dx - 7), int(top + bh - 12)))
    pins = {"1": (int(cx - bw * 0.30), h - 6), "2": (cx, h - 6),
            "3": (int(cx + bw * 0.30), h - 6)}
    return Part(img, pins, (cx - bw // 2, top, cx + bw // 2, top + bh), "trimmer")


def pot(w=430, h=440):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cx = w // 2
    disc = int(w * 0.72)
    top = int(h * 0.06)
    body = mat.disc((disc, disc), (38, 80, 160), amb=0.42, diff=0.86, spec=0.55,
                    shin=26)
    img.alpha_composite(body, (cx - disc // 2, top))
    shaft = mat.disc((int(disc * 0.36), int(disc * 0.36)), (198, 202, 208),
                     amb=0.5, spec=0.9, shin=16)
    img.alpha_composite(shaft, (int(cx - disc * 0.18), int(top + disc * 0.32)))
    for dx in (-disc * 0.30, 0, disc * 0.30):
        img.alpha_composite(mat.metal_lead(int(h * 0.22), 14, "v"),
                            (int(cx + dx - 7), int(top + disc - 14)))
    pins = {"1": (int(cx - disc * 0.30), h - 6), "2": (cx, h - 6),
            "3": (int(cx + disc * 0.30), h - 6)}
    return Part(img, pins, (cx - disc // 2, top, cx + disc // 2, top + disc), "pot")


REGISTRY = {
    "resistor": resistor, "ldr": ldr, "battery": battery, "led": led,
    "transistor": transistor, "switch": switch, "capacitor": capacitor,
    "ceramic": ceramic,
    "ntc": lambda **k: disc_part("ntc", **k),
    "ptc": lambda **k: disc_part("ptc", **k),
    "mov": lambda **k: disc_part("mov", **k),
    "trimmer": trimmer, "pot": pot,
}


def build(kind, **params):
    if kind not in REGISTRY:
        raise KeyError(f"unknown part type {kind!r}")
    return REGISTRY[kind](**params)
