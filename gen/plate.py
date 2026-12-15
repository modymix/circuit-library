"""Plate composer: wood, wires, chrome joints, parts, labels, footer."""
import math

from PIL import Image, ImageDraw

import board as board_mod
import style as S
from style import (PLATE, MARGIN, FOOTER_H, MIN_LABEL, INK, font, text_w,
                   draw_text, wire_layer, chrome_ball, draw_chip, leader)

WIRE_COLOURS = {"red": S.WIRE_RED, "black": S.WIRE_BLACK,
                "green": (26, 122, 62), "gold": (198, 152, 42),
                "blue": (32, 84, 168)}


def inflate(r, p):
    return (r[0] - p, r[1] - p, r[2] + p, r[3] + p)


def rects_overlap(a, b):
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def seg_rect_hit(p, q, r):
    """Does a segment touch a rectangle? (coarse: sampling + bbox test)"""
    x0, y0, x1, y1 = r
    if max(p[0], q[0]) < x0 or min(p[0], q[0]) > x1:
        return False
    if max(p[1], q[1]) < y0 or min(p[1], q[1]) > y1:
        return False
    n = 24
    for i in range(n + 1):
        t = i / n
        x = p[0] + (q[0] - p[0]) * t
        y = p[1] + (q[1] - p[1]) * t
        if x0 <= x <= x1 and y0 <= y <= y1:
            return True
    return False


def arrow_for(body, box, side):
    """Start and end points of a label's pointer, from chip edge to part."""
    x0, y0, x1, y1 = box
    bx0, by0, bx1, by1 = body
    cx, cy = (bx0 + bx1) / 2, (by0 + by1) / 2
    if side == "up":
        return (((x0 + x1) / 2, y1 - 6),
                (min(max(cx, bx0 + 20), bx1 - 20), by0 + 14))
    if side == "down":
        return (((x0 + x1) / 2, y0 + 6),
                (min(max(cx, bx0 + 20), bx1 - 20), by1 - 14))
    if side == "left":
        return ((x1 - 6, (y0 + y1) / 2),
                (bx0 + 14, min(max(cy, by0 + 20), by1 - 20)))
    return ((x0 + 6, (y0 + y1) / 2),
            (bx1 - 14, min(max(cy, by0 + 20), by1 - 20)))


