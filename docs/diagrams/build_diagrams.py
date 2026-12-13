#!/usr/bin/env python3
"""Build the animated SVG diagrams used in the README.

Writes docs/images/<name>-dark.svg and docs/images/<name>-light.svg for:
current-state, solution, architecture, pipeline.

Animation uses SMIL (<animate>, <animateMotion>), which GitHub renders
inside <img>. Moving or blinking decorations carry class="motion" and are
hidden when the viewer asks for reduced motion; every diagram is readable
with no animation at all. Same visual language as the other portfolio
projects (palette, fonts, helper class), new drawings.

Numbers shown in the diagrams are either facts of the design (55 of 168
hours for weekdays-19-08) or output of scripts/cost-self-test.sh against the
committed price snapshot; rerun that and update CASE below if they change.

Usage:
    python3 docs/diagrams/build_diagrams.py
Standard library only.
"""

from __future__ import annotations

import pathlib
from xml.sax.saxutils import escape

OUT = pathlib.Path(__file__).resolve().parent.parent / "images"

SANS = '-apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif'
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"

THEMES = {
    "dark": {
        "bg": "#0D1117",
        "card": "#161B22",
        "stroke": "#30363D",
        "text": "#E6EDF3",
        "muted": "#7D8590",
        "accent": "#2F81F7",
        "green": "#3FB950",
        "purple": "#A371F7",
        "red": "#F85149",
        "amber": "#D29922",
        "tint": 0.16,
        "paper": "#F6F4EF",
        "ink": "#1F2A37",
    },
    "light": {
        "bg": "#FFFFFF",
        "card": "#F6F8FA",
        "stroke": "#D1D9E0",
        "text": "#1F2328",
        "muted": "#59636E",
        "accent": "#0969DA",
        "green": "#1A7F37",
        "purple": "#8250DF",
        "red": "#CF222E",
        "amber": "#9A6700",
        "tint": 0.10,
        "paper": "#F6F4EF",
        "ink": "#1F2A37",
    },
}


def e(text: str) -> str:
    return escape(text, {'"': "&quot;"})


def kt(*times: float) -> str:
    """keyTimes string. Always starts at 0 and ends at 1."""
    values = [0.0, *times, 1.0]
    for a, b in zip(values, values[1:], strict=False):
        if b < a:
            raise ValueError(f"keyTimes not increasing: {values}")
    return ";".join(f"{v:.4f}".rstrip("0").rstrip(".") if v not in (0, 1) else str(int(v)) for v in values)


