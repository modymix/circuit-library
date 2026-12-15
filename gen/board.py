"""Board: place the parts, then route the wires.

Wires are routed on a coarse grid with A*. Occupied cells are blocked with a
clearance ring, so two nets can never cross, touch or share a cell. The router
also refuses to run a wire over a part body or a label.
"""
import heapq
import math

import parts as parts_mod
from style import (MARGIN, PLATE, FOOTER_H, MIN_CLEAR, MIN_WIRE, GRID)

CELL = 8
SLOT = 96


class Placed:
    def __init__(self, part, ref, kind, xy, body, pins, pin_dirs, rot, img=None):
        self.part = part
        self.img = img if img is not None else part.img
        self.ref = ref
        self.kind = kind
        self.xy = xy
        self.body = body            # absolute body rect
        self.pins = pins            # {name: (x, y)} absolute
        self.pin_dirs = pin_dirs    # {name: (dx, dy)}
        self.rot = rot


def _rotate_xy(x, y, w, h, turns):
    for _ in range(turns % 4):
        x, y = h - 1 - y, x
        w, h = h, w
    return x, y


def place(netlist, area):
    """Build every part and place it. area = (x0, y0, x1, y1)."""
    out = {}
    ax0, ay0, ax1, ay1 = area
    free_col = 0
    row_y = ay0
    row_h = 0
    for ref, p in netlist.parts.items():
        asset = parts_mod.build(p.kind, **p.params)
        turns = p.rot // 90
        img = asset.img.rotate(-90 * turns, expand=True) if turns else asset.img
        W, H = img.size
        pins = {}
        for name, (px, py) in asset.pins.items():
            pins[name] = _rotate_xy(px, py, *asset.img.size, turns)
        bx0, by0, bx1, by1 = asset.body
        corners = [_rotate_xy(bx0, by0, *asset.img.size, turns),
                   _rotate_xy(bx1, by1, *asset.img.size, turns)]
        body_w = abs(corners[1][0] - corners[0][0])
        body_h = abs(corners[1][1] - corners[0][1])
        body_local = (min(c[0] for c in corners), min(c[1] for c in corners),
                      min(c[0] for c in corners) + body_w,
                      min(c[1] for c in corners) + body_h)
        if p.pos:
            x = ax0 + p.pos[0] * SLOT
            y = ay0 + p.pos[1] * SLOT
        else:                       # simple flow fallback
            if free_col + W > ax1 - ax0:
                free_col = 0
                row_y += row_h + 40
                row_h = 0
            x, y = ax0 + free_col, row_y
            free_col += W + 60
            row_h = max(row_h, H)
        body = (x + body_local[0], y + body_local[1],
                x + body_local[2], y + body_local[3])
        abs_pins = {n: (x + px, y + py) for n, (px, py) in pins.items()}
        cx, cy = (body[0] + body[2]) / 2, (body[1] + body[3]) / 2
        dirs = {}
        for n, (px, py) in abs_pins.items():
            dx, dy = px - cx, py - cy
            if abs(dx) >= abs(dy):
                dirs[n] = (1 if dx > 0 else -1, 0)
            else:
                dirs[n] = (0, 1 if dy > 0 else -1)
        out[ref] = Placed(asset, ref, p.kind, (x, y), body, abs_pins, dirs, p.rot, img)
    return out


