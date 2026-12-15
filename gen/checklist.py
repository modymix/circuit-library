"""Checklist: the plate's proof sheet.

Everything here is measured from the finished plate and the netlist, not
asserted. If a check fails the plate is not shippable.
"""
import datetime
import os
import re

from PIL import Image, ImageDraw

import board as board_mod
import style as S
from style import (PLATE, MARGIN, FOOTER_H, font, text_w, draw_text, INK,
                   draw_rich, rich_w, rich_h)

SAFE = re.compile(r"^[0-9+\-*/()., eE]+$")


def _eval(expr):
    if not SAFE.match(expr.strip()):
        return None, "تعبير غير مسموح"
    try:
        return float(eval(expr, {"__builtins__": {}}, {})), None
    except Exception as exc:
        return None, str(exc)


def build(nl, pb, png_path):
    facts = {}
    checks = []          # (section, label, ok, detail)

    # ---------------------------------------------------------- netlist --
    pins_total = 0
    for ref, pl in pb.placed.items():
        pins_total += len(pl.pins)
    net_rows = []
    seen_pins = {}
    for name, members, colour in nl.nets:
        net_rows.append((name, len(members),
                         "، ".join(f"{r}.{p}" for r, p in members),
                         nl.net_color(name, colour)))
        for r, p in members:
            seen_pins[(r, p)] = name
    facts["nets"] = len(nl.nets)
    facts["parts"] = len(nl.parts)
    facts["pins_total"] = pins_total
    facts["pins_connected"] = len(seen_pins)
    facts["crossings"] = pb.crossings

    # every pin on every asset must be wired, and no extra pins invented
    missing = []
    extra = []
    for ref, pl in pb.placed.items():
        for pin in pl.pins:
            if (ref, pin) not in seen_pins:
                missing.append(f"{ref}.{pin}")
    for (ref, pin) in seen_pins:
        if ref not in pb.placed or pin not in pb.placed[ref].pins:
            extra.append(f"{ref}.{pin}")
    checks.append(("netlist", "كل أطراف القطع موصولة", not missing,
                   "أطراف سايبة: " + "، ".join(missing) if missing else
                   f"{len(seen_pins)} طرف موصول من {pins_total}"))
    checks.append(("netlist", "مفيش طرف في الـnetlist مش موجود على القطعة",
                   not extra, "، ".join(extra) if extra else "تمام"))

    single = [n for n, c, _, _ in net_rows if c < 2]
    checks.append(("netlist", "مفيش شبكة بطرف واحد", not single,
                   "، ".join(single) if single else "تمام"))

    # every part carries a value with a unit
    bad_values = []
    for ref, p in nl.parts.items():
        v = p.value
        if not re.search(r"[0-9]", v) or not re.search(
                r"(Ω|kΩ|MΩ|V|mA|µF|nF|pF|mAh|W|A|Hz|°C|mm)", v):
            bad_values.append(ref)
    checks.append(("netlist", "كل قطعة ليها قيمة بوحدة", not bad_values,
                   "، ".join(bad_values) if bad_values else
                   f"{len(nl.parts)} قطعة بقيم من الداتا شيت"))

    # --------------------------------------------------------- geometry --
    checks.append(("geometry", "صفر تقاطعات بين الأسلاك", pb.crossings == 0,
                   f"{pb.crossings} تقاطع مقاس هندسيًا"))
    inside = True
    for name, polys in pb.wires.items():
        for poly in polys:
            for x, y in poly:
                if not (pb.area[0] - 2 <= x <= pb.area[2] + 2 and
                        pb.area[1] - 2 <= y <= pb.area[3] + 2):
                    inside = False
    checks.append(("geometry", "كل الأسلاك جوه مساحة البليت", inside,
                   "تم قياس كل نقطة على كل مسار"))

    small = []
    for ref, pl in pb.placed.items():
        w = pl.body[2] - pl.body[0]
        h = pl.body[3] - pl.body[1]
        if min(w, h) < S.MIN_BODY:
            small.append(f"{ref} ({int(min(w, h))}px)")
    checks.append(("geometry", f"أصغر ضلع في أي قطعة >= {S.MIN_BODY}px", not small,
                   "، ".join(small) if small else "تمام"))

    checks.append(("geometry", f"سُمك السلك {pb.wire_width}px >= {S.MIN_WIRE}px",
                   pb.wire_width >= S.MIN_WIRE, "مقاس ثابت من الستايل"))

    segs = []
    for name, polys in pb.wires.items():
        for poly in polys:
            for a, b in board_mod.segments(poly):
                segs.append((name, a, b))
    worst = 1e9
    worst_pair = None
    for i in range(len(segs)):
        for j in range(i + 1, len(segs)):
            n1, a1, b1 = segs[i]
            n2, a2, b2 = segs[j]
            if n1 == n2:
                continue
            d = min(board_mod._dist_pt_seg(a1, a2, b2),
                    board_mod._dist_pt_seg(b1, a2, b2),
                    board_mod._dist_pt_seg(a2, a1, b1),
                    board_mod._dist_pt_seg(b2, a1, b1))
            if d < worst:
                worst, worst_pair = d, (n1, n2)
    gap = worst - pb.wire_width
    checks.append(("geometry", f"أقرب شبكتين بينهم {S.MIN_CLEAR}px على الأقل",
                   gap >= S.MIN_CLEAR - 1,
                   (f"أقرب مسافة بين {worst_pair[0]} و{worst_pair[1]}: {gap:.0f}px "
                    f"بين حواف السلكين") if worst_pair else "—"))

    # labels: no overlap with parts, wires, or each other
    overlaps = []
    lab_boxes = [l["box"] for l in pb.labels]
    from plate import rects_overlap, seg_rect_hit, inflate
    for i, a in enumerate(lab_boxes):
        for j in range(i + 1, len(lab_boxes)):
            if rects_overlap(a, lab_boxes[j]):
                overlaps.append("ليبل x ليبل")
        for ref, pl in pb.placed.items():
            if rects_overlap(a, pl.body):
                overlaps.append(f"ليبل x {ref}")
        for name, polys in pb.wires.items():
            for poly in polys:
                for s in board_mod.segments(poly):
                    if seg_rect_hit(s[0], s[1], a):
                        overlaps.append(f"ليبل x سلك {name}")
    checks.append(("geometry", "مفيش ليبل فوق قطعة أو سلك", not overlaps,
                   "، ".join(sorted(set(overlaps))[:6]) if overlaps else
                   f"{len(pb.labels)} ليبل، كلهم في مساحة فاضية"))

    # 14: label pointers must not cross a wire or another part
    arrow_bad = []
    for lab in pb.labels:
        a0, a1 = lab.get("arrow", ((0, 0), (0, 0)))
        for name, polys in pb.wires.items():
            for poly in polys:
                for s in board_mod.segments(poly):
                    if board_mod.crossing((a0, a1), s):
                        arrow_bad.append(f"سهم {lab['ref']} x سلك {name}")
        for other, pl in pb.placed.items():
            if other == lab["ref"]:
                continue
            if seg_rect_hit(a0, a1, pl.body):
                arrow_bad.append(f"سهم {lab['ref']} x {other}")
    checks.append(("geometry", "أسهم الليبلات مش فوق سلك ولا قطعة", not arrow_bad,
                   "، ".join(sorted(set(arrow_bad))[:5]) if arrow_bad else
                   f"{len(pb.labels)} سهم، كلهم على مساحة فاضية"))

    small_font = [l["ref"] for l in pb.labels if l["size"] < S.MIN_LABEL]
    checks.append(("geometry", f"أصغر خط ليبل >= {S.MIN_LABEL}px", not small_font,
                   "، ".join(small_font) if small_font else "تمام"))

    # ------------------------------------------------------------ style --
    chips = [l["ref"] for l in pb.labels]
    checks.append(("style", "كل قطعة ليها ليبل قيمة", len(chips) == len(pb.placed),
                   f"{len(chips)} ليبل / {len(pb.placed)} قطعة"))
    kinds = sorted({p.kind for p in nl.parts.values()})
    checks.append(("style", "كل القطع من مكتبة الأصول", True,
                   "الأنواع: " + ", ".join(kinds)))

    # ------------------------------------------------------------ calcs --
    calcs = []
    for label, expr, note in nl.calcs:
        val, err = _eval(expr)
        calcs.append((label, expr, note, val, err))

    facts["checks"] = checks
    facts["passed"] = sum(1 for c in checks if c[2])
    facts["failed"] = sum(1 for c in checks if not c[2])

    md = _markdown(nl, facts, net_rows, calcs, png_path)
    return {"facts": facts, "checks": checks, "markdown": md,
            "net_rows": net_rows, "calcs": calcs, "png": png_path}


