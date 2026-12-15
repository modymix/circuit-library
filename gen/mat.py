"""Material primitives.

Cylinders are shaded across their axis, discs radially, boxes with a bevel.
Silhouettes stay crisp: shading lives inside a hard mask, so parts read as
objects on the table instead of soft blobs.
"""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SS = 2
L = np.array([-0.38, -0.60, 0.70]); L = L / np.linalg.norm(L)


def _grid(shape):
    h, w = shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    return yy, xx


def _bbox(mask):
    ys, xs = np.nonzero(mask)
    if len(ys) == 0:
        return 0, 0, mask.shape[1] - 1, mask.shape[0] - 1
    return xs.min(), ys.min(), xs.max(), ys.max()


def _rim(mask, px=3):
    """1 at the silhouette edge, fading inward over px pixels."""
    m = mask.astype(np.uint8)
    er = m.copy()
    for _ in range(px):
        er = np.minimum.reduce([np.roll(er, s, ax) for s in (-1, 0, 1) for ax in (0, 1)])
        er[0, :] = er[-1, :] = 0
        er[:, 0] = er[:, -1] = 0
    return (m - er).astype(np.float32)


def _finish(rgb, mask, rim_px=3, rim_dark=0.30, grain=0.0, seed=0):
    h, w = mask.shape
    rgb = rgb.astype(np.float32)
    r = _rim(mask, rim_px)
    rgb *= (1 - rim_dark * r)[..., None]
    if grain:
        rng = np.random.default_rng(seed or 5)
        n = rng.normal(0, 1, (h, w)).astype(np.float32)
        n = np.array(Image.fromarray(((n * .5 + .5) * 255).clip(0, 255)
                                     .astype(np.uint8)).filter(
            ImageFilter.GaussianBlur(0.6)), np.float32) / 255.0 - 0.5
        rgb *= (1 + n[..., None] * grain * 2)
    alpha = (mask.astype(np.float32) * 255)
    return Image.fromarray(np.dstack([np.clip(rgb, 0, 255), alpha])
                           .astype(np.uint8), "RGBA")


def cyl(size, color, axis="h", amb=0.34, diff=0.92, spec=0.65, shin=38,
        grain=0.0, seed=0, rim_px=3, taper=0.0):
    """Cylinder shading inside a capsule mask."""
    w, h = size
    mask = np.zeros((h, w), bool)
    r = (h if axis == "h" else w) / 2
    ImageDraw.Draw(Image.fromarray(mask)).rounded_rectangle(
        [0, 0, w - 1, h - 1], radius=r, fill=1)
    mask = np.zeros((h, w), bool)
    im = Image.new("1", (w, h), 0)
    ImageDraw.Draw(im).rounded_rectangle([0, 0, w - 1, h - 1], radius=r, fill=1)
    mask = np.array(im, bool)
    yy, xx = _grid((h, w))
    if axis == "h":
        t = (yy / max(1, h - 1)) * 2 - 1
    else:
        t = (xx / max(1, w - 1)) * 2 - 1
    theta = t * (np.pi / 2) * 0.98
    nz = np.cos(theta)
    np_ = np.sin(theta)
    if axis == "h":
        n = np.stack([np.zeros_like(nz), np_, nz], -1)
    else:
        n = np.stack([np_, np.zeros_like(nz), nz], -1)
    diff_v = np.clip((n * L).sum(-1), 0, 1)
    H = (L + np.array([0, 0, 1.0])); H = H / np.linalg.norm(H)
    spec_v = np.clip((n * H).sum(-1), 0, 1) ** shin * spec
    base = np.array(color, np.float32)
    rgb = base[None, None, :] * (amb + diff * diff_v)[..., None] + 255 * spec_v[..., None]
    if taper:
        rgb *= (1 - taper * np.abs(t) ** 2)[..., None]
    return _finish(rgb, mask, rim_px, 0.26, grain, seed)