class Svg:
    def __init__(self, width: int, height: int, theme: str, title: str, desc: str):
        self.w, self.h = width, height
        self.c = THEMES[theme]
        self.title, self.desc = title, desc
        self.parts: list[str] = []
        self._markers: dict[str, str] = {}

    def add(self, s: str) -> None:
        self.parts.append(s)

    # ---- primitives -------------------------------------------------------

    def rect(self, x, y, w, h, fill=None, stroke=None, rx=10, dash=False, sw=1.2, opacity=None):
        fill = fill or self.c["card"]
        stroke = stroke or self.c["stroke"]
        d = ' stroke-dasharray="6 5"' if dash else ""
        o = f' opacity="{opacity}"' if opacity is not None else ""
        self.add(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" '
            f'stroke-width="{sw}"{d}{o}/>'
        )

    def tinted(self, x, y, w, h, color, rx=10, dash=False, sw=1.4, k=1.0):
        d = ' stroke-dasharray="6 5"' if dash else ""
        self.add(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{color}" '
            f'fill-opacity="{self.c["tint"] * k:.3f}" stroke="{color}" stroke-width="{sw}"{d}/>'
        )

    def text(self, x, y, s, size=13, color=None, weight=400, anchor="start", mono=False):
        color = color or self.c["text"]
        fam = "m" if mono else "s"
        self.add(
            f'<text x="{x}" y="{y}" class="{fam}" font-size="{size}" font-weight="{weight}" fill="{color}" '
            f'text-anchor="{anchor}">{e(s)}</text>'
        )

    def line(self, d, color=None, sw=1.6, dash=False, arrow=True):
        color = color or self.c["muted"]
        m = f' marker-end="url(#arrow-{self.marker(color)})"' if arrow else ""
        da = ' stroke-dasharray="5 5"' if dash else ""
        self.add(
            f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}"{da}{m} '
            f'stroke-linecap="round" stroke-linejoin="round"/>'
        )

    def marker(self, color: str) -> str:
        key = color.lstrip("#")
        self._markers[key] = color
        return key

    def pill(self, x, y, w, h, label, color, mono=False, size=12, weight=600):
        self.add(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{h / 2}" fill="{color}" '
            f'fill-opacity="{self.c["tint"]}" stroke="{color}" stroke-width="1.2"/>'
        )
        self.text(
            x + w / 2, y + h / 2 + size * 0.36, label, size=size, color=color, weight=weight, anchor="middle", mono=mono
        )

    # ---- motion -----------------------------------------------------------

    def packet(self, path, color, dur, begin=0.0, r=4.5, key_points=None, key_times=None, show=None):
        """A dot that travels along a path, forever. `begin` is a phase offset
        (negative begin, so the dot is on its path at t=0). `show` = (cycle,
        on, off): the dot is only visible between those fractions."""
        begin = -begin if begin else 0
        extra = ""
        if key_points:
            extra = f' keyPoints="{key_points}" keyTimes="{key_times}" calcMode="linear"'
        vis, start = "", ""
        if show:
            cyc, on, off = show
            a, b = max(on, 0.0003), min(off, 0.9990)
            vis = (
                f'<animate attributeName="opacity" values="0;0;1;1;0;0" '
                f'keyTimes="{kt(a - 0.0002, a, b, b + 0.0002)}" dur="{cyc}s" repeatCount="indefinite"/>'
            )
            start = ' opacity="0"'
        self.add(
            f'<g class="motion"{start}>{vis}<circle r="{r}" fill="{color}">'
            f'<animateMotion dur="{dur}s" begin="{begin}s" repeatCount="indefinite" path="{path}"{extra}/>'
            f'</circle><circle r="{r * 2.2}" fill="{color}" opacity="0.18">'
            f'<animateMotion dur="{dur}s" begin="{begin}s" repeatCount="indefinite" path="{path}"{extra}/>'
            f"</circle></g>"
        )

    def pulse(self, cx, cy, color, begin=0.0, dur=2.0, r0=5, r1=16):
        begin = -begin if begin else 0
        self.add(
            f'<g class="motion"><circle cx="{cx}" cy="{cy}" r="{r0}" fill="none" stroke="{color}" stroke-width="2">'
            f'<animate attributeName="r" values="{r0};{r1}" keyTimes="0;1" dur="{dur}s" begin="{begin}s" '
            f'repeatCount="indefinite"/>'
            f'<animate attributeName="opacity" values="0.9;0" keyTimes="0;1" dur="{dur}s" begin="{begin}s" '
            f'repeatCount="indefinite"/></circle></g>'
        )
        self.add(f'<circle cx="{cx}" cy="{cy}" r="{r0}" fill="{color}"/>')

    def glow(self, x, y, w, h, color, cycle, on, off, rx=10, sw=2.4):
        """Outline that lights up between fractions `on` and `off` of a cycle."""
        a, b = max(on, 0.0002), min(off, 0.9990)
        self.add(
            f'<rect class="motion" x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="none" '
            f'stroke="{color}" stroke-width="{sw}" opacity="0">'
            f'<animate attributeName="opacity" values="0;0;1;1;0;0" '
            f'keyTimes="{kt(a - 0.0001, a, b, min(b + 0.008, 0.9999))}" dur="{cycle}s" repeatCount="indefinite"/>'
            f"</rect>"
        )

    def phase(self, cycle, on, off, motion=True):
        """Open a group that is visible only between fractions `on` and `off`.
        Close it with end(). With motion=True it disappears under reduced motion."""
        a, b = max(on, 0.0002), min(off, 0.9990)
        cls = ' class="motion"' if motion else ""
        self.add(
            f'<g{cls} opacity="0"><animate attributeName="opacity" values="0;0;1;1;0;0" '
            f'keyTimes="{kt(a - 0.0001, a, b, b + 0.0001)}" dur="{cycle}s" repeatCount="indefinite"/>'
        )

    def hide_during(self, cycle, on, off):
        """Open a group that is visible except between `on` and `off` (static
        content that an animated layer replaces for a while)."""
        a, b = max(on, 0.0002), min(off, 0.9990)
        self.add(
            f'<g><animate attributeName="opacity" values="1;1;0;0;1;1" '
            f'keyTimes="{kt(a - 0.0001, a, b, b + 0.0001)}" dur="{cycle}s" repeatCount="indefinite"/>'
        )

    def end(self) -> None:
        self.add("</g>")

    def dash_flow(self, d, color, dur=1.2, sw=1.8, dash="4 8"):
        self.add(
            f'<path class="motion" d="{d}" fill="none" stroke="{color}" stroke-width="{sw}" '
            f'stroke-dasharray="{dash}" stroke-linecap="round">'
            f'<animate attributeName="stroke-dashoffset" values="24;0" keyTimes="0;1" dur="{dur}s" '
            f'repeatCount="indefinite"/></path>'
        )

    # ---- icons (simple original shapes) -----------------------------------

    def icon_person(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8">'
            f'<circle cx="12" cy="8" r="5"/><path d="M2 26 C2 17 22 17 22 26"/></g>'
        )

    def icon_people(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8">'
            f'<circle cx="10" cy="8" r="4.5"/><path d="M1 25 C1 17 19 17 19 25"/>'
            f'<circle cx="22" cy="9" r="3.6"/><path d="M21 15.5 C26 15.5 29 18 29 24"/></g>'
        )

    def icon_check(self, x, y, color, r=9):
        self.add(
            f'<g transform="translate({x},{y})"><circle r="{r}" fill="{color}" fill-opacity="0.15" '
            f'stroke="{color}" stroke-width="1.6"/><path d="M{-r * 0.45} 0 l{r * 0.3} {r * 0.35} '
            f'l{r * 0.6} {-r * 0.7}" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round"/></g>'
        )

    def icon_cross(self, x, y, color, r=9):
        q = r * 0.38
        self.add(
            f'<g transform="translate({x},{y})"><circle r="{r}" fill="{color}" fill-opacity="0.15" '
            f'stroke="{color}" stroke-width="1.6"/><path d="M{-q} {-q} L{q} {q} M{q} {-q} L{-q} {q}" '
            f'stroke="{color}" stroke-width="1.8" stroke-linecap="round"/></g>'
        )

    def icon_warn(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8">'
            f'<path d="M12 2 L23 22 H1 Z" stroke-linejoin="round"/><path d="M12 9 V15"/>'
            f'<circle cx="12" cy="18.5" r="0.9" fill="{color}"/></g>'
        )

    def icon_db(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8">'
            f'<ellipse cx="12" cy="5" rx="10" ry="4"/>'
            f'<path d="M2 5 V21 C2 26 22 26 22 21 V5 M2 13 C2 18 22 18 22 13"/></g>'
        )

    def icon_key(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8">'
            f'<circle cx="7" cy="12" r="5.5"/><path d="M12.5 12 H25 M21 12 V17 M25 12 V16"/></g>'
        )

    def icon_logs(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8">'
            f'<rect x="1" y="1" width="24" height="24" rx="3"/>'
            f'<path d="M6 19 V13 M11 19 V8 M16 19 V11 M21 19 V6"/></g>'
        )

    def icon_box(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8" '
            f'stroke-linejoin="round"><path d="M13 1 L25 7 V19 L13 25 L1 19 V7 Z"/>'
            f'<path d="M1 7 L13 13 L25 7 M13 13 V25"/></g>'
        )

    def icon_id(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8">'
            f'<rect x="1" y="3" width="26" height="20" rx="3"/><circle cx="9" cy="11" r="3"/>'
            f'<path d="M4 19 C4 15 14 15 14 19 M17 9 H24 M17 13 H24 M17 17 H22"/></g>'
        )

    def icon_gear(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8">'
            f'<circle cx="12" cy="12" r="4"/><path d="M12 1 V5 M12 19 V23 M1 12 H5 M19 12 H23 '
            f'M4.2 4.2 L7 7 M17 17 L19.8 19.8 M4.2 19.8 L7 17 M17 7 L19.8 4.2"/></g>'
        )

    def icon_lock(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8">'
            f'<rect x="2" y="10" width="18" height="13" rx="2"/><path d="M6 10 V6 C6 1 16 1 16 6 V10"/>'
            f'<circle cx="11" cy="16.5" r="1.6" fill="{color}"/></g>'
        )

    def icon_swap(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8" '
            f'stroke-linecap="round" stroke-linejoin="round"><path d="M3 8 H21 L16 3 M21 16 H3 L8 21"/></g>'
        )

    def icon_moon(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8">'
            f'<path d="M17 3 A10 10 0 1 0 23 17 A8 8 0 0 1 17 3 Z" stroke-linejoin="round"/></g>'
        )

    def icon_wrench(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8" '
            f'stroke-linejoin="round"><path d="M15 3 A6 6 0 0 0 9.5 11 L2 18.5 L5.5 22 L13 14.5 '
            f'A6 6 0 0 0 21 9 L17.5 12.5 L13.5 10.5 L11.5 6.5 Z"/></g>'
        )

    # ---- output -----------------------------------------------------------

    def render(self) -> str:
        c = self.c
        markers = "".join(
            f'<marker id="arrow-{k}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
            f'orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="{v}"/></marker>'
            for k, v in sorted(self._markers.items())
        )
        style = (
            f".s{{font-family:{SANS};}}"
            f".m{{font-family:{MONO};}}"
            "@media (prefers-reduced-motion: reduce){.motion{display:none;}}"
        )
        head = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" '
            f'height="{self.h}" role="img" aria-labelledby="t d">'
            f'<title id="t">{e(self.title)}</title><desc id="d">{e(self.desc)}</desc>'
            f"<style>{style}</style><defs>{markers}</defs>"
            f'<rect width="{self.w}" height="{self.h}" rx="14" fill="{c["bg"]}" stroke="{c["stroke"]}"/>'
        )
        return head + "\n".join(self.parts) + "</svg>\n"