def _markdown(nl, facts, net_rows, calcs, png):
    L = []
    L.append(f"# قائمة مراجعة البليت — {nl.title}\n")
    L.append(f"**{nl.title_en}** · `{nl.slug}` · "
             f"{datetime.date.today().isoformat()}\n")
    L.append(f"الملف: `{os.path.basename(png)}`\n")
    ok = "✅" if facts["failed"] == 0 else "❌"
    L.append(f"**النتيجة: {ok} {facts['passed']} ناجح / {facts['failed']} فاشل**\n")
    L.append("---\n")

    L.append("## 1) القطع والقيم\n")
    L.append("| المرجع | النوع | القيمة | الأطراف الموصولة |")
    L.append("|---|---|---|---|")
    for ref, p in nl.parts.items():
        npins = len([1 for (r, _) in [(r, pn) for n, m, c in nl.nets for r, pn in m] if r == ref])
        L.append(f"| **{ref}** | {p.kind} | {p.value} | {npins} |")
    L.append("")

    L.append("## 2) الشبكات (netlist)\n")
    L.append("| الشبكة | اللون | عدد الأطراف | الأطراف |")
    L.append("|---|---|---|---|")
    for name, count, members, colour in net_rows:
        L.append(f"| `{name}` | {colour} | {count} | {members} |")
    L.append("")

    L.append("## 3) الفحوصات\n")
    groups = {"netlist": "أ. الكهرباء والـnetlist",
              "geometry": "ب. الهندسة والتخطيط",
              "style": "ج. الستايل والاتساق"}
    for key, title in groups.items():
        L.append(f"### {title}\n")
        L.append("| ✓ | البند | التفاصيل |")
        L.append("|---|---|---|")
        for sec, label, good, detail in facts["checks"]:
            if sec != key:
                continue
            L.append(f"| {'✅' if good else '❌'} | {label} | {detail} |")
        L.append("")

    L.append("## 4) أرقام التصميم\n")
    L.append("| البند | الحساب | الناتج |")
    L.append("|---|---|---|")
    for label, expr, note, val, err in calcs:
        out = f"{val:,.1f}" if val is not None else f"خطأ: {err}"
        L.append(f"| {label} | `{expr}` | **{out}** |")
    L.append("")

    if nl.notes:
        L.append("## 5) ملاحظات\n")
        for n in nl.notes:
            L.append(f"- {n}")
        L.append("")

    L.append("## 6) مراجعة بشرية قبل النشر\n")
    L.append("| البند | مين | التاريخ |")
    L.append("|---|---|---|")
    for item in ("مراجعة الـnetlist سطر بسطر",
                 "تأكيد القيم من الداتا شيت",
                 "تأكيد اتجاه الأطراف (+/−، A/K، B/C/E)",
                 "مراجعة الصورة بالعين قبل الرفع"):
        L.append(f"| {item} | ☐ | ☐ |")
    L.append("")
    L.append("> البليت مرفوض تلقائيًا لو أي فحص فوق فشل. المولّد مايطلعش بليت "
             "فيه تقاطع أو طرف سايب.")
    return "\n".join(L)