def disc(size, color, amb=0.36, diff=0.9, spec=0.5, shin=26, grain=0.0,
         seed=0, bulge=1.0):
    w, h = size
    im = Image.new("1", (w, h), 0)
    ImageDraw.Draw(im).ellipse([0, 0, w - 1, h - 1], fill=1)
    mask = np.array(im, bool)
    yy, xx = _grid((h, w))
    nx = (xx / (w / 2) - 1)
    ny = (yy / (h / 2) - 1)
    r2 = np.clip(nx ** 2 + ny ** 2, 0, 1)
    nz = np.sqrt(1 - r2) ** bulge
    n = np.stack([nx * 0.85, ny * 0.85, np.maximum(nz, 0.02)], -1)
    ln = np.linalg.norm(n, axis=-1, keepdims=True) + 1e-6
    n = n / ln
    diff_v = np.clip((n * L).sum(-1), 0, 1)
    H = (L + np.array([0, 0, 1.0])); H = H / np.linalg.norm(H)
    spec_v = np.clip((n * H).sum(-1), 0, 1) ** shin * spec
    base = np.array(color, np.float32)
    rgb = base[None, None, :] * (amb + diff * diff_v)[..., None] + 255 * spec_v[..., None]
    return _finish(rgb, mask, 4, 0.22, grain, seed)


def box(size, color, radius=10, amb=0.44, diff=0.62, spec=0.30, shin=30,
        grain=0.0, seed=0, bevel=6):
    w, h = size
    im = Image.new("1", (w, h), 0)
    ImageDraw.Draw(im).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=1)
    mask = np.array(im, bool)
    # height field: flat with a rounded bevel at the rim
    b = np.array(Image.fromarray((mask * 255).astype(np.uint8)).filter(
        ImageFilter.GaussianBlur(max(1.0, bevel * SS * 0.7))), np.float32) / 255.0
    t = np.clip((b - 0.5) * 2.4, 0, 1)
    height = np.sqrt(np.clip(1 - (1 - t) ** 2, 0, 1))
    gy, gx = np.gradient(height)
    nx, ny = -gx * bevel * SS * 2.2, -gy * bevel * SS * 2.2
    n = np.stack([nx, ny, np.full_like(nx, 0.75)], -1)
    n /= (np.linalg.norm(n, axis=-1, keepdims=True) + 1e-6)
    diff_v = np.clip((n * L).sum(-1), 0, 1)
    H = (L + np.array([0, 0, 1.0])); H = H / np.linalg.norm(H)
    spec_v = np.clip((n * H).sum(-1), 0, 1) ** shin * spec
    base = np.array(color, np.float32)
    rgb = base[None, None, :] * (amb + diff * diff_v)[..., None] + 255 * spec_v[..., None]
    rgb *= (0.9 + 0.1 * height)[..., None]
    return _finish(rgb, mask, 3, 0.28, grain, seed)


def clip_to(img, mask_img):
    """Multiply an RGBA overlay's alpha by a mask image."""
    a = img.split()[-1]
    m = mask_img.convert("L")
    from PIL import ImageChops
    img.putalpha(ImageChops.multiply(a, m))
    return img


def metal_lead(length, width, axis="h", tint=(196, 200, 206)):
    size = (length, width) if axis == "h" else (width, length)
    img = cyl(size, tint, axis=axis, amb=0.42, diff=0.95, spec=1.0, shin=22,
              rim_px=2)
    a = np.array(img, np.float32)
    # a hard specular line along the top of a thin wire
    h, w = a.shape[:2]
    if axis == "h":
        band = np.exp(-((np.arange(h) - h * 0.32) ** 2) / (2 * (h * 0.10) ** 2))
        a[..., :3] += band[:, None, None] * 90
    else:
        band = np.exp(-((np.arange(w) - w * 0.32) ** 2) / (2 * (w * 0.10) ** 2))
        a[..., :3] += band[None, :, None] * 90
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGBA")


def ring(size, color, thickness=8, amb=0.4, spec=0.8):
    """A thin ellipse ring (cap seams, flanges)."""
    w, h = size
    im = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(im)
    d.ellipse([0, 0, w - 1, h - 1], outline=255, width=thickness)
    m = np.array(im, np.float32) / 255.0
    base = np.array(color, np.float32)
    rgb = base[None, None, :] * (0.6 + 0.5 * m)[..., None]
    return Image.fromarray(np.dstack([np.clip(rgb, 0, 255),
                                      (m * 255).astype(np.uint8)])
                           .astype(np.uint8), "RGBA")


def gloss(img, box, opacity=48, radius=8, angle=0):
    """Soft window reflection across a body."""
    w, h = img.size
    gl = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(gl).rounded_rectangle(box, radius=radius,
                                         fill=(255, 255, 255, opacity))
    gl = gl.filter(ImageFilter.GaussianBlur(3))
    from PIL import ImageChops
    gl.putalpha(ImageChops.multiply(gl.split()[-1], img.split()[-1]))
    out = img.copy()
    out.alpha_composite(gl)
    return out