# --------------------------------------------------------------- routing ----
class Router:
    def __init__(self, placed, area, wire=MIN_WIRE, clearance=MIN_CLEAR):
        self.placed = placed
        self.area = area
        self.wire = wire
        self.clear = clearance
        self.W = PLATE // CELL
        self.H = PLATE // CELL
        self.clear_cells = max(1, int(math.ceil((wire + clearance) / CELL)))
        self.blocked = [[False] * self.W for _ in range(self.H)]
        self._block_borders()

    def _block_borders(self):
        m = max(3, int(self.clear / CELL))
        x0, y0, x1, y1 = self.area
        gx0, gy0 = int(x0 // CELL), int(y0 // CELL)
        gx1, gy1 = int(x1 // CELL), int(y1 // CELL)
        for y in range(self.H):
            for x in range(self.W):
                if x < gx0 + m or x > gx1 - m or y < gy0 + m or y > gy1 - m:
                    self.blocked[y][x] = True

    def block_rect(self, rect, pad=None):
        pad = self.clear if pad is None else pad
        x0, y0, x1, y1 = rect
        gx0 = max(0, int((x0 - pad) // CELL))
        gy0 = max(0, int((y0 - pad) // CELL))
        gx1 = min(self.W - 1, int((x1 + pad) // CELL))
        gy1 = min(self.H - 1, int((y1 + pad) // CELL))
        for y in range(gy0, gy1 + 1):
            row = self.blocked[y]
            for x in range(gx0, gx1 + 1):
                row[x] = True

    def block_parts(self):
        for p in self.placed.values():
            self.block_rect(p.body, pad=self.clear + 10)
        self._pin_corridors()

    def _pin_corridors(self):
        """Free a short lane in front of every pin so a wire can reach it."""
        for p in self.placed.values():
            for name, (px, py) in p.pins.items():
                dx, dy = p.pin_dirs[name]
                for t in range(0, 76, CELL):
                    for w in (-14, -6, 2, 10):
                        x = px + dx * t + (w if dy else 0)
                        y = py + dy * t + (w if dx else 0)
                        gx, gy = int(x // CELL), int(y // CELL)
                        if 0 <= gy < self.H and 0 <= gx < self.W:
                            self.blocked[gy][gx] = False

    # ---- A* over (x, y, dir) -------------------------------------------
    def route(self, start, goals, start_dir, name=None):
        sx, sy = start
        goal_set = set(goals)
        if (sx, sy) in goal_set:
            return [(sx, sy)]
        dirs = [(1, 0), (-1, 0), (0, 1), (0, -1)]
        d0 = dirs.index(start_dir) if start_dir in dirs else 0
        openq = [(0, 0, sx, sy, d0)]
        best = {(sx, sy, d0): 0}
        came = {}
        while openq:
            f, g, x, y, d = heapq.heappop(openq)
            if (x, y) in goal_set and g > 0:
                path = [(x, y)]
                cur = (x, y, d)
                while cur in came:
                    cur = came[cur]
                    path.append((cur[0], cur[1]))
                path.reverse()
                return path
            if g > best.get((x, y, d), 1 << 30):
                continue
            for nd, (dx, dy) in enumerate(dirs):
                nx, ny = x + dx, y + dy
                if not (0 <= nx < self.W and 0 <= ny < self.H):
                    continue
                cell = (nx, ny)
                if cell not in goal_set and name is not None and not self._free(cell, name):
                    continue
                if name is None and self.blocked[ny][nx] and cell not in goal_set:
                    continue
                turn = 0 if nd == d else 1
                # never double back
                if nd == (d ^ 1) and (d < 2) == (nd < 2):
                    continue
                ng = g + 1 + turn * 14
                key = (nx, ny, nd)
                if ng < best.get(key, 1 << 30):
                    best[key] = ng
                    came[key] = (x, y, d)
                    h = min(abs(nx - gx) + abs(ny - gy) for gx, gy in goal_set) if len(goal_set) < 400 else 0
                    heapq.heappush(openq, (ng + h, ng, nx, ny, nd))
        return None

    def route_all(self, nets):
        """nets: [(name, [(ref, pin)], color)] -> {name: [polylines]}

        A cell may hold only one net, and no cell within one cell of another
        net's wire may be used. That is what makes crossings impossible.
        """
        result = {}
        self.occ = {}
        self.near = {}
        # reserve every pin corridor first, so no other net can cross a stub
        for name, members, _color in nets:
            for ref, pin in members:
                pl = self.placed[ref]
                px, py = pl.pins[pin]
                dx, dy = pl.pin_dirs[pin]
                for t in range(0, 34, CELL):
                    c = (int((px + dx * t) // CELL), int((py + dy * t) // CELL))
                    if self.occ.get(c, name) == name:
                        self._claim(c, name)
        for name, members, _color in nets:
            paths = []
            pts = []
            for ref, pin in members:
                pl = self.placed[ref]
                pts.append((pl.pins[pin], pl.pin_dirs[pin]))
            STUB = 30
            first, fdir = pts[0]
            s = (int((first[0] + fdir[0] * STUB) // CELL),
                 int((first[1] + fdir[1] * STUB) // CELL))
            tree = {s}
            self._claim(s, name)
            for (pt, pdir) in pts[1:]:
                g = (int((pt[0] + pdir[0] * STUB) // CELL),
                     int((pt[1] + pdir[1] * STUB) // CELL))
                path = self.route(g, list(tree), pdir, name)
                if path is None:
                    raise RuntimeError(
                        f"net {name}: no clean route to pin at {pt}. "
                        f"Move a part or a grid slot; the router will not cross.")
                poly = [pt] + [(x * CELL + CELL // 2, y * CELL + CELL // 2)
                               for x, y in path]
                paths.append(poly)
                for cell in path:
                    tree.add(cell)
                    self._claim(cell, name)
            result[name] = paths
        self.junctions = self._find_junctions(result)
        return result

    def _claim(self, cell, name):
        self.occ[cell] = name
        x, y = cell
        r = self.clear_cells
        for oy in range(-r, r + 1):
            for ox in range(-r, r + 1):
                c = (x + ox, y + oy)
                self.near.setdefault(c, set()).add(name)

    def _free(self, cell, name):
        if self.blocked[cell[1]][cell[0]]:
            return False
        if self.occ.get(cell, name) != name:
            return False
        others = self.near.get(cell, set()) - {name}
        return not others

    @staticmethod
    def _find_junctions(wires):
        """Points where a branch meets another wire of the same net."""
        out = {}
        for name, polys in wires.items():
            js = []
            for i, p in enumerate(polys):
                end = p[-1]
                for j, q in enumerate(polys):
                    if i == j:
                        continue
                    for a, b in segments(q):
                        if _dist_pt_seg(end, a, b) < 3:
                            js.append(end)
                            break
            # dedupe
            uniq = []
            for p in js:
                if not any(abs(p[0] - q[0]) < 6 and abs(p[1] - q[1]) < 6 for q in uniq):
                    uniq.append(p)
            out[name] = uniq
        return out


def _dist_pt_seg(p, a, b):
    ax, ay = a
    bx, by = b
    vx, vy = bx - ax, by - ay
    wx, wy = p[0] - ax, p[1] - ay
    L2 = vx * vx + vy * vy
    t = 0 if L2 == 0 else max(0, min(1, (wx * vx + wy * vy) / L2))
    dx, dy = ax + t * vx - p[0], ay + t * vy - p[1]
    return (dx * dx + dy * dy) ** 0.5


def simplify(pts):
    clean = [pts[0]]
    for p in pts[1:]:
        if abs(p[0] - clean[-1][0]) > 0.5 or abs(p[1] - clean[-1][1]) > 0.5:
            clean.append(p)
    pts = clean
    if len(pts) < 2:
        return pts
    out = [pts[0]]
    for p in pts[1:]:
        if len(out) >= 2:
            a, b = out[-2], out[-1]
            if (a[0] == b[0] == p[0]) or (a[1] == b[1] == p[1]):
                out[-1] = p
                continue
        out.append(p)
    return out


def rounded(pts, radius=44, steps=10):
    """Insert arc points at every corner so wires turn like thick cable."""
    pts = simplify(pts)
    if len(pts) < 3:
        return pts
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        a, b, c = pts[i - 1], pts[i], pts[i + 1]
        v1 = (a[0] - b[0], a[1] - b[1])
        v2 = (c[0] - b[0], c[1] - b[1])
        l1 = math.hypot(*v1) or 1
        l2 = math.hypot(*v2) or 1
        r = min(radius, l1 * 0.48, l2 * 0.48)
        p1 = (b[0] + v1[0] / l1 * r, b[1] + v1[1] / l1 * r)
        p2 = (b[0] + v2[0] / l2 * r, b[1] + v2[1] / l2 * r)
        out.append(p1)
        for k in range(1, steps):
            t = k / steps
            # quadratic bezier through the corner
            x = (1 - t) ** 2 * p1[0] + 2 * (1 - t) * t * b[0] + t ** 2 * p2[0]
            y = (1 - t) ** 2 * p1[1] + 2 * (1 - t) * t * b[1] + t ** 2 * p2[1]
            out.append((x, y))
        out.append(p2)
    out.append(pts[-1])
    return out


def segments(pts):
    out = []
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        if abs(a[0] - b[0]) > 0.5 or abs(a[1] - b[1]) > 0.5:
            out.append((a, b))
    return out


def _orient(a, b, c):
    v = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    return 0 if abs(v) < 1e-9 else (1 if v > 0 else -1)


def _on(a, b, c):
    return (min(a[0], b[0]) - 1e-6 <= c[0] <= max(a[0], b[0]) + 1e-6 and
            min(a[1], b[1]) - 1e-6 <= c[1] <= max(a[1], b[1]) + 1e-6)


def crossing(p, q):
    o1, o2 = _orient(p[0], p[1], q[0]), _orient(p[0], p[1], q[1])
    o3, o4 = _orient(q[0], q[1], p[0]), _orient(q[0], q[1], p[1])
    if o1 != o2 and o3 != o4:
        return True
    for a, b, c in ((p[0], p[1], q[0]), (p[0], p[1], q[1]), (q[0], q[1], p[0]),
                    (q[0], q[1], p[1])):
        if _orient(a, b, c) == 0 and _on(a, b, c):
            return True
    return False


def count_crossings(wires):
    """Geometric proof that no two nets touch: every segment pair checked."""
    segs = []
    for name, polys in wires.items():
        for poly in polys:
            for s in segments(poly):
                segs.append((name, s))
    bad = 0
    for i in range(len(segs)):
        for j in range(i + 1, len(segs)):
            (n1, s1), (n2, s2) = segs[i], segs[j]
            if n1 == n2:
                continue
            if crossing(s1, s2):
                bad += 1
    return bad
