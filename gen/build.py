#!/usr/bin/env python3
"""Build plates and export the asset library.

  python3 build.py assets              # export every part as a transparent PNG
  python3 build.py plate <netlist>     # render a plate + its checklist
  python3 build.py all                 # everything in netlists/
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import parts as parts_mod
import style as S
import checklist as checklist_mod
import netlist as netlist_mod
from plate import PlateBuilder

ASSETS = os.path.join(ROOT, "assets")
OUT = os.path.join(ROOT, "out")

# the library: every asset, its real-world size, and its reference value
CATALOG = [
    ("resistor_carbon", "resistor", dict(bands=("brown", "black", "orange", "gold")),
     "مقاومة كربون 10kΩ ±5% ¼W"),
    ("resistor_metalfilm", "resistor", dict(bands=("yellow", "violet", "brown", "gold"),
                                            body="metalfilm"),
     "مقاومة ميتال فيلم 470Ω ±1%"),
    ("resistor_cement", "resistor", dict(bands=("red", "red", "white"), body="cement"),
     "مقاومة أسمنتية 22Ω 5W"),
    ("resistor_wirewound", "resistor", dict(bands=("brown", "black", "black"),
                                            body="wirewound"),
     "مقاومة سلكية 10Ω 10W"),
    ("ldr", "ldr", {}, "مقاومة ضوئية GL5528"),
    ("ntc", "ntc", {}, "ثيرمستور NTC 10kΩ"),
    ("ptc", "ptc", {}, "ثيرمستور PTC"),
    ("mov", "mov", {}, "فاريستور MOV 275V"),
    ("ceramic", "ceramic", {}, "مكثف سيراميك 104 = 100nF"),
    ("trimmer", "trimmer", {}, "مقاومة متغيرة ضبط 10kΩ"),
    ("pot", "pot", {}, "بوتنشيومتر 10kΩ"),
    ("battery", "battery", dict(text=("3.7 Volt", "Battery")), "بطارية 3.7V 2600mAh"),
    ("led", "led", {}, "ليد أحمر 5mm 2.0V"),
    ("transistor", "transistor", {}, "ترانزستور BC547"),
    ("switch", "switch", {}, "مفتاح تشغيل On/Off"),
    ("capacitor", "capacitor", dict(label=("1000µF", "25V", "105°C")),
     "مكثف إلكتروليتي 1000µF 25V"),
]


def export_assets():
    os.makedirs(ASSETS, exist_ok=True)
    manifest = []
    for name, kind, params, desc in CATALOG:
        part = parts_mod.build(kind, **params)
        path = os.path.join(ASSETS, f"{name}.png")
        part.img.save(path)
        manifest.append({
            "asset": name, "type": kind, "file": f"{name}.png",
            "width": part.img.size[0], "height": part.img.size[1],
            "body": list(part.body),
            "pins": {k: list(v) for k, v in part.pins.items()},
            "description_ar": desc,
        })
        print(f"  asset {name:22s} {part.img.size[0]}x{part.img.size[1]}  pins={list(part.pins)}")
    with open(os.path.join(ASSETS, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump({"version": 1, "grid": S.GRID, "plate": S.PLATE,
                   "min_body": S.MIN_BODY, "min_wire": S.MIN_WIRE,
                   "min_label": S.MIN_LABEL, "min_clear": S.MIN_CLEAR,
                   "assets": manifest}, fh, ensure_ascii=False, indent=2)
    print(f"manifest -> assets/manifest.json ({len(manifest)} assets)")


def build_plate(path):
    os.makedirs(OUT, exist_ok=True)
    nl = netlist_mod.Netlist.load(path)
    pb = PlateBuilder(nl, OUT)
    pb.route()
    pb.place_labels()
    slug = nl.slug
    png = os.path.join(OUT, f"{slug}.png")
    pb.render(png)
    report = checklist_mod.build(nl, pb, png)
    md = os.path.join(OUT, f"{slug}.checklist.md")
    with open(md, "w", encoding="utf-8") as fh:
        fh.write(report["markdown"])
    card = os.path.join(OUT, f"{slug}.checklist.png")
    checklist_mod.render_card(report, card)
    print(f"plate     -> {png}")
    print(f"checklist -> {md}")
    print(f"card      -> {card}")
    print(f"crossings={report['facts']['crossings']}  "
          f"pins={report['facts']['pins_total']}  "
          f"wires={report['facts']['nets']}")
    return report


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd == "assets":
        export_assets()
    elif cmd == "plate":
        build_plate(sys.argv[2])
    elif cmd == "all":
        export_assets()
        nd = os.path.join(ROOT, "netlists")
        for f in sorted(os.listdir(nd)):
            if f.endswith(".net"):
                print(f"\n== {f}")
                build_plate(os.path.join(nd, f))
    else:
        print(__doc__)