def header(s: Svg, kicker: str, title: str, sub: str) -> None:
    c = s.c
    s.text(40, 44, kicker.upper(), size=12, color=c["accent"], weight=700)
    s.text(40, 72, title, size=22, color=c["text"], weight=700)
    s.text(40, 96, sub, size=13.5, color=c["muted"])


# ---------------------------------------------------------------------------
# extra icons for this project (simple original shapes)
# ---------------------------------------------------------------------------


def icon_vm(s: Svg, x, y, color, sc=1.0):
    s.add(
        f'<g transform="translate({x},{y}) scale({sc})" fill="none" stroke="{color}" stroke-width="1.8">'
        f'<rect x="1" y="2" width="24" height="16" rx="2"/><path d="M8 23 H18 M13 18 V23"/>'
        f'<path d="M5 7 H12 M5 11 H16" stroke-linecap="round"/></g>'
    )


def icon_clock(s: Svg, x, y, color, sc=1.0):
    s.add(
        f'<g transform="translate({x},{y}) scale({sc})" fill="none" stroke="{color}" stroke-width="1.8">'
        f'<circle cx="12" cy="12" r="10.5"/><path d="M12 6 V12 L16 15" stroke-linecap="round"/></g>'
    )


def icon_tag(s: Svg, x, y, color, sc=1.0):
    s.add(
        f'<g transform="translate({x},{y}) scale({sc})" fill="none" stroke="{color}" stroke-width="1.8" '
        f'stroke-linejoin="round"><path d="M2 2 H12 L23 13 L13 23 L2 12 Z"/><circle cx="7.5" cy="7.5" r="2"/></g>'
    )


def icon_receipt(s: Svg, x, y, color, sc=1.0):
    s.add(
        f'<g transform="translate({x},{y}) scale({sc})" fill="none" stroke="{color}" stroke-width="1.8" '
        f'stroke-linejoin="round"><path d="M3 1 H21 V25 L18 23 L15 25 L12 23 L9 25 L6 23 L3 25 Z"/>'
        f'<path d="M7 7 H17 M7 12 H17 M7 17 H13" stroke-linecap="round"/></g>'
    )


def icon_bell(s: Svg, x, y, color, sc=1.0):
    s.add(
        f'<g transform="translate({x},{y}) scale({sc})" fill="none" stroke="{color}" stroke-width="1.8" '
        f'stroke-linejoin="round"><path d="M5 18 V11 C5 6 8 3 12 3 C16 3 19 6 19 11 V18 L21 20 H3 Z"/>'
        f'<path d="M9.5 22.5 C10 24 14 24 14.5 22.5"/></g>'
    )


def icon_shield(s: Svg, x, y, color, sc=1.0):
    s.add(
        f'<g transform="translate({x},{y}) scale({sc})" fill="none" stroke="{color}" stroke-width="1.8" '
        f'stroke-linejoin="round"><path d="M12 1 L22 5 V12 C22 18 17 22 12 24 C7 22 2 18 2 12 V5 Z"/>'
        f'<path d="M7.5 12 L11 15.5 L17 9" stroke-linecap="round"/></g>'
    )


def icon_search(s: Svg, x, y, color, sc=1.0):
    s.add(
        f'<g transform="translate({x},{y}) scale({sc})" fill="none" stroke="{color}" stroke-width="1.8">'
        f'<circle cx="10" cy="10" r="7.5"/><path d="M15.5 15.5 L23 23" stroke-linecap="round"/></g>'
    )


def icon_branch(s: Svg, x, y, color, sc=1.0):
    s.add(
        f'<g transform="translate({x},{y}) scale({sc})" fill="none" stroke="{color}" stroke-width="1.8">'
        f'<circle cx="6" cy="5" r="3"/><circle cx="6" cy="21" r="3"/><circle cx="18" cy="8" r="3"/>'
        f'<path d="M6 8 V18 M18 11 C18 16 9 14 7 18"/></g>'
    )


def icon_disk(s: Svg, x, y, color, sc=1.0):
    s.add(
        f'<g transform="translate({x},{y}) scale({sc})" fill="none" stroke="{color}" stroke-width="1.8">'
        f'<rect x="2" y="2" width="22" height="22" rx="3"/><circle cx="13" cy="13" r="5"/>'
        f'<circle cx="13" cy="13" r="1.2" fill="{color}"/></g>'
    )


def icon_ip(s: Svg, x, y, color, sc=1.0):
    s.add(
        f'<g transform="translate({x},{y}) scale({sc})" fill="none" stroke="{color}" stroke-width="1.8">'
        f'<circle cx="12" cy="12" r="10.5"/><path d="M1.5 12 H22.5 M12 1.5 C6 7 6 17 12 22.5 '
        f'M12 1.5 C18 7 18 17 12 22.5"/></g>'
    )


def draw_icon(s: Svg, icon, x, y, color, sc=1.0):
    """Draw a module-level icon function or a bound Svg icon method."""
    if getattr(icon, "__self__", None) is s:
        icon(x, y, color, sc)
    else:
        icon(s, x, y, color, sc)


DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def week_grid(s: Svg, x, y, cw, ch, scheduled: bool) -> None:
    """One week of a simulation runner, one cell per hour.

    scheduled=False: running all 168 hours; weekdays 08-19 used, the rest idle.
    scheduled=True: running only weekdays 08-19 (auto-shutdown=weekdays-19-08).
    """
    c = s.c
    for d, day in enumerate(DAYS):
        ry = y + d * (ch + 3)
        s.text(x - 8, ry + ch - 3, day, size=11, color=c["muted"], anchor="end")
        for h in range(24):
            cx = x + h * (cw + 1.5)
            used = d < 5 and 8 <= h < 19
            if used:
                fill, op, stroke = c["accent"], 0.85, "none"
            elif scheduled:
                fill, op, stroke = c["bg"], 1, c["stroke"]
            else:
                fill, op, stroke = c["amber"], 0.55, "none"
            s.add(
                f'<rect x="{cx:.1f}" y="{ry}" width="{cw}" height="{ch}" rx="2" fill="{fill}" '
                f'fill-opacity="{op}" stroke="{stroke}" stroke-width="0.8"/>'
            )
    gw = 24 * (cw + 1.5)
    for h in (0, 6, 12, 18, 24):
        s.text(
            x + h * (cw + 1.5) - (2 if h == 24 else 0),
            y + 7 * (ch + 3) + 12,
            f"{h:02d}",
            size=10,
            color=c["muted"],
            anchor="middle",
            mono=True,
        )
    # "now" marker sweeping through each day
    gh = 7 * (ch + 3) - 3
    s.add(
        f'<g class="motion"><rect x="{x - 1}" y="{y - 3}" width="2.5" height="{gh + 6}" fill="{c["text"]}" '
        f'opacity="0.75"><animate attributeName="x" values="{x - 1};{x + gw - 2}" keyTimes="0;1" dur="8s" '
        f'repeatCount="indefinite"/></rect></g>'
    )


# ---------------------------------------------------------------------------
# a) current state
# ---------------------------------------------------------------------------


def current_state(theme: str) -> str:
    s = Svg(
        1200,
        700,
        theme,
        "Current state: dev and test environments run all night, and the cost is seen a month later",
        "Scenario. Simulation teams of an autonomous-driving software company run dev and test runners on Azure. "
        "The runners are needed on weekdays from 08:00 to 19:00, 55 of the 168 hours in a week, but run all 168. "
        "Over the month the cost keeps rising and nobody looks until the invoice arrives after month end. Then "
        "people find unattached disks, unused public IPs, debug-level logs and resources with no owner tag.",
    )
    c = s.c
    header(
        s,
        "Scenario · today",
        "Dev and test runners run all week, and the bill is the first cost report",
        "Simulation teams of an autonomous-driving software company. Cost is reviewed after the invoice arrives.",
    )

    # ---- one week of a runner
    px, py, pw, ph = 40, 124, 640, 330
    s.rect(px, py, pw, ph)
    icon_vm(s, px + 20, py + 18, c["text"], 0.9)
    s.text(px + 52, py + 34, "One week of a simulation runner (VM, Standard_D4s_v5)", size=14, weight=700)
    week_grid(s, px + 66, py + 62, 20, 22, scheduled=False)
    ly = py + 290
    s.add(f'<rect x="{px + 66}" y="{ly - 10}" width="14" height="12" rx="2" fill="{c["accent"]}" fill-opacity="0.85"/>')
    s.text(px + 86, ly, "needed: weekdays 08:00-19:00, 55 of 168 hours", size=12)
    s.add(f'<rect x="{px + 380}" y="{ly - 10}" width="14" height="12" rx="2" fill="{c["amber"]}" fill-opacity="0.55"/>')
    s.text(px + 400, ly, "running anyway: 113 hours", size=12, color=c["amber"], weight=600)
    s.pill(px + pw - 150, py + 18, 130, 24, "state: running", c["amber"], size=11.5)
    s.icon_moon(px + pw - 182, py + 18, c["amber"], 0.85)

    # ---- the month and the invoice
    mx, my, mw, mh = 700, 124, 460, 330
    s.rect(mx, my, mw, mh)
    s.text(mx + 20, my + 34, "Spend over the month", size=14, weight=700)
    s.text(mx + 20, my + 54, "illustration, not measured data", size=11.5, color=c["muted"])
    gx0, gx1, gy0, gy1 = mx + 40, mx + 300, my + 80, my + 270
    s.add(f'<path d="M{gx0} {gy1} H{gx1}" stroke="{c["stroke"]}" stroke-width="1.2"/>')
    s.add(f'<path d="M{gx0} {gy0} V{gy1}" stroke="{c["stroke"]}" stroke-width="1.2"/>')
    for i, label in enumerate(["day 1", "15", "30"]):
        s.text(gx0 + (gx1 - gx0) * i / 2, gy1 + 18, label, size=11, color=c["muted"], anchor="middle")
    # steady climb with weekend steps: the runners never stop
    pts, val = [], 0.0
    for day in range(31):
        pts.append((gx0 + (gx1 - gx0) * day / 30, gy1 - (gy1 - gy0 - 10) * val))
        val += 1 / 31
    d = "M" + " L".join(f"{xx:.1f} {yy:.1f}" for xx, yy in pts)
    cycle = 12.0
    s.add(f'<path d="{d}" fill="none" stroke="{c["amber"]}" stroke-width="2.6" stroke-linejoin="round"/>')
    # "today" travels along the month; the invoice lights up after month end
    s.add(
        f'<g class="motion"><circle r="5" fill="{c["amber"]}" stroke="{c["bg"]}" stroke-width="2">'
        f'<animateMotion dur="{cycle}s" repeatCount="indefinite" path="{d}" keyPoints="0;1;1" '
        f'keyTimes="0;0.7;1" calcMode="linear"/></circle></g>'
    )
    s.text(gx0 + 8, gy0 + 4, "nobody looks at cost here", size=11.5, color=c["muted"])
    # invoice card, arrives after month end
    ix, iy = mx + 316, my + 92
    s.add(
        f'<rect x="{ix}" y="{iy}" width="128" height="160" rx="8" fill="{c["card"]}" '
        f'stroke="{c["red"]}" stroke-width="1.6"/>'
    )
    icon_receipt(s, ix + 14, iy + 14, c["red"], 1.0)
    s.text(ix + 46, iy + 32, "Invoice", size=13, weight=700, color=c["red"])
    s.text(ix + 14, iy + 62, "arrives after", size=11.5)
    s.text(ix + 14, iy + 78, "month end", size=11.5)
    s.text(ix + 14, iy + 104, "Which team?", size=11.5, color=c["muted"])
    s.text(ix + 14, iy + 120, "Which change?", size=11.5, color=c["muted"])
    s.text(ix + 14, iy + 136, "Still running?", size=11.5, color=c["muted"])
    s.glow(ix - 3, iy - 3, 134, 166, c["red"], cycle, 0.72, 0.98)
    s.text(
        mx + 20,
        my + mh - 22,
        "The first cost report is the bill: too late to change last month.",
        size=12,
        color=c["red"],
        weight=600,
    )

    # ---- where the money goes unnoticed
    ty = 486
    s.text(40, ty, "Where the money goes unnoticed", size=14, weight=700)
    cards = [
        (icon_branch, "No price before merge", "a pull request adds VMs;", "the cost shows up next month"),
        (s.icon_moon, "Idle nights, weekends", "runners and dev databases", "stay on 113 hours a week"),
        (icon_disk, "Leftovers", "disks, public IPs, snapshots", "outlive the VMs they served"),
        (icon_tag, "No owner", "no cost-center or owner tag:", "nobody to ask, nobody to charge"),
        (s.icon_logs, "Verbose logs", "debug Syslog ingested at", "full price, no daily cap"),
    ]
    cw_, gap = 214, 10
    for i, (icon, t, l1, l2) in enumerate(cards):
        x = 40 + i * (cw_ + gap)
        s.rect(x, ty + 14, cw_, 104, stroke=c["red"])
        draw_icon(s, icon, x + 14, ty + 30, c["red"], 0.85)
        s.text(x + 46, ty + 47, t, size=13, weight=700, color=c["red"])
        s.text(x + 14, ty + 78, l1, size=11.5, color=c["muted"])
        s.text(x + 14, ty + 96, l2, size=11.5, color=c["muted"])
        s.glow(x - 3, ty + 11, cw_ + 6, 110, c["red"], 10.0, i * 0.2, i * 0.2 + 0.18)
    s.text(
        40,
        664,
        "Engineers need the runners in working hours. Nothing switches them off, and nothing prices a change",
        size=12.5,
        color=c["muted"],
    )
    s.text(40, 682, "before it is merged.", size=12.5, color=c["muted"])
    return s.render()