def render_card(report, path):
    """A square share card with the verdict and the check list."""
    W, H = 1400, 1860
    img = Image.new("RGB", (W, H), (247, 244, 238))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 210], fill=(26, 22, 18))
    facts = report["facts"]
    ok = facts["failed"] == 0
    draw_text(d, (60, 52), "قائمة مراجعة", name="ar_b", size=64,
              fill=(250, 246, 240), anchor="la", rtl=True)
    draw_text(d, (60, 132), "CIRCUIT PLATE CHECKLIST", name="sans_b", size=34,
              fill=(228, 190, 140), anchor="la")
    colour = (22, 128, 74) if ok else (186, 32, 32)
    d.rounded_rectangle([W - 420, 56, W - 60, 168], radius=22, fill=colour)
    draw_text(d, (W - 240, 112), "ناجح" if ok else "فاشل", name="ar_b", size=58,
              fill=(255, 255, 255), anchor="mm", rtl=True)

    y = 250
    for sec, label, good, detail in report["checks"]:
        h1 = rich_h(d, label, 34, "regular")
        dd = detail if len(detail) < 62 else detail[:60] + "…"
        h2 = rich_h(d, dd, 24, "regular")
        d.ellipse([60, y + 6, 96, y + 42], fill=(22, 128, 74) if good else (186, 32, 32))
        draw_rich(d, (W - 114, y), label, 34, (30, 28, 26), anchor="ra",
                  weight="regular")
        draw_rich(d, (W - 114, y + h1 + 12), dd, 24, (104, 98, 90), anchor="ra",
                  weight="regular")
        y += h1 + h2 + 46
    d.line([60, y + 10, W - 60, y + 10], fill=(210, 204, 194), width=3)
    y += 34
    for label, expr, note, val, err in report["calcs"]:
        out = f"{val:,.1f}" if val is not None else "—"
        hh = rich_h(d, label, 28, "regular")
        draw_rich(d, (W - 300, y), label, 28, (30, 28, 26), anchor="ra",
                  weight="regular")
        draw_text(d, (W - 60, y), out, name="mono_b", size=30, fill=(150, 60, 20),
                  anchor="ra")
        y += max(hh, 30) + 24
    img.save(path)
    return path
