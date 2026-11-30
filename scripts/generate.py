#!/usr/bin/env python3
"""Generate the profile README's images and its generated README sections.

Usage:   python3 scripts/generate.py
Needs:   Python 3.9+ and fontTools  (pip install fonttools)

Reads scripts/content.json and writes:
  assets/hero/hero-{dark,light}.svg      the hero
  assets/cards/<id>-{dark,light}.svg     each card's header (icon + name)
  assets/spacer.svg                      transparent 1x1 used to size tables
  README.md                              only the blocks between
                                         <!-- generated:<name> --> markers

All text inside images is converted to vector outlines from the bundled
Geist fonts (scripts/fonts, SIL OFL 1.1), so no image loads a font. Output
is deterministic: running it twice produces identical files.
"""
from __future__ import annotations

import base64
import json
import pathlib
import re
import sys
from html import escape

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

ROOT = pathlib.Path(__file__).resolve().parent.parent
FONT_DIR = ROOT / "scripts" / "fonts"

# --------------------------------------------------------------------------
# Design tokens
# --------------------------------------------------------------------------
THEMES = {
    "dark": {
        "text": "#F4F4F5",
        "secondary": "#A1A1AA",
        "tertiary": "#71717A",
        "accent": "#8498BD",
        "border": "#303137",
        # Tessera's own mark colours (tessera/apps/web/app/globals.css)
        "tessera_fg": "#ECEDEF",
        "tessera_accent": "#45C7A4",
    },
    "light": {
        "text": "#18181B",
        "secondary": "#52525B",
        "tertiary": "#8A8A93",
        "accent": "#4E6591",
        "border": "#E4E4E7",
        "tessera_fg": "#15171C",
        "tessera_accent": "#0B7A64",
    },
}

# Images are drawn at 2x; sizes below are in on-screen pixels.
S = 2
# The hero is drawn 460px wide. GitHub's narrowest README column (a 375px
# phone) is 293px, so it never shrinks below 0.64x and the tagline stays ~12px.
HERO_W = 460
# Card headers must fit the narrowest table cell (293 - 2 * 13 padding - 2
# border = 265px) so they are never scaled down.
HEADER_MAX_W = 265
HEADER_H, ICON = 44, 36


# --------------------------------------------------------------------------
# Text to outlines (with GPOS pair kerning)
# --------------------------------------------------------------------------
class Font:
    def __init__(self, filename: str):
        self.tt = TTFont(FONT_DIR / filename)
        self.cmap = self.tt.getBestCmap()
        self.glyphs = self.tt.getGlyphSet()
        self.upm = self.tt["head"].unitsPerEm
        self.metrics = self.tt["hmtx"].metrics
        self.cap_height = getattr(self.tt["OS/2"], "sCapHeight", 700)
        self.lookups = self._kern_lookups()

    def _kern_lookups(self):
        if "GPOS" not in self.tt:
            return []
        gpos = self.tt["GPOS"].table
        indices = sorted({i for fr in gpos.FeatureList.FeatureRecord
                          if fr.FeatureTag == "kern" for i in fr.Feature.LookupListIndex})
        lookups = []
        for i in indices:
            lookup = gpos.LookupList.Lookup[i]
            subtables = lookup.SubTable
            if lookup.LookupType == 9:
                subtables = [s.ExtSubTable for s in subtables]
            parsed = []
            for st in subtables:
                if getattr(st, "LookupType", 2) != 2:
                    continue
                cov = {g: n for n, g in enumerate(st.Coverage.glyphs)}
                if st.Format == 1:
                    pairs = {}
                    for g, n in cov.items():
                        for rec in st.PairSet[n].PairValueRecord:
                            pairs[(g, rec.SecondGlyph)] = getattr(rec.Value1, "XAdvance", 0) or 0
                    parsed.append(("pairs", cov, pairs))
                elif st.Format == 2:
                    parsed.append(("class", cov, st))
            lookups.append(parsed)
        return lookups

    def kern(self, left: str, right: str) -> float:
        total = 0
        for subtables in self.lookups:
            for kind, cov, data in subtables:
                if left not in cov:
                    continue
                if kind == "pairs":
                    if (left, right) in data:
                        total += data[(left, right)]
                        break
                else:
                    c1 = data.ClassDef1.classDefs.get(left, 0)
                    c2 = data.ClassDef2.classDefs.get(right, 0)
                    value = data.Class1Record[c1].Class2Record[c2].Value1
                    total += (getattr(value, "XAdvance", 0) or 0) if value else 0
                    break
        return total

    def layout(self, text: str, size: float, tracking: float = 0):
        """Return [(glyph, x)] and the advance width of a single line."""
        scale = size / self.upm
        out, x, prev = [], 0.0, None
        for ch in text:
            g = self.cmap.get(ord(ch))
            if g is None:
                sys.exit(f"Glyph missing for {ch!r} in {self.tt.reader.file.name}")
            if prev is not None:
                x += self.kern(prev, g) * scale + tracking
            out.append((g, x))
            x += self.metrics[g][0] * scale
            prev = g
        return out, x

    def width(self, text: str, size: float, tracking: float = 0) -> float:
        return self.layout(text, size, tracking)[1]

    def path(self, text: str, x: float, y: float, size: float, tracking: float = 0) -> str:
        scale = size / self.upm
        pen = SVGPathPen(self.glyphs, ntos=lambda v: f"{v:.2f}".rstrip("0").rstrip("."))
        for g, gx in self.layout(text, size, tracking)[0]:
            self.glyphs[g].draw(TransformPen(pen, (scale, 0, 0, -scale, x + gx, y)))
        return pen.getCommands()