# ---------------------------------------------------------------------------
# b) solution
# ---------------------------------------------------------------------------

# Output of scripts/cost-self-test.sh, case batch-pool (price snapshot 2026-12-05).
CASE = {"base": "231.42", "head": "1,552.34", "diff": "+1,320.92", "budget": "500.00", "limit": "150.00"}


def solution(theme: str) -> str:
    s = Svg(
        1200,
        730,
        theme,
        "Solution: every pull request is priced and gated, and idle runners are switched off by tag",
        "A pull request that changes the Terraform is priced against its base branch with a committed Azure "
        "retail price snapshot. The gate checks the budget, the monthly increase, the cost tags and the "
        "auto-shutdown tag; a change over the limit is blocked before it is merged. After deployment an hourly "
        "Automation runbook deallocates tagged runners outside weekdays 08:00-19:00. Budgets with actual and "
        "forecast alerts, a cost anomaly alert, Azure Policy for tags, capped log ingestion and an "
        "orphaned-resource report cover what the pull request cannot see.",
    )
    c = s.c
    header(
        s,
        "Scenario · with this repository",
        "Cost is checked before merge, and idle runners are switched off by schedule",
        "Each pull request is priced against its base branch. Tagged compute is deallocated outside working hours.",
    )
    cycle = 12.0

    # ---- flow
    fy, bw, bh, gap = 128, 208, 96, 20
    steps = [
        (icon_branch, "Pull request", "changes infra/*.tf", c["accent"]),
        (icon_receipt, "Price it", "base vs head, snapshot", c["accent"]),
        (icon_shield, "Gate", "budget, increase, tags", c["purple"]),
        (s.icon_box, "Deploy", "terraform apply", c["green"]),
        (icon_clock, "Run it cheaply", "start/stop by tag", c["green"]),
    ]
    xs = [40 + i * (bw + gap) for i in range(5)]
    mid = fy + bh / 2
    lane = fy + 54  # packets run between title and subtitle, drawn on top of the cards
    for i, (icon, title, sub, col) in enumerate(steps):
        x = xs[i]
        s.rect(x, fy, bw, bh, stroke=col, sw=1.4)
        draw_icon(s, icon, x + 16, fy + 18, col, 0.9)
        s.text(x + 50, fy + 36, title, size=14, weight=700)
        s.text(x + 16, fy + 78, sub, size=12, color=c["muted"])
        if i < 4:
            s.line(f"M{x + bw + 2} {mid} H{x + bw + gap - 2}", sw=1.4)
    full = f"M{xs[0] + 20} {lane} H{xs[4] + bw - 20}"
    stop_at_gate = f"M{xs[0] + 20} {lane} H{xs[2] + bw / 2}"
    for k in range(3):
        s.packet(full, c["green"], 6.0, begin=k * 2.0, r=4.5, show=(cycle, 0.0, 0.5))
    s.add(
        f'<g class="motion" opacity="0"><animate attributeName="opacity" values="0;0;1;1;0" '
        f'keyTimes="{kt(0.5, 0.5002, 0.98)}" dur="{cycle}s" repeatCount="indefinite"/>'
        f'<circle r="5" fill="{c["red"]}"><animateMotion dur="{cycle}s" repeatCount="indefinite" '
        f'path="{stop_at_gate}" keyPoints="0;0;1;1" keyTimes="{kt(0.5, 0.68)}" calcMode="linear"/></circle></g>'
    )
    # blocked branch under the gate
    gx = xs[2]
    s.line(f"M{gx + bw / 2} {fy + bh + 2} V{fy + bh + 26}", color=c["red"], sw=1.4)
    s.rect(gx, fy + bh + 28, bw, 34, stroke=c["red"], dash=True, rx=8)
    s.text(gx + bw / 2, fy + bh + 50, "over the limit: blocked", size=12, color=c["red"], weight=700, anchor="middle")
    s.glow(gx - 3, fy + bh + 25, bw + 6, 40, c["red"], cycle, 0.68, 0.98)
    s.glow(xs[4] - 3, fy - 3, bw + 6, bh + 6, c["green"], cycle, 0.36, 0.5)

    # ---- job summary of a blocked change
    jx, jy, jw, jh = 40, 300, 520, 268
    s.rect(jx, jy, jw, jh)
    s.text(jx + 20, jy + 30, "Job summary: Cost estimate: BLOCKED", size=14, weight=700)
    s.text(jx + 20, jy + 50, "cost gate self-test, batch pool of 4 always-on runners", size=11.5, color=c["muted"])
    rows = [
        ("Base (main)", CASE["base"]),
        ("This change", CASE["head"]),
        ("Difference", CASE["diff"]),
        ("Budget", CASE["budget"]),
    ]
    for i, (k, v) in enumerate(rows):
        y = jy + 82 + i * 24
        bold = 700 if k == "Difference" else 400
        s.text(jx + 20, y, k, size=12.5, weight=bold)
        s.text(jx + 250, y, f"{v} EUR", size=12.5, weight=bold, anchor="end", mono=True)
    checks = [
        (False, f"Increase at most {CASE['limit']} EUR/month"),
        (False, f"Monthly estimate within budget ({CASE['budget']})"),
        (True, "Required tags (cost-center, owner, environment)"),
        (True, "auto-shutdown tag on dev/test compute"),
    ]
    for i, (ok, label) in enumerate(checks):
        y = jy + 196 + i * 21
        (s.icon_check if ok else s.icon_cross)(jx + 28, y - 4, c["green"] if ok else c["red"], r=6.5)
        s.text(jx + 42, y, label, size=11.5, color=c["text"] if ok else c["red"], weight=400 if ok else 600)
    s.add(
        f'<rect x="{jx + 280}" y="{jy + 66}" width="220" height="104" rx="8" fill="{c["bg"]}" stroke="{c["stroke"]}"/>'
    )
    s.text(jx + 292, jy + 88, "Prices", size=12, weight=700)
    s.text(jx + 292, jy + 108, "Azure Retail Prices API,", size=11.5, color=c["muted"])
    s.text(jx + 292, jy + 124, "snapshot 2026-12-05, EUR,", size=11.5, color=c["muted"])
    s.text(jx + 292, jy + 140, "pay-as-you-go. No network", size=11.5, color=c["muted"])
    s.text(jx + 292, jy + 156, "calls in CI.", size=11.5, color=c["muted"])
    s.glow(jx + 14, jy + 180, 330, 44, c["red"], cycle, 0.68, 0.98, rx=6, sw=2)

    # ---- the week with auto-shutdown
    wx, wy, ww, wh = 580, 300, 580, 268
    s.rect(wx, wy, ww, wh)
    icon_vm(s, wx + 20, wy + 16, c["text"], 0.9)
    s.text(wx + 52, wy + 32, "The same runner with auto-shutdown=weekdays-19-08", size=14, weight=700)
    week_grid(s, wx + 56, wy + 54, 19, 20, scheduled=True)
    ly = wy + 250
    s.add(f'<rect x="{wx + 56}" y="{ly - 10}" width="14" height="12" rx="2" fill="{c["accent"]}" fill-opacity="0.85"/>')
    s.text(wx + 76, ly, "running 55 h", size=12)
    s.add(f'<rect x="{wx + 180}" y="{ly - 10}" width="14" height="12" rx="2" fill="{c["bg"]}" stroke="{c["stroke"]}"/>')
    s.text(wx + 200, ly, "deallocated 113 h: no compute charge, disks still bill", size=12, color=c["muted"])
    # status pill in step with the sweep (8 s per day, running 08:00-19:00)
    px = wx + ww - 140
    s.pill(px, wy + 14, 124, 24, "deallocated", c["muted"], size=11.5)
    s.phase(8.0, 8 / 24, 19 / 24)
    s.add(f'<rect x="{px - 2}" y="{wy + 12}" width="128" height="28" rx="14" fill="{c["card"]}"/>')
    s.pill(px, wy + 14, 124, 24, "running", c["accent"], size=11.5)
    s.end()

    # ---- what covers the rest
    ty = 590
    s.text(40, ty, "Guardrails for what a pull request cannot see", size=14, weight=700)
    tiles = [
        (icon_bell, "Budgets", "50/80/100 % actual,", "80/100 % forecast", c["amber"]),
        (icon_search, "Anomaly alert", "daily anomaly detection", "on the subscription", c["amber"]),
        (icon_tag, "Azure Policy", "require + inherit tags,", "audit auto-shutdown tag", c["purple"]),
        (s.icon_logs, "Log ingestion", "1 GB/day cap, Basic tables,", "DCR drops noisy rows", c["accent"]),
        (icon_disk, "Orphan report", "6 Resource Graph queries,", "waste priced per row", c["green"]),
    ]
    tw = 214
    for i, (icon, t, l1, l2, col) in enumerate(tiles):
        x = 40 + i * (tw + 10)
        s.rect(x, ty + 14, tw, 92, stroke=col)
        draw_icon(s, icon, x + 14, ty + 28, col, 0.85)
        s.text(x + 46, ty + 45, t, size=13, weight=700)
        s.text(x + 14, ty + 74, l1, size=11.5, color=c["muted"])
        s.text(x + 14, ty + 92, l2, size=11.5, color=c["muted"])
    return s.render()