class PlateBuilder:
    def __init__(self, netlist, out_dir, wire_width=S.MIN_WIRE):
        self.nl = netlist
        self.out_dir = out_dir
        self.area = (MARGIN, MARGIN, PLATE - MARGIN, PLATE - MARGIN - FOOTER_H)
        self.placed = board_mod.place(netlist, self.area)
        self.router = board_mod.Router(self.placed, self.area, wire=wire_width)
        self.router.block_parts()
        self.wire_width = wire_width

    # ------------------------------------------------------------- wires --
    def route(self, attempts=24):
        """Try net orderings until one routes with no crossing at all.

        The router refuses to cross, so a failure here is a layout problem.
        The generator tries a few orders and reports if none is clean.
        """
        import itertools
        import random
        nets = [(n, m, self.nl.net_color(n, c)) for n, m, c in self.nl.nets]
        orders = [nets, list(reversed(nets)),
                  sorted(nets, key=lambda x: len(x[1])),
                  sorted(nets, key=lambda x: -len(x[1]))]
        rnd = random.Random(7)
        for _ in range(attempts):
            o = nets[:]
            rnd.shuffle(o)
            orders.append(o)
        last = None
        for order in orders:
            try:
                self.router = board_mod.Router(self.placed, self.area,
                                               wire=self.wire_width)
                self.router.block_parts()
                self.raw = self.router.route_all(order)
                break
            except RuntimeError as exc:
                last = exc
                continue
        else:
            raise RuntimeError(str(last))
        self.wires = {}
        for name, paths in self.raw.items():
            self.wires[name] = [board_mod.rounded(p) for p in paths]
        self.crossings = board_mod.count_crossings(self.wires)
        return self.wires

    def wire_polylines(self):
        out = []
        for name, members, colour in self.nl.nets:
            col = WIRE_COLOURS.get(self.nl.net_color(name, colour), S.WIRE_RED)
            for poly in self.wires[name]:
                out.append((poly, col))
        return out

    # ------------------------------------------------------------ labels --
    def _chip_spec(self, ref):
        p = self.nl.parts[ref]
        if p.chip:
            return p.chip
        return (p.value, ref, "value")

    def place_labels(self):
        """Put every value chip where nothing else lives, then aim a pointer."""
        draw = ImageDraw.Draw(Image.new("RGB", (10, 10)))
        taken = []
        for p in self.placed.values():
            taken.append(inflate(p.body, 46))
        wire_boxes = []
        for name, polys in self.wires.items():
            for poly in polys:
                for a, b in board_mod.segments(poly):
                    wire_boxes.append((min(a[0], b[0]) - 30, min(a[1], b[1]) - 30,
                                       max(a[0], b[0]) + 30, max(a[1], b[1]) + 30))
        self.labels = []
        for ref in self.placed:
            title, sub, style_name = self._chip_spec(ref)
            size = 62
            sub_size = 34
            w, h, th, sh, gap = S.chip_size(draw, title, sub, size, sub_size)
            pl = self.placed[ref]
            bx0, by0, bx1, by1 = pl.body
            cx, cy = (bx0 + bx1) / 2, (by0 + by1) / 2
            cands = []
            import math as _m
            for dist in (96, 140, 190, 250, 320, 400, 500, 620):
                for ang in (90, 270, 0, 180, 45, 135, 225, 315):
                    a = _m.radians(ang)
                    x = cx + _m.cos(a) * (dist + w / 2) - w / 2
                    y = cy - _m.sin(a) * (dist + h / 2) - h / 2
                    side = ("up" if ang == 90 else "down" if ang == 270 else
                            "left" if ang == 180 else "right")
                    cands.append((x, y, side))
            chosen = None
            for (x, y, side) in cands:
                box = (x, y, x + w, y + h)
                if box[0] < self.area[0] + 8 or box[2] > self.area[2] - 8:
                    continue
                if box[1] < self.area[1] + 8 or box[3] > self.area[3] - 8:
                    continue
                if any(rects_overlap(box, t) for t in taken):
                    continue
                if any(rects_overlap(box, wb) for wb in wire_boxes):
                    continue
                a0, a1 = arrow_for(self.placed[ref].body, box, side)
                if self._arrow_hits(a0, a1, ref):
                    continue
                chosen = (box, side)
                break
            if chosen is None and sub:
                # second pass: value only, so the chip can fit in a tight spot
                sub = None
                h = S.chip_size(draw, title, None, size, sub_size)[1]
                for dist in (96, 140, 190, 250, 320, 400, 500, 620):
                    for ang in (90, 270, 0, 180, 45, 135, 225, 315):
                        a = _m.radians(ang)
                        x = cx + _m.cos(a) * (dist + w / 2) - w / 2
                        y = cy - _m.sin(a) * (dist + h / 2) - h / 2
                        side = ("up" if ang == 90 else "down" if ang == 270 else
                                "left" if ang == 180 else "right")
                        box = (x, y, x + w, y + h)
                        if box[0] < self.area[0] + 8 or box[2] > self.area[2] - 8:
                            continue
                        if box[1] < self.area[1] + 8 or box[3] > self.area[3] - 8:
                            continue
                        if any(rects_overlap(box, t) for t in taken):
                            continue
                        if any(rects_overlap(box, wb) for wb in wire_boxes):
                            continue
                        a0, a1 = arrow_for(self.placed[ref].body, box, side)
                        if self._arrow_hits(a0, a1, ref):
                            continue
                        chosen = (box, side)
                        break
                    if chosen:
                        break
            if chosen is None:
                best = None
                for gy in range(int(self.area[1]) + 8, int(self.area[3] - h) - 8, 32):
                    for gx in range(int(self.area[0]) + 8, int(self.area[2] - w) - 8, 32):
                        box = (gx, gy, gx + w, gy + h)
                        if any(rects_overlap(box, t) for t in taken):
                            continue
                        if any(rects_overlap(box, wb) for wb in wire_boxes):
                            continue
                        side_ok = None
                        for sname in ("up", "down", "left", "right"):
                            a0, a1 = arrow_for(self.placed[ref].body, box, sname)
                            if not self._arrow_hits(a0, a1, ref):
                                side_ok = sname
                                break
                        if side_ok is None:
                            continue
                        d = (gx + w / 2 - cx) ** 2 + (gy + h / 2 - cy) ** 2
                        if best is None or d < best[0]:
                            best = (d, box, side_ok)
                if best:
                    chosen = (best[1], best[2])
            box, side = chosen
            taken.append(inflate(box, 16))
            self.labels.append({"ref": ref, "box": box, "side": side,
                                "title": title, "sub": sub, "style": style_name,
                                "size": size, "sub_size": sub_size})
        return self.labels

    def _arrow_hits(self, a0, a1, ref):
        """True if a pointer would cross a wire or another part."""
        for name, polys in self.wires.items():
            for poly in polys:
                for s in board_mod.segments(poly):
                    if board_mod.crossing((a0, a1), s):
                        return True
                    if (board_mod._dist_pt_seg(a0, s[0], s[1]) < 12 or
                            board_mod._dist_pt_seg(a1, s[0], s[1]) < 12):
                        return True
        for other, pl in self.placed.items():
            if other == ref:
                continue
            if seg_rect_hit(a0, a1, pl.body):
                return True
        return False

    # ------------------------------------------------------------ render --
    def render(self, path):
        canvas = S.wood_background((PLATE, PLATE), seed=17)
        wires = self.wire_polylines()
        layer = wire_layer((PLATE, PLATE), wires, width=self.wire_width)
        canvas.alpha_composite(layer)
        # chrome joints
        ball = chrome_ball(56)
        big = chrome_ball(66)
        for ref, pl in self.placed.items():
            for name, (px, py) in pl.pins.items():
                canvas.alpha_composite(ball, (int(px - ball.size[0] / 2),
                                              int(py - ball.size[1] / 2)))
        for name, js in getattr(self.router, "junctions", {}).items():
            for (jx, jy) in js:
                canvas.alpha_composite(big, (int(jx - big.size[0] / 2),
                                             int(jy - big.size[1] / 2)))
        # parts
        for ref, pl in self.placed.items():
            S.place_part(canvas, pl.img, pl.xy)
        # labels
        for lab in self.labels:
            box = draw_chip(canvas, lab["box"], lab["title"], lab["sub"],
                            style=lab["style"], size=lab["size"],
                            sub_size=lab["sub_size"])
            lab["box"] = box
            self._pointer(canvas, lab)
        self._footer(canvas)
        canvas.convert("RGB").save(path)
        self._vertical(canvas, path.replace(".png", "-vertical.png"))
        return path

    def _vertical(self, square, path):
        """1080x1920 version: plate on top, title and values below."""
        W, H = 1080, 1920
        canvas = S.wood_background((W, H), seed=29)
        thumb = square.convert("RGB").resize((W, W), Image.LANCZOS)
        canvas.alpha_composite(thumb.convert("RGBA"), (0, 0))
        panel = Image.new("RGBA", (W, H - W), (0, 0, 0, 0))
        ImageDraw.Draw(panel).rectangle([0, 0, W, H - W], fill=(24, 18, 12, 232))
        canvas.alpha_composite(panel, (0, W))
        d = ImageDraw.Draw(canvas)
        y = W + 46
        S.draw_rich(d, (W // 2, y), self.nl.title, 62, (250, 246, 240),
                    anchor="ma", weight="bold")
        y += S.rich_h(d, self.nl.title, 62, "bold") + 18
        S.draw_rich(d, (W // 2, y), self.nl.title_en.upper(), 30, (228, 190, 140),
                    anchor="ma", weight="regular")
        y += S.rich_h(d, self.nl.title_en, 30, "regular") + 34
        for ref, part in self.nl.parts.items():
            # Latin only on the plate: use the chip's spec line
            spec = (part.chip[1].split("·", 1)[-1].strip()
                    if part.chip else part.value)
            S.draw_rich(d, (72, y), ref, 30, (250, 246, 240), anchor="la",
                        weight="bold")
            S.draw_rich(d, (W - 72, y), spec, 30, (226, 220, 210),
                        anchor="ra", weight="regular")
            y += max(S.rich_h(d, spec, 30, "regular"), 30) + 20
        y += 16
        S.draw_rich(d, (W // 2, y), self.nl.subtitle, 28, (206, 198, 188),
                    anchor="ma", weight="regular")
        canvas.convert("RGB").save(path)
        return path

    def _pointer(self, canvas, lab):
        d = ImageDraw.Draw(canvas)
        a0, a1 = arrow_for(self.placed[lab["ref"]].body, lab["box"], lab["side"])
        lab["arrow"] = (a0, a1)
        leader(d, a0, a1, color=(252, 250, 246), width=7, head=24)

    def _footer(self, canvas):
        d = ImageDraw.Draw(canvas)
        y0 = PLATE - FOOTER_H + 6
        # translucent ink band
        band = Image.new("RGBA", (PLATE, FOOTER_H - 6), (0, 0, 0, 0))
        ImageDraw.Draw(band).rounded_rectangle(
            [0, 0, PLATE - 1, FOOTER_H - 14], radius=26, fill=(22, 16, 10, 168))
        canvas.alpha_composite(band, (0, y0))
        d = ImageDraw.Draw(canvas)
        pad = 54
        S.draw_rich(d, (pad, y0 + 26), self.nl.title, 58, (252, 248, 242),
                    anchor="la", weight="bold")
        draw_text(d, (pad, y0 + 98), self.nl.title_en.upper(), name="sans_b",
                  size=34, fill=(228, 196, 148), anchor="la")
        # right side: library mark
        mark = f"CIRCUIT LIBRARY  /  {self.nl.slug}"
        tw, _ = text_w(d, mark, "mono_b", 26)
        draw_text(d, (PLATE - pad - tw, y0 + 34), mark, name="mono_b", size=26,
                  fill=(236, 226, 210), anchor="la")
        sub = self.nl.subtitle
        if sub:
            tw2, _ = text_w(d, sub, "sans", 28)
            S.draw_rich(d, (PLATE - pad, y0 + 82), sub, 28, (214, 206, 196),
                        anchor="ra", weight="regular")
        note = "كل القيم من ملف الـnetlist — لا رقم مرسوم بلا سطر"
        tw3, _ = text_w(d, note, "ar", 26, rtl=True)
        S.draw_rich(d, (PLATE - pad, y0 + 122), note, 26, (200, 190, 178),
                    anchor="ra", weight="regular")
