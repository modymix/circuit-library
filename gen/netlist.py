"""Netlist: the single source of electrical truth for a plate.

A netlist is a plain text file a human can review line by line. Nothing on a
plate exists unless it is in the netlist: every part, every pin, every value.
"""
import re
import shlex


class NetlistError(Exception):
    pass


class Part:
    def __init__(self, ref, kind, params, value, chip, pos, rot):
        self.ref = ref
        self.kind = kind
        self.params = params
        self.value = value
        self.chip = chip            # (title, sub, style) override, optional
        self.pos = pos              # (col, row) grid slot or None
        self.rot = rot              # 0/90/180/270
        self.pins = {}              # filled by the asset

    def __repr__(self):
        return f"<Part {self.ref} {self.kind}>"


class Netlist:
    def __init__(self):
        self.slug = ""
        self.title = ""
        self.title_en = ""
        self.subtitle = ""
        self.parts = {}
        self.nets = []              # [(name, [(ref, pin)], color)]
        self.calcs = []             # [(label, expression, note)]
        self.notes = []
        self.source = ""

    # ---------------------------------------------------------------- io --
    @classmethod
    def load(cls, path):
        nl = cls()
        nl.source = path
        with open(path, encoding="utf-8") as fh:
            raw = fh.read()
        for lineno, line in enumerate(raw.splitlines(), 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            try:
                nl._line(s)
            except Exception as exc:
                raise NetlistError(f"{path}:{lineno}: {s!r}: {exc}") from exc
        nl.validate()
        return nl

    def _line(self, s):
        head, _, rest = s.partition(" ")
        head = head.upper()
        if head == "PLATE":
            self.slug = rest.strip()
        elif head == "TITLE":
            self.title = _unquote(rest)
        elif head == "TITLE_EN":
            self.title_en = _unquote(rest)
        elif head == "SUBTITLE":
            self.subtitle = _unquote(rest)
        elif head == "NOTE":
            self.notes.append(_unquote(rest))
        elif head == "PART":
            self._part(rest)
        elif head == "NET":
            self._net(rest)
        elif head == "CALC":
            self._calc(rest)
        else:
            raise NetlistError(f"unknown directive {head}")

    def _part(self, rest):
        toks = shlex.split(rest)
        ref, kind = toks[0], toks[1]
        if ref in self.parts:
            raise NetlistError(f"duplicate ref {ref}")
        kv = {}
        for t in toks[2:]:
            k, _, v = t.partition("=")
            kv[k] = v
        params = {}
        for k in ("bands", "colour", "text", "label", "code", "body", "lens"):
            if k in kv:
                params[k] = kv[k]
        if "bands" in params:
            params["bands"] = tuple(b.strip() for b in params["bands"].split(","))
        if "text" in params:
            params["text"] = tuple(params["text"].split("|"))
        if "colour" in params:
            params["colour"] = tuple(int(c) for c in params["colour"].split(","))
        if "label" in params and kind in ("transistor", "switch", "capacitor"):
            if kind == "switch":
                params["label"] = tuple(params["label"].split("|"))
            elif kind == "capacitor":
                params["label"] = tuple(params["label"].split("|"))
            else:
                params["label"] = params["label"]
        chip = None
        if "chip" in kv:
            t, _, sub = kv["chip"].partition("|")
            chip = (t, sub, kv.get("chip_style", "value"))
        pos = None
        if "pos" in kv:
            c, r = kv["pos"].split(",")
            pos = (int(c), int(r))
        rot = int(kv.get("rot", 0))
        self.parts[ref] = Part(ref, kind, params, kv.get("value", ""), chip, pos, rot)

    def _net(self, rest):
        toks = shlex.split(rest)
        name = toks[0]
        color = None
        members = []
        for t in toks[1:]:
            if t.startswith("color="):
                color = t.split("=", 1)[1]
            else:
                ref, _, pin = t.partition(".")
                if not pin:
                    raise NetlistError(f"net member {t!r} needs ref.pin")
                members.append((ref, pin))
        if len(members) < 2:
            raise NetlistError(f"net {name} needs at least two pins")
        self.nets.append((name, members, color))

    def _calc(self, rest):
        toks = shlex.split(rest)
        self.calcs.append((toks[0], toks[1] if len(toks) > 1 else "",
                           " ".join(toks[2:])))

    # ---------------------------------------------------------- validate --
    def validate(self):
        if not self.slug:
            raise NetlistError("PLATE slug is required")
        if not self.parts:
            raise NetlistError("no parts")
        # every net member must name a real part and a real pin (pins are
        # checked again once assets are built)
        for name, members, _ in self.nets:
            for ref, pin in members:
                if ref not in self.parts:
                    raise NetlistError(f"net {name}: unknown part {ref}")
        # every part must appear in at least one net
        used = {ref for _, m, _ in self.nets for ref, _ in m}
        for ref in self.parts:
            if ref not in used:
                raise NetlistError(f"part {ref} is not connected to anything")
        # a pin may belong to only one net
        seen = {}
        for name, members, _ in self.nets:
            for ref, pin in members:
                if (ref, pin) in seen and seen[(ref, pin)] != name:
                    raise NetlistError(
                        f"pin {ref}.{pin} is in both {seen[(ref, pin)]} and {name}")
                seen[(ref, pin)] = name
        # every part needs a value: no plate leaves the library without one
        for ref, p in self.parts.items():
            if not p.value:
                raise NetlistError(f"part {ref} has no value=")

    # ------------------------------------------------------------- helpers --
    def pin_net(self):
        out = {}
        for name, members, _ in self.nets:
            for ref, pin in members:
                out[(ref, pin)] = name
        return out

    def net_color(self, name, declared):
        if declared:
            return declared
        return "black" if name.upper() in ("GND", "0V", "VSS", "GND1", "M") else "red"


def _unquote(s):
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        return s[1:-1]
    return s