# ---------------------------------------------------------------------------
# c) architecture
# ---------------------------------------------------------------------------


def card(s: Svg, x, y, w, h, title, lines, color, icon=None, mono_title=False, size=11.5):
    c = s.c
    s.rect(x, y, w, h, stroke=color, sw=1.3)
    tx = x + 14
    if icon is not None:
        draw_icon(s, icon, x + 12, y + 12, color, 0.8)
        tx = x + 42
    s.text(tx, y + 28, title, size=13, weight=700, mono=mono_title)
    for i, line in enumerate(lines):
        s.text(x + 14, y + 52 + i * 17, line, size=size, color=c["muted"])


def architecture(theme: str) -> str:
    s = Svg(
        1200,
        800,
        theme,
        "Architecture: cost checks in GitHub Actions, guardrails in the Azure subscription",
        "GitHub Actions reads the Terraform and a committed price snapshot, and prices each pull request without "
        "Azure credentials. In Azure, a resource group holds the simulation runners with auto-shutdown tags, a "
        "Log Analytics workspace with a daily cap fed by a filtering data collection rule, an Automation account "
        "whose hourly Python runbook finds tagged resources through Resource Graph and deallocates or starts "
        "them with a custom role scoped to the resource group, and a resource group budget that notifies an "
        "action group. At subscription scope, Azure Policy requires and inherits cost tags and audits the "
        "auto-shutdown tag, and a cost anomaly alert watches daily spend. An operator deploys from Azure Cloud "
        "Shell and runs the orphaned-resource report against Resource Graph.",
    )
    c = s.c
    header(
        s,
        "Architecture",
        "Priced in GitHub before merge, guarded in Azure after deploy",
        "CI holds no Azure credentials. Deployment and the live reports run from Azure Cloud Shell "
        "(docs/RUNBOOK.md part C).",
    )

    # ---- left: GitHub and the operator
    lx, lw = 40, 290
    card(
        s,
        lx,
        124,
        lw,
        150,
        "GitHub repository",
        [
            "infra/*.tf (the workload and guardrails)",
            "config/cost-policy.yaml",
            "pricing/azure-retail-prices-2026-12-05.json",
            "automation/start_stop.py",
            "orphans/queries.yaml + samples/",
        ],
        c["text"],
        icon_branch,
    )
    card(
        s,
        lx,
        294,
        lw,
        188,
        "GitHub Actions (ci.yml)",
        [
            "cost estimate: base vs head, job summary",
            "cost gate self-test (6 cases)",
            "terraform test, mocked azurerm",
            "TFLint, Checkov, actionlint, ShellCheck",
            "start/stop and orphan tests (pytest)",
            "permissions: contents: read; no secrets",
        ],
        c["accent"],
        s.icon_gear,
    )
    s.line(f"M{lx + lw / 2} 276 V292", sw=1.3)
    s.rect(lx, 502, lw, 84, dash=True, stroke=c["muted"])
    s.text(lx + 14, 528, "prices.azure.com", size=13, weight=700, mono=True)
    s.text(lx + 14, 550, "Retail Prices API, public, no auth.", size=11.5, color=c["muted"])
    s.text(lx + 14, 567, "Only for --refresh; never called in CI.", size=11.5, color=c["muted"])
    card(
        s,
        lx,
        606,
        lw,
        168,
        "You, in Azure Cloud Shell",
        [
            "terraform apply (runbook part C)",
            "start_stop.py --dry-run (your az login)",
            "orphan_report.py --live",
            "read job output, flip DRY_RUN",
            "terraform destroy at the end",
        ],
        c["green"],
        s.icon_person,
    )

    # ---- right: the subscription
    ax, ay, aw, ah = 360, 124, 800, 650
    s.tinted(ax, ay, aw, ah, c["accent"], k=0.35, dash=True)
    s.text(ax + 16, ay + 22, "Azure subscription · germanywestcentral", size=13, weight=700, color=c["accent"])
    card(
        s,
        380,
        156,
        262,
        112,
        "Azure Policy",
        [
            "require cost tags on resource groups",
            "inherit them to resources (modify)",
            "environment in dev, test, prod",
            "audit auto-shutdown tag (dev/test)",
        ],
        c["purple"],
        icon_shield,
    )
    card(
        s,
        656,
        156,
        236,
        112,
        "Cost Management",
        ["resource group budget (below)", "optional subscription budget", "cost anomaly alert, daily"],
        c["amber"],
        icon_bell,
    )
    card(
        s,
        906,
        156,
        234,
        112,
        "Azure Resource Graph",
        ["resources with auto-shutdown tag", "6 orphaned-resource queries", "read-only, RBAC-filtered"],
        c["text"],
        icon_search,
    )

    rx, ry, rw, rh = 380, 282, 760, 476
    s.rect(rx, ry, rw, rh, fill=c["bg"])
    s.text(rx + 16, ry + 22, "rg-sim-dev-gwc", size=13, weight=700, mono=True)
    s.text(rx + 140, ry + 22, "tags: cost-center, owner, environment", size=11.5, color=c["muted"])

    # packets first, cards on top
    s.packet("M810 400 H730", c["green"], 2.4, r=4)
    s.packet("M1020 318 V270", c["text"], 2.4, begin=1.2, r=3.5)
    s.packet("M560 470 V548", c["accent"], 1.8, r=3.5)
    s.packet("M560 548 V570 H660", c["accent"], 1.8, begin=0.9, r=3.5)
    s.packet("M1010 598 V616", c["amber"], 1.6, r=3.5)

    # runners
    s.rect(400, 318, 330, 156, stroke=c["accent"], sw=1.3)
    s.text(414, 344, "Simulation runners", size=13, weight=700)
    for i in range(2):
        x = 414 + i * 156
        s.rect(x, 356, 146, 104, fill=c["bg"], rx=8)
        icon_vm(s, x + 10, 366, c["accent"], 0.8)
        s.text(x + 38, 382, f"runner-{i + 1}", size=12, weight=700, mono=True)
        s.text(x + 10, 404, "Standard_D4s_v5", size=11, color=c["muted"], mono=True)
        s.text(x + 10, 420, "OS E6 + data P10", size=11, color=c["muted"])
        s.pill(x + 8, 430, 130, 20, "weekdays-19-08", c["amber"], size=10.5, mono=True)

    # automation
    s.rect(750, 318, 370, 156, stroke=c["green"], sw=1.3)
    s.icon_gear(762, 330, c["green"], 0.8)
    s.text(792, 348, "Automation account", size=13, weight=700)
    for i, line in enumerate(
        [
            "runbook start-stop-by-tag, Python 3.10, stdlib only",
            "hourly at :05, DRY_RUN until you switch it off",
            "system-assigned identity, local auth off",
            "custom role on this RG only: read, start,",
            "deallocate/stop (VM, AKS, PostgreSQL)",
        ]
    ):
        s.text(764, 372 + i * 17, line, size=11.5, color=c["muted"])
    s.text(764, 462, "runners: 19:05 deallocate, 08:05 start (Berlin)", size=11.5, color=c["green"], weight=600)
    s.line("M750 400 H734", color=c["green"], sw=1.4)
    s.line("M1020 318 V270", color=c["text"], sw=1.2)
    s.text(1028, 296, "query tagged", size=11, color=c["muted"])
    s.text(1028, 310, "resources", size=11, color=c["muted"])

    # logs
    s.rect(400, 500, 200, 120, stroke=c["accent"], sw=1.3)
    s.text(414, 524, "Data collection rule", size=13, weight=700)
    for i, line in enumerate(["Syslog warning and above", "transform drops systemd,", "cron and health probes"]):
        s.text(414, 548 + i * 17, line, size=11.5, color=c["muted"])
    s.line("M560 476 V498", color=c["accent"], sw=1.3)
    s.text(568, 492, "Azure Monitor Agent", size=11, color=c["muted"])
    s.rect(620, 500, 260, 238, stroke=c["accent"], sw=1.3)
    s.icon_logs(632, 512, c["accent"], 0.8)
    s.text(662, 530, "Log Analytics workspace", size=13, weight=700)
    for i, line in enumerate(
        [
            "daily cap 1 GB, retention 30 days",
            "Syslog, Perf: Analytics plan",
            "AppTraces, ContainerLogV2: Basic",
            "local auth off",
        ]
    ):
        s.text(634, 556 + i * 17, line, size=11.5, color=c["muted"])
    s.line("M600 570 H618", color=c["accent"], sw=1.3)
    s.add(f'<rect x="634" y="636" width="232" height="86" rx="8" fill="{c["bg"]}" stroke="{c["stroke"]}"/>')
    s.text(646, 656, "terraform test asserts", size=11.5, weight=700)
    s.text(646, 674, "cap > 0, no Info/Debug levels,", size=11, color=c["muted"])
    s.text(646, 690, "Basic only on supported tables,", size=11, color=c["muted"])
    s.text(646, 706, "one DCR association per runner", size=11, color=c["muted"])

    # budget -> action group -> email
    s.rect(900, 500, 220, 96, stroke=c["amber"], sw=1.3)
    icon_bell(s, 912, 512, c["amber"], 0.8)
    s.text(942, 530, "Budget, monthly", size=13, weight=700)
    s.text(914, 554, "500 EUR = cost-policy.yaml", size=11.5, color=c["muted"])
    s.text(914, 571, "actual 50/80/100 %, forecast 80/100 %", size=10.5, color=c["muted"])
    s.line("M1010 598 V616", color=c["amber"], sw=1.3)
    s.rect(900, 618, 220, 64, stroke=c["amber"], sw=1.3)
    s.text(914, 642, "Action group", size=13, weight=700)
    s.text(914, 664, "email to the owners", size=11.5, color=c["muted"])
    s.icon_people(1076, 634, c["amber"], 0.9)
    s.text(900, 708, "Anomaly alert emails the same people.", size=11, color=c["muted"])

    # operator arrows (dashed: by hand, not CI)
    s.line("M330 690 C345 690 345 730 378 730", color=c["green"], dash=True, sw=1.3)
    return s.render()