FONTS = {
    "regular": Font("Geist-Regular.ttf"),
    "medium": Font("Geist-Medium.ttf"),
    "semibold": Font("Geist-SemiBold.ttf"),
    "mono": Font("GeistMono-Regular.ttf"),
}


def text(content, x, y, size, font, fill, tracking=0.0):
    """Outlined text in 2x coordinates. Returns (svg, advance)."""
    f = FONTS[font]
    d = f.path(content, x, y, size, tracking)
    return (f'<path fill="{fill}" d="{d}"/>' if d else ""), f.width(content, size, tracking)


def svg(w, h, title, body):
    """w, h in on-screen pixels; content is drawn at 2x."""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
            f'viewBox="0 0 {w * S} {h * S}" role="img" aria-labelledby="t" fill="none">\n'
            f'<title id="t">{escape(title)}</title>\n{body}\n</svg>\n')


# --------------------------------------------------------------------------
# Hero
# --------------------------------------------------------------------------
def hero(hc, t):
    w = HERO_W * S
    parts = []
    # (font, size px, tracking px, baseline px)
    eyebrow = ("medium", 15, 1.0, 15)
    name = ("semibold", 54, -1.4, 72)
    tagline = ("regular", 19.5, -0.1, 106)
    rule_y = 128
    support = ("regular", 15.5, 0, 155)
    height = 163

    def put(content, spec, colour, x=0):
        font, size, tracking, baseline = spec
        d, adv = text(content, x * S, baseline * S, size * S, font, colour, tracking * S)
        parts.append(d)
        return adv / S

    widths = [put(hc["eyebrow"], eyebrow, t["accent"]),
              put(hc["name"], name, t["text"]),
              put(hc["tagline"], tagline, t["secondary"])]
    parts.append(f'<path d="M0 {rule_y * S}H{w}" stroke="{t["border"]}" stroke-width="{S}"/>')
    x = 0.0
    for i, item in enumerate(hc["supporting"]):
        if i:
            x += put("  /  ", (support[0], support[1], 0, support[3]), t["tertiary"], x)
        x += put(item, support, t["secondary"], x)
    widths.append(x)
    if max(widths) > HERO_W:
        sys.exit(f"Hero text is {max(widths):.0f}px wide; the hero is {HERO_W}px. Shorten the copy.")
    title = (f'{hc["name"]}, {hc["eyebrow"].title()}. {hc["tagline"]} '
             f'{" / ".join(hc["supporting"])}.')
    return svg(HERO_W, height, title, "\n".join(parts))


# --------------------------------------------------------------------------
# Card headers
# --------------------------------------------------------------------------
def icon(spec, x, y, size, t):
    kind = spec["type"]
    if kind == "png":
        data = base64.b64encode((ROOT / spec["file"]).read_bytes()).decode()
        return f'<image x="{x}" y="{y}" width="{size}" height="{size}" href="data:image/png;base64,{data}"/>'
    if kind == "tessera":
        # Tessera's tile mark (apps/web/components/tile-mark.tsx), unmodified,
        # scaled to the optical size of a macOS app icon.
        k, o = size * 0.72 / 20, size * 0.14

        def tile(tx, ty, fill, opacity=1):
            op = f' fill-opacity="{opacity}"' if opacity != 1 else ""
            return (f'<rect x="{x + o + tx * k:.2f}" y="{y + o + ty * k:.2f}" width="{8 * k:.2f}" '
                    f'height="{8 * k:.2f}" rx="{2 * k:.2f}" fill="{fill}"{op}/>')
        return (tile(1, 1, t["tessera_fg"]) + tile(11, 1, t["tessera_fg"], 0.32)
                + tile(1, 11, t["tessera_fg"], 0.32) + tile(11, 11, t["tessera_accent"]))
    if kind == "monogram":
        # Neutral identifier for products without a public icon.
        inset = size * 0.1
        side = size - inset * 2
        box = (f'<rect x="{x + inset + 1}" y="{y + inset + 1}" width="{side - 2}" height="{side - 2}" '
               f'rx="{side * 0.225:.2f}" stroke="{t["border"]}" stroke-width="{S}"/>')
        f, gsize = FONTS["medium"], size * 0.36
        gx = x + (size - f.width(spec["letter"], gsize)) / 2
        gy = y + (size + f.cap_height / f.upm * gsize) / 2
        return box + text(spec["letter"], gx, gy, gsize, "medium", t["secondary"])[0]
    sys.exit(f"Unknown icon type {kind!r}")