# ---------------------------------------------------------------------------
# d) pipeline
# ---------------------------------------------------------------------------


def pipeline(theme: str) -> str:
    s = Svg(
        1200,
        660,
        theme,
        "CI pipeline: six jobs in parallel and one FinOps gate",
        "Pull requests, pushes to main and manual runs start six jobs in parallel: lint, unit tests, "
        "infrastructure checks, the cost estimate and gate, the cost gate self-test and the orphan report. "
        "The FinOps gate job needs all six and is the required check. Inside the cost job, the base commit's "
        "Terraform is read from git history, both sides are priced from the committed snapshot, and the "
        "difference and policy checks go to the job summary and an artifact.",
    )
    c = s.c
    header(
        s,
        "CI/CD pipeline",
        "Six jobs in parallel, one required check",
        "GitHub Actions on pull_request, push to main and workflow_dispatch. No secrets; permissions: contents: read.",
    )
    cycle = 9.0

    # triggers
    trig = ["pull_request", "push: main", "workflow_dispatch"]
    tx, ty_mid = 236, 247
    for i, t in enumerate(trig):
        yy = 176 + i * 56 + 15
        s.add(
            f'<path d="M210 {yy} C224 {yy} 222 {ty_mid} {tx} {ty_mid}" fill="none" stroke="{c["stroke"]}" '
            f'stroke-width="1.3"/>'
        )
        s.pill(40, 176 + i * 56, 170, 30, t, c["accent"], mono=True, size=12)

    jobs = [
        ("Lint", "ruff, py3.10 runbook, shellcheck, actionlint, repo checks", c["text"]),
        ("Unit tests", "pytest: reader, cost model, gate, start/stop, orphans", c["text"]),
        ("Infrastructure", "fmt, validate, terraform test, TFLint, Checkov", c["text"]),
        ("Cost estimate and gate", "this change vs its base, cost-policy.yaml", c["amber"]),
        ("Cost gate self-test", "6 cases: 3 must pass, 3 must be blocked", c["purple"]),
        ("Orphan report", "Resource Graph sample results to Markdown, CSV", c["green"]),
    ]
    jx, jw, jh, jg = 280, 430, 50, 10
    j0 = 124
    gx, gy, gw, gh = 790, 214, 190, 70
    for i in range(len(jobs)):
        y = j0 + i * (jh + jg) + jh / 2
        path = (
            f"M{tx} {ty_mid} C{tx + 40} {ty_mid} {jx - 40} {y} {jx} {y} H{jx + jw} "
            f"C{jx + jw + 40} {y} {gx - 40} {gy + gh / 2} {gx} {gy + gh / 2}"
        )
        s.add(f'<path d="{path}" fill="none" stroke="{c["stroke"]}" stroke-width="1.3"/>')
        s.packet(path, jobs[i][2] if jobs[i][2] != c["text"] else c["accent"], cycle * 0.6, begin=i * 0.6, r=3.5)
    for i, (name, sub, col) in enumerate(jobs):
        y = j0 + i * (jh + jg)
        s.rect(jx, y, jw, jh, stroke=col if col != c["text"] else None, sw=1.3)
        s.text(jx + 14, y + 21, name, size=13, weight=700)
        s.text(jx + 14, y + 39, sub, size=11.5, color=c["muted"])
    s.rect(gx, gy, gw, gh, stroke=c["green"], sw=1.8)
    s.icon_check(gx + 24, gy + 35, c["green"], r=10)
    s.text(gx + 44, gy + 31, "FinOps gate", size=14, weight=700)
    s.text(gx + 44, gy + 51, "needs all six", size=11.5, color=c["muted"])
    s.pulse(gx + gw - 14, gy + 14, c["green"], dur=2.4, r0=4, r1=12)
    s.line(f"M{gx + gw} {gy + gh / 2} H{gx + gw + 24}", color=c["green"], sw=1.4)
    s.pill(gx + gw + 26, gy + gh / 2 - 15, 150, 30, "required for main", c["green"], size=12)
    for i, line in enumerate(
        [
            "PASS/BLOCKED table and the",
            "monthly estimate in the job",
            "summary; reports-* artifacts",
            "kept 14 to 30 days",
        ]
    ):
        s.text(gx, gy + gh + 30 + i * 17, line, size=11.5, color=c["muted"])

    # inside the cost job
    by = 500
    s.rect(40, by - 10, 1120, 150, fill=c["bg"], dash=True)
    s.text(56, by + 14, "Inside “Cost estimate and gate”", size=13.5, weight=700, color=c["amber"])
    s.text(
        330,
        by + 14,
        "same commands on a laptop: bash scripts/cost-gate.sh <base-sha>",
        size=12,
        color=c["muted"],
        mono=True,
    )
    steps = [
        ("checkout", "fetch-depth: 0"),
        ("base infra/", "git archive <base>; none = 0"),
        ("read Terraform", "python-hcl2, modules, count"),
        ("price", "snapshot 2026-12-05, EUR"),
        ("diff + policy", "budget, increase, tags"),
        ("report", "job summary, artifact, exit"),
    ]
    sw_, sg = 172, 18
    xs = [56 + i * (sw_ + sg) for i in range(len(steps))]
    flow = f"M{xs[0] + 20} {by + 98} H{xs[-1] + sw_ - 20}"
    for i, (t, sub) in enumerate(steps):
        x = xs[i]
        s.rect(x, by + 34, sw_, 76, stroke=c["amber"] if i in (1, 4) else None, sw=1.3)
        s.text(x + 12, by + 60, f"{i + 1}. {t}", size=12.5, weight=700)
        s.text(x + 12, by + 82, sub, size=11, color=c["muted"])
        s.glow(x - 3, by + 31, sw_ + 6, 82, c["amber"], cycle, i / len(steps), (i + 1) / len(steps))
        if i < len(steps) - 1:
            s.line(f"M{x + sw_ + 2} {by + 72} H{x + sw_ + sg - 2}", sw=1.2)
    s.packet(flow, c["amber"], cycle, r=4)
    return s.render()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    builders = {
        "current-state": current_state,
        "solution": solution,
        "architecture": architecture,
        "pipeline": pipeline,
    }
    for name, fn in builders.items():
        for theme in THEMES:
            path = OUT / f"{name}-{theme}.svg"
            path.write_text(fn(theme), encoding="utf-8")
            print(f"wrote {path.relative_to(OUT.parent.parent)} ({path.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