def arrow(x, y, size, colour):
    """North-east arrow: the external-link indicator."""
    return (f'<path d="M{x} {y + size}L{x + size} {y}M{x + size * 0.3} {y}H{x + size}V{y + size * 0.7}" '
            f'stroke="{colour}" stroke-width="{1.25 * S}" stroke-linecap="round" stroke-linejoin="round"/>')


def header(card, t):
    """Icon + name (+ link arrow or status), never wider than HEADER_MAX_W."""
    top = (HEADER_H - ICON) / 2
    parts = [icon(card["icon"], 0, top * S, ICON * S, t)]
    cy = HEADER_H / 2
    name_size = 17
    f = FONTS["semibold"]
    baseline = cy + f.cap_height / f.upm * name_size / 2
    x = ICON + 12
    d, adv = text(card["name"], x * S, baseline * S, name_size * S, "semibold", t["text"], -0.15 * S)
    parts.append(d)
    x += adv / S
    if card.get("url"):
        x += 8
        parts.append(arrow(x * S, (cy - 4.5) * S, 9 * S, t["tertiary"]))
        x += 9
    if card.get("status"):
        x += 14
        parts.append(f'<circle cx="{(x + 3) * S}" cy="{cy * S}" r="{3 * S}" fill="{t["accent"]}"/>')
        x += 12
        d, adv = text(card["status"], x * S, (cy + 4) * S, 12 * S, "mono", t["secondary"])
        parts.append(d)
        x += adv / S
    w = int(x + 2)
    if w > HEADER_MAX_W:
        sys.exit(f"{card['name']}: header is {w}px wide (max {HEADER_MAX_W}px). Shorten the name or status.")
    return svg(w, HEADER_H, header_alt(card), "\n".join(parts)), w


def header_alt(card):
    if card.get("status"):
        return f'{card["name"]} ({card["status"].lower()})'
    return f'{card["name"]} on GitHub'


# --------------------------------------------------------------------------
# README sections (GitHub-safe HTML)
# --------------------------------------------------------------------------
# Tables are GitHub's only bordered container. A table shrinks to its content,
# so each one starts with a transparent spacer wider than any README column:
# GitHub's max-width:100% then makes every table exactly as wide as the column.
# It sits inside a bare <picture> so GitHub doesn't auto-link it.
SPACER = '<picture><img src="assets/spacer.svg" width="2000" height="1" align="right" alt=""></picture>'


def themed(base, w, h, alt):
    return (f'<picture><source media="(prefers-color-scheme: dark)" srcset="{base}-dark.svg">'
            f'<img src="{base}-light.svg" width="{w}" height="{h}" alt="{escape(alt)}"></picture>')


def cards_html(cards, widths):
    rows = []
    for i, c in enumerate(cards):
        head = themed(f"assets/cards/{c['id']}", widths[c["id"]], HEADER_H, header_alt(c))
        if c.get("url"):
            head = f'<a href="{c["url"]}">{head}</a>'
        cell = [SPACER + head if i == 0 else head,
                escape(c["description"]),
                f'<sub>{escape(" · ".join(c["meta"]))}</sub>']
        rows.append("<tbody><tr><td>\n" + "<br>\n".join(cell) + "\n</td></tr></tbody>")
    return "<table>\n" + "\n".join(rows) + "\n</table>"


def stack_html(groups):
    rows = []
    for i, g in enumerate(groups):
        # Non-breaking spaces keep multi-word chips ("SQL Server") on one line.
        chips = " ".join(f"<code>{escape(item).replace(' ', '&nbsp;')}</code>" for item in g["items"])
        label = f'<sub>{escape(g["label"].upper())}</sub>'
        cell = (SPACER if i == 0 else "") + label + "<br>\n" + chips
        rows.append("<tbody><tr><td>\n" + cell + "\n</td></tr></tbody>")
    return "<table>\n" + "\n".join(rows) + "\n</table>"


def replace_block(readme, name, html):
    pattern = re.compile(rf"(<!-- generated:{name} -->\n)(?:.*?\n)?(<!-- /generated:{name} -->)", re.S)
    if not pattern.search(readme):
        sys.exit(f"README.md is missing the <!-- generated:{name} --> markers")
    return pattern.sub(lambda m: m.group(1) + html + "\n" + m.group(2), readme)


# --------------------------------------------------------------------------
def main():
    content = json.loads((ROOT / "scripts" / "content.json").read_text(encoding="utf-8"))
    files, widths = {}, {}
    for theme, t in THEMES.items():
        files[f"assets/hero/hero-{theme}.svg"] = hero(content["hero"], t)
        for cards in content["sections"].values():
            for c in cards:
                files[f"assets/cards/{c['id']}-{theme}.svg"], widths[c["id"]] = header(c, t)
    files["assets/spacer.svg"] = '<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>\n'

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for name, cards in content["sections"].items():
        readme = replace_block(readme, name, cards_html(cards, widths))
    readme = replace_block(readme, "stack", stack_html(content["stack"]))
    files["README.md"] = readme

    for rel, data in files.items():
        path = ROOT / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data, encoding="utf-8")
        print(f"{rel}  ({len(data.encode()) / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
