"""ISC vector primitives and millimetre-coordinate RelIC schematics."""

from math import hypot

import matplotlib.pyplot as plt
from matplotlib.patches import ArrowStyle, Circle, FancyArrowPatch, FancyBboxPatch, PathPatch, Polygon, Rectangle
from matplotlib.path import Path

INK, MUTED, BORDER, HEADER = "#334155", "#64748B", "#CBD5E1", "#1E293B"
BLUE, PURP, BERRY, TEAL = "#2563EB", "#7C3AED", "#E11D48", "#059669"
GOLD, ORANGE, LILAC, ICE = "#FDE68A", "#FCD34D", "#DDD6FE", "#BFDBFE"
LEAF, PAPER, SHELL = "#A7F3D0", "#FFFFFF", "#F8FAFC"
WARM, COOL, VIOLET, GREEN, ROSE = "#FFFBEB", "#EFF6FF", "#F5F3FF", "#ECFDF5", "#FFF1F2"
AMBER, GLOW, DARK_GREEN = "#D97706", "#10B981", "#047857"
SANS, SERIF, MONO = "Segoe UI", "Times New Roman", "Consolas"
NEQ = r"v_{\mathrm{neq}}"


def sheet(height):
    return plt.figure(figsize=(182 / 25.4, height / 25.4))


def drawing(height):
    fig = sheet(height)
    ax = fig.add_axes([0, 0, 1, 1], xlim=(0, 182), ylim=(height, 0), aspect="equal")
    ax.set_axis_off()
    return fig, ax


def txt(ax, x, y, label, fs=6.6, c=INK, ha="center", bold=False, **kwargs):
    return ax.text(x, y, label, fontsize=fs, va="center", ha=ha, color=c,
                   fontweight="bold" if bold else "normal", zorder=9, **kwargs)


def rounded(ax, x, y, w, h, fc, *, radius=2, ec="none", lw=.55, z=2, shadow=False):
    style = f"round,pad=0,rounding_size={radius}"
    if shadow:
        ax.add_patch(FancyBboxPatch((x + .55, y + .55), w, h, boxstyle=style,
                                    fc="#0F172A", ec="none", alpha=.07, zorder=z - .1))
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=style, fc=fc, ec=ec, lw=lw, zorder=z))


def pill_style(face=GREEN, edge="none"):
    return dict(boxstyle="round,pad=.30,rounding_size=.65", fc=face, ec=edge, lw=.5)


def dart(x, y, ux, uy, length, half):
    return [(x, y), (x - ux * length - uy * half, y - uy * length + ux * half),
            (x - ux * length * .64, y - uy * length * .64),
            (x - ux * length + uy * half, y - uy * length - ux * half)]


class Stealth(ArrowStyle.CurveFilledB):
    """Notched arrowheads aligned with the end tangents of the Bézier shaft."""

    def __init__(self, both=False):
        if both:
            self.arrow = "<|-|>"
        super().__init__(head_length=.54, head_width=.22)

    def _get_arrow_wedge(self, x0, y0, x1, y1, head_dist, cos_t, sin_t, linewidth):
        distance = hypot(x1 - x0, y1 - y0)
        ux, uy = (x1 - x0) / distance, (y1 - y0) / distance
        length = min(head_dist * cos_t, distance * .9)
        vertices = dart(x1, y1, ux, uy, length, head_dist * sin_t)
        return vertices, [Path.MOVETO, *([Path.LINETO] * 3)], -.66 * length * ux, -.66 * length * uy


def box(ax, x, y, w, h, fc, ec=INK, lw=.63, z=2):
    ax.add_patch(Rectangle((x, y), w, h, fc=fc, ec=ec, lw=lw, zorder=z))


def ln(ax, *points, c=INK, lw=.68, dash=False, z=5, gid=None):
    ax.plot(*zip(*points), c=c, lw=lw, ls=(0, (2.4, 1.5)) if dash else "-",
            solid_capstyle="butt", solid_joinstyle="round", zorder=z, gid=gid)


def net(ax, *points, c=BLUE, lw=.91, head=True, dash=False, z=5):
    if head:
        x, y = points[-1]
        dx, dy = x - points[-2][0], y - points[-2][1]
        distance = hypot(dx, dy)
        ux, uy = dx / distance, dy / distance
        length = min(1.48, distance * .84)
        half = length * .34
        points = (*points[:-1], (x - ux * length * .65, y - uy * length * .65))
        ax.add_patch(Polygon(dart(x, y, ux, uy, length, half), fc=c, ec="none", zorder=z + .1))
    ln(ax, *points, c=c, lw=lw, dash=dash, z=z)


def dot(ax, x, y, c=BLUE, r=.42):
    ax.add_patch(Circle((x, y), r, fc=c, ec="none", zorder=7))


def node(ax, x, y, r, label, fc=PAPER, fs=6.6, ec=INK):
    ax.add_patch(Circle((x, y), r, fc=fc, ec=ec, lw=.72, zorder=4))
    if label:
        txt(ax, x, y, label, fs, ec)


def unit(ax, x, y, w, h, label, fc=PAPER, fs=6.0, bold=False, ff=False):
    box(ax, x, y, w, h, fc, z=4)
    if ff:
        ln(ax, (x, y + h - 2.2), (x + 1, y + h - 1.35), (x, y + h - .5), lw=.53, z=6)
    if label:
        txt(ax, x + w / 2 + (.35 if ff else 0), y + h / 2, label, fs, bold=bold)


def mux(ax, x, y, w, h, top="1", bottom="0", fc=ORANGE):
    ax.add_patch(Polygon([(x, y), (x + w, y + 1.35), (x + w, y + h - 1.35), (x, y + h)],
                         fc=fc, ec=INK, lw=.73, zorder=4))
    if top:
        txt(ax, x + w * .44, y + h * .29, top, 5.8, family=MONO)
    if bottom:
        txt(ax, x + w * .44, y + h * .72, bottom, 5.8, family=MONO)


def gate_path(ax, x, y, w, h, vertices, codes, fc):
    points = [(x + w * u, y + h * v) for u, v in vertices]
    ax.add_patch(PathPatch(Path(points, codes), fc=fc, ec=INK, lw=.72, zorder=4))


def or_gate(ax, x, y, w, h, fc=GOLD, *, xor=False, inverted=False):
    vertices = [(0, 0), (.36, 0), (.82, .12), (1, .5), (.80, .88), (.36, 1), (0, 1),
                (.24, .69), (.24, .31), (0, 0)]
    gate_path(ax, x, y, w, h, vertices, [Path.MOVETO] + [Path.CURVE4] * 9, fc)
    if xor:
        gate_path(ax, x, y, w, h, [(-.20, 0), (.04, .31), (.04, .69), (-.20, 1)],
                  [Path.MOVETO] + [Path.CURVE4] * 3, "none")
    if inverted:
        node(ax, x + w + .66, y + h / 2, .66, "", PAPER)
    return x + w + (1.32 if inverted else 0)


def xor_gate(ax, x, y, w, h):
    return or_gate(ax, x, y, w, h, xor=True)


def xnor_gate(ax, x, y, w, h):
    return or_gate(ax, x, y, w, h, LILAC, xor=True, inverted=True)


def and_gate(ax, x, y, w, h, fc=ICE):
    vertices = [(0, 0), (.46, 0), (.76, 0), (1, .19), (1, .50),
                (1, .81), (.76, 1), (.46, 1), (0, 1), (0, 0)]
    codes = [Path.MOVETO, Path.LINETO] + [Path.CURVE4] * 6 + [Path.LINETO, Path.CLOSEPOLY]
    gate_path(ax, x, y, w, h, vertices, codes, fc)
    return x + w


ALABASTER, AQUA, ROYAL, PLUM = "#FAFBFC", "#0E7490", "#3730A3", "#6D28D9"
CORAL, LIGHT_CORAL = "#BE375C", "#FFF1F4"


def arc(ax, start, end, color, rad=.15, *, width=1.12, scale=11, dash=False, z=6):
    ax.add_patch(FancyArrowPatch(start, end, arrowstyle=Stealth(),
                                connectionstyle=f"arc3,rad={rad}", mutation_scale=scale,
                                shrinkA=0, shrinkB=0, lw=width, color=color,
                                linestyle=(0, (3, 2.2)) if dash else "-",
                                joinstyle="round", capstyle="round", zorder=z))


def route(ax, points, color, *, width=1.5, scale=11, z=6):
    """Draw a connected cubic Bézier route with a terminal arrowhead."""
    codes = [Path.MOVETO, *([Path.CURVE4] * (len(points) - 1))]
    ax.add_patch(FancyArrowPatch(path=Path(points, codes), arrowstyle=Stealth(),
                                mutation_scale=scale, lw=width, color=color,
                                capstyle="round", joinstyle="round", zorder=z))


def label(ax, x, y, text, color=MUTED, *, fs=8.7, **kwargs):
    return txt(ax, x, y, text, fs, color, family=SERIF, style="italic", **kwargs)


def tag(ax, x, y, text, fc, color=PAPER, *, fs=7.6):
    return txt(ax, x, y, text, fs, color, bold=True, family=[MONO, "Segoe UI Symbol"], bbox=pill_style(fc))


def card(ax, x, w, name, accent, subtitle):
    rounded(ax, x + .7, 34.5, w, 79, "#CBD5E1", radius=4, z=1)
    rounded(ax, x + .25, 33.7, w, 79, "#E2E8F0", radius=4, z=1.1)
    rounded(ax, x, 33, w, 79, PAPER, radius=4, ec="#DCE4EE", z=2)
    rounded(ax, x, 33, w, 13.7, accent, radius=4, z=3)
    tx = x + 3.2
    txt(ax, tx, 37.7, name, 12.2, PAPER, bold=True, ha="left")
    txt(ax, tx, 42.3, subtitle, 9.9, "#FFFFFFE8", ha="left")


def compartment(ax, x, y, w, h, fill):
    rounded(ax, x, y, w, h, fill, radius=2.6, ec="#DCE5EE", lw=.55, z=3)


def cone(ax, x, y, w, h, color, fill, hatch):
    polygon = [(x, y), (x + w * .70, y + .18 * h), (x + w, y + .5 * h),
               (x + w * .70, y + .82 * h), (x, y + h)]
    ax.add_patch(Polygon(polygon, fc=fill, ec=color, lw=.8, zorder=4))
    ax.add_patch(Polygon(polygon, fc="none", ec=color, lw=0, hatch=hatch, alpha=.40, zorder=4.1))


def wave(ax, x, y, width, height, bits, color, lw=1.25):
    times = [x + i * width / len(bits) for i in range(len(bits) + 1)]
    points = [(t, y - height * b) for i, b in enumerate(bits) for t in times[i:i + 2]]
    ln(ax, *points, c=color, lw=lw, z=6)


def bottleneck_icon(ax, x, y, kind):
    if kind == "skew":
        for start, end, rad in [((x - 2.9, y - 2.1), (x + 3, y + 2.1), -.12),
                                ((x - 2.9, y + 2.1), (x + 3, y - 2.1), .12)]:
            arc(ax, start, end, CORAL, rad, width=.95, scale=7.2)
    elif kind == "cone":
        for dy in (-2.5, 0, 2.5):
            for ex, ey in [(x, y - 1.22), (x, y + 1.22)]:
                ln(ax, (x - 3, y + dy), (ex, ey), c=CORAL, lw=.55)
            dot(ax, x - 3, y + dy, CORAL, .47)
        for dy in (-1.22, 1.22):
            ln(ax, (x, y + dy), (x + 3, y), c=CORAL, lw=.55)
            dot(ax, x, y + dy, CORAL, .55)
        dot(ax, x + 3, y, CORAL, .64)
    else:
        route(ax, [(x - 3, y + 1), (x - 3, y - 4), (x + 3.6, y - 4), (x + 3, y),
                   (x + 2, y + 3.5), (x - 2.7, y + 2.8), (x - .2, y - .7)], CORAL, width=.95, scale=7)


def overview_miter(ax):
    txt(ax, 11.0, 52.5, "Public", 9, BLUE, ha="left", bold=True)
    ln(ax, (13.6, 55), (13.6, 91.7), c=BLUE, lw=1.35)
    for i, y, color in [(1, 59, BERRY), (2, 86, AMBER)]:
        compartment(ax, 17, y, 23.8, 17.6, COOL if i == 1 else WARM)
        txt(ax, 19.1, y + 2.7, f"Copy {i}", 9.1, HEADER, ha="left", bold=True)
        dot(ax, 13.6, y + 5.7, BLUE, .55)
        net(ax, (13.6, y + 5.7), (21.65, y + 5.7), (21.65, y + 8), c=BLUE, lw=.95)
        txt(ax, 8.8, y + 10.0, rf"$\mathrm{{Secret}}_{i}$", 8.5, color)
        route(ax, [(8.2, y + 12), (10, y + 9.9), (10.4, y + 15), (13, y + 13.7),
                   (15, y + 12.1), (17, y + 14.6), (19.1, y + 13.8)], color, width=1.15, scale=8)
        for j in range(3):
            yy = y + 7.8 + 2.65 * j
            unit(ax, 19.3, yy, 4.8, 2.57, "", PAPER, ff=True)
            ln(ax, (24.1, yy + 1.3), (26.3, yy + 1.3), c=INK)
        cone(ax, 26.3, y + 7, 11.9, 10, BLUE if i == 1 else AMBER, PAPER, "///")
        ln(ax, (38.2, y + 12), (43.4, y + 12), (43.4, 79.65 if i == 1 else 82.65),
           (45.45, 79.65 if i == 1 else 82.65), c=BLUE, lw=1.02)
    end = xor_gate(ax, 45.3, 77.8, 5.65, 6.7)
    txt(ax, 48.75, 81.15, r"$\ne$", 10.1, HEADER)
    node(ax, 48.2, 61.9, 2.8, "", GREEN, ec=TEAL)
    txt(ax, 48.2, 61.9, "A", 8.4, DARK_GREEN, bold=True, family=MONO)
    label(ax, 48.1, 56.8, "Assume", DARK_GREEN, fs=8.0)
    net(ax, (48.2, 64.7), (48.2, 77.7), c=TEAL, lw=.8, dash=True)
    arc(ax, (end, 81.15), (50.8, 92.2), CORAL, -.43, scale=8.3)
    dot(ax, 47.2, 95.3, "#FDA4AF", 4.65)
    dot(ax, 47.2, 95.3, BERRY, 3.55)
    txt(ax, 47.2, 95.3, "Bad", 8, PAPER, bold=True)
    label(ax, 28.35, 107.85, r"Original miter $\mathcal{M}$", HEADER, fs=9.6)


def overview_observers(ax, trace_count):
    compartment(ax, 63, 49.3, 45, 25.7, "#EDFAFA")
    txt(ax, 85.5, 52.15, f"{trace_count}-way parallel trace bank", 9.55, AQUA, bold=True)
    pattern = (0, 1, 1, 0, 1, 0, 0)
    x, w = 78.5, 24.8
    for col in (1, 3, 4, 5):
        rounded(ax, x + w * col / len(pattern) - .57, 54.5, 1.14, 15.7, "#CEEFE9", radius=.45, z=4)
    for i, (name, bits, color) in enumerate([
        ("copy1", pattern, AQUA), ("copy2 EQ", pattern, TEAL),
        ("copy1", pattern, AQUA), ("copy2 COMPL", tuple(1 - v for v in pattern), PURP),
    ]):
        y = 57.7 + i * 4.05
        txt(ax, 65.1, y - .75, name, 7.2, color, ha="left", family=MONO)
        wave(ax, x, y, w, 1.75, bits, color, 1.08)
    label(ax, 85.5, 72.55, "Trace-guided EQ / COMPL / NZ", AQUA, fs=8.8)
    arc(ax, (85.5, 75), (85.5, 78.1), AQUA, .15, scale=7)
    compartment(ax, 63, 78.2, 45, 30.3, "#F8FAFC")
    txt(ax, 85.5, 81.15, "Zero-fanout observer taps", 9.6, AQUA, bold=True)
    ln(ax, (77.9, 84.5), (77.9, 104.8), c=CORAL, dash=True, lw=.85, z=4)
    for x0, y0, name, color in [(64.8, 86.6, "$a$", BLUE), (64.8, 95.1, "$b$", PURP)]:
        unit(ax, x0, y0, 5.2, 4.9, name, ICE, 8, ff=True)
        ln(ax, (x0 + 5.2, y0 + 2.45), (72.4 if color == BLUE else 75.0, y0 + 2.45), c=color)
    ln(ax, (72.4, 87.1), (72.4, 100.7), c=BLUE)
    ln(ax, (75, 89.2), (75, 102.8), c=PURP)
    for i, (gate, name, obs, fill) in enumerate([
        (xor_gate, "XOR", r"$v_{\mathrm{neq}}$", GOLD),
        (xnor_gate, "XNOR", r"$v_{\mathrm{nc}}$", LILAC),
        (or_gate, "OR", r"$v_{\mathrm{nz}}$", LEAF),
    ]):
        y = 88.1 + i * 6.8
        source_buses = [(72.4, -1.0, BLUE), (75, 1.1, PURP)] if i < 2 else [
            (75, -1.0, PURP), (75, 1.1, PURP)]
        for bx, dy, color in source_buses:
            dot(ax, bx, y + dy, color, .37)
            ln(ax, (bx, y + dy), (81.65, y + dy), c=color, lw=.72)
        end = gate(ax, 81.2, y - 2.2, 4.9, 4.4)
        ln(ax, (end, y), (90.5, y), c=AQUA, lw=1)
        unit(ax, 90.5, y - 2.05, 8.1, 4.1, obs, fill, 8.5, ff=True)
        ln(ax, (98.6, y), (100.1, y), c=INK, lw=.65)
        node(ax, 100.45, y, .34, "", PAPER)
        txt(ax, 104.0, y, name, 6.7, AQUA, family=MONO)
    txt(ax, 77.9, 106.53, "0-fanout isolation", 7.35, CORAL, bold=True)


def overview_mux(ax):
    compartment(ax, 120, 49.3, 40, 59.2, "#F2F4FF")
    txt(ax, 140, 53.1, "Enable-controlled datapath", 9.35, ROYAL, bold=True)
    label(ax, 139.6, 58.4, "Write path", DARK_GREEN, fs=9.7)
    route(ax, [(136.15, 78.35), (128.7, 61.6), (133, 61.3), (141, 62.3),
               (148, 63.3), (154, 67.3), (154, 75.75)], TEAL, width=1.65, scale=8.5)
    dot(ax, 136.15, 78.35, TEAL, .53)
    cone(ax, 122.8, 70.5, 13.3, 15.7, ROYAL, ICE, "////")
    txt(ax, 127.65, 78.35, r"$f_1,f_2$", 10.1, ROYAL,
        bbox=dict(boxstyle="round,pad=.10", fc=PAPER, ec="none"))
    mux(ax, 140.9, 73.7, 6.4, 10.1, "", "", GOLD)
    txt(ax, 143.6, 78.75, "MUX", 7.3, HEADER, family=MONO, bold=True)
    txt(ax, 144.3, 69.95, r"$e_1,e_2$", 8.8, ROYAL)
    net(ax, (144.3, 71.35), (144.3, 74.2), c=ROYAL)
    net(ax, (136.1, 78.35), (141.0, 76.2), c=BLUE, lw=1)
    net(ax, (147.3, 78.75), (151.1, 78.75), c=ROYAL)
    unit(ax, 151.1, 75.75, 5.6, 6, "$q$", PAPER, 9.9, ff=True)
    dot(ax, 157.8, 78.75, ROYAL, .53)
    ln(ax, (156.7, 78.75), (158.1, 78.75), c=ROYAL, lw=1.05)
    route(ax, [(158.1, 78.75), (160, 95), (136.8, 95), (137.9, 83.3),
               (138.4, 82.1), (139.3, 81.8), (140.9, 81.8)], ROYAL, width=1.42)
    label(ax, 140.0, 92.72, "Hold path", ROYAL, fs=9.6)
    arc(ax, (130.2, 99.55), (136.0, 99.55), BLUE, -.12, scale=7.5)
    for x, y in [(137.4, 98.4), (138.15, 99.0), (138.9, 99.6)]:
        rounded(ax, x, y, 5.0, 1.65, ICE, ec=BLUE, radius=.36, z=6)
    txt(ax, 151.75, 99.7, "Bridge", 8.45, ROYAL, bold=True)
    label(ax, 140, 105.0, "Unit-propagation clauses", ROYAL, fs=9.3)


def sat_prism(ax, x, y):
    w, h, d = 9.7, 8.6, 2.25
    for face, color in [
        ([(x, y), (x + d, y - d), (x + w + d, y - d), (x + w, y)], "#DBEAFE"),
        ([(x + w, y), (x + w + d, y - d), (x + w + d, y + h - d), (x + w, y + h)], "#6099E9"),
        ([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], "#93C5FD"),
    ]:
        ax.add_patch(Polygon(face, fc=color, ec=ROYAL, lw=.66, zorder=5))
    txt(ax, x + w / 2, y + h / 2, "SAT", 10.0, ROYAL, bold=True, family=MONO)


def overview_core(ax):
    compartment(ax, 172, 49.3, 26.6, 25, "#F1F4FF")
    compartment(ax, 201.1, 49.3, 29.9, 25, "#F5F0FF")
    compartment(ax, 172, 78.1, 59, 30.4, "#F7F4FF")
    txt(ax, 183.0, 52.1, "OSRI Dual-Clause", 8.25, ROYAL, bold=True)
    txt(ax, 213.3, 52.1, "Witness-Pruned", 8.15, PLUM, bold=True)
    sat_prism(ax, 184, 60.8)
    for y, formula in [(61.8, "$c$"), (67.4, r"$\sigma(c)$")]:
        txt(ax, 175.8, y, formula, 9.2, ROYAL, ha="left")
        arc(ax, (181.3, y), (184, y + .55), BLUE, -.29, width=.82, scale=7.6)
    arc(ax, (195.9, 64.8), (201.1, 64.8), PLUM, -.18, scale=8.4)
    pts = {"123": (215.3, 56.15), "12": (206.7, 61.9), "13": (215.3, 61.9), "23": (224, 61.9),
           "1": (206.7, 68.15), "2": (215.3, 68.15), "3": (224, 68.15)}
    for s, (x, y) in pts.items():
        for t, (xx, yy) in pts.items():
            if len(s) == len(t) + 1 and set(t) <= set(s):
                length = hypot(xx - x, yy - y)
                dx, dy = (xx - x) / length, (yy - y) / length
                start_r = 1.91 if s == "123" else 1.66
                ln(ax, (x + start_r * dx, y + start_r * dy), (xx - 1.66 * dx, yy - 1.66 * dy),
                   c=CORAL if t in ("12", "1") else PLUM, lw=.64,
                   dash=t in ("12", "1"), z=4.1)
    for name, (x, y) in pts.items():
        if name == "23":
            dot(ax, x, y, "#B4F3D4", 2.95)
        if name == "12":
            for dy in (-1.13, 1.13):
                ln(ax, (x - 1.13, y + dy), (x + 1.13, y - dy), c=BERRY, lw=1.22)
        else:
            node(ax, x, y, 1.90 if name == "123" else 1.64, name, LEAF if name == "23" else PAPER,
                 6.45 if name == "123" else 6.7, ec=DARK_GREEN if name == "23" else ROYAL)
    label(ax, 208.0, 71.45, "Hasse lattice", PLUM, fs=7.65)
    label(ax, 223.0, 71.45, "Candidate 23", DARK_GREEN, fs=7.7)
    arc(ax, (220.5, 74.3), (220.5, 78.1), PLUM, -.30, scale=8.5)
    arc(ax, (182.4, 78.1), (182.4, 74.3), PLUM, -.30, scale=8.5)
    txt(ax, 192.4, 81.65, "Frame chain + guarded Word-GFP", 8.95, PLUM, bold=True)
    xs, y = [175, 185.6, 196.2, 206.8, 217.4], 91.5
    for i, (x, f) in enumerate(zip(xs, [r"$F_0$", r"$F_1$", r"$\cdots$", r"$F_{k-1}$", r"$F_k$"])):
        for offset in (1.05, .53, 0):
            rounded(ax, x + offset, y + offset, 6.7, 4.7, PAPER if offset == 0 else VIOLET,
                    ec=LILAC, radius=.55, z=4.4 - offset)
        txt(ax, x + 3.35, y + 2.37, f, 8.2 if i == 3 else 9.0, PLUM)
        if i < 4:
            net(ax, (x + 7.5, y + 2.35), (xs[i + 1], y + 2.35), c=PLUM, lw=.78)
    arc(ax, (220.75, y), (199.55, y), CORAL, .112, dash=True, width=.95, scale=8)
    label(ax, 218.6, 88.05, "loop", CORAL, fs=7.6)
    arc(ax, (178.35, y), (198.4, y), TEAL, -.29, width=1.6, scale=9.1)
    label(ax, 190.6, 85.05, "Guarded word induction", DARK_GREEN, fs=8.65)
    route(ax, [(222.4, 97.3), (229, 101.0), (222, 105.5), (216.7, 104.2),
               (214.2, 103.8), (211, 101.5), (210.15, 97.25)], AMBER, width=1.2, scale=8.4)
    label(ax, 198.5, 103.08, "CTCI blocker", "#9A5808", fs=9.5)


def overview_certification(ax, evidence):
    compartment(ax, 243, 49.3, 45, 25, GREEN)
    compartment(ax, 243, 78.1, 45, 30.5, "#FFFAEF")
    txt(ax, 246, 52.75, "UNSAT candidate", 10.7, DARK_GREEN, bold=True, ha="left")
    txt(ax, 246, 81.55, "SAT witness", 10.7, "#995407", bold=True, ha="left")
    txt(ax, 245.6, 60.0, "$J$", 12, DARK_GREEN)
    arc(ax, (247.6, 60.0), (251.0, 60.0), TEAL, -.18, scale=7.0)
    rounded(ax, 251.1, 57.05, 21.45, 5.9, PAPER, ec=LEAF, radius=1, z=4)
    txt(ax, 261.8, 60.0, "ref_abc inv_check", 7.8, DARK_GREEN, family=MONO)
    arc(ax, (272.55, 60.0), (275.1, 60.0), TEAL, -.19, scale=7)
    tag(ax, 281.0, 60.0, "PASS ✓", DARK_GREEN, fs=8.8)
    a, b, c, d = evidence["certificates"]
    label(ax, 265.5, 65.7, rf"Check $J$ on folded $\mathcal{{M}}^+$", DARK_GREEN, fs=8.75)
    direct_checks = f"{a}/{b} author + {c}/{d} custom safe"
    txt(ax, 265.5, 69.05, direct_checks, 8.15, DARK_GREEN, bold=True)
    label(ax, 265.5, 72.05, "FP_MUL mapped check open", "#932240", fs=8.05)
    rounded(ax, 277.65, 84.6, 4.6, 9.6, "#FDE6B8", radius=.65, z=4)
    for i, bits in enumerate(((0, 1, 0, 1, 1, 1, 1), (0, 1, 0, 1, 1, 0, 0)), 1):
        y = 88.45 + (i - 1) * 5.25
        txt(ax, 250.7, y - .8, rf"$\mathrm{{Out}}_{i}$", 8.2, AMBER)
        wave(ax, 256.4, y, 30.0, 2.7, bits, DARK_GREEN if i == 1 else BERRY)
    label(ax, 280.0, 96.15, r"$F$", "#995407", fs=9.1)
    label(ax, 264.1, 96.3, r"$\mathrm{Out}_1\ne\mathrm{Out}_2$", "#995407", fs=8.4)
    txt(ax, 245.9, 101.4, "ref_abc read_cex", 7.9, "#995407", family=MONO, ha="left")
    arc(ax, (266.9, 101.4), (270.0, 101.4), AMBER, .20, scale=7.5)
    passed, total = evidence["replays"]
    tag(ax, 279.1, 101.4, f"{passed}/{total} PASS ✓", "#A0570B", fs=8.6)


def relic_architecture(evidence):
    fig = plt.figure(figsize=(14.8, 6.9), facecolor=ALABASTER)
    ax = fig.add_axes([0, 0, 1, 1], xlim=(0, 296), ylim=(138, 0))
    ax.set_axis_off()
    for x in range(6, 296, 8):
        ln(ax, (x, 4), (x, 124), c="#EFF3F7", lw=.42, z=.2, gid="paper-grid")
    for y in range(5, 125, 8):
        ln(ax, (4, y), (292, y), c="#EFF3F7", lw=.42, z=.2, gid="paper-grid")

    txt(ax, 6.5, 13.2, "RelIC", 25, HEADER, bold=True, ha="left")
    label(ax, 7.0, 21.3, "Relational-Congruent IC3", HEADER, fs=12.8, ha="left")
    for center, w, kind, name, detail, timing in evidence["bottlenecks"]:
        rounded(ax, center - w / 2 + .5, 7.8, w, 17, "#F3DFE6", radius=3.1, z=1)
        rounded(ax, center - w / 2, 7.05, w, 17, LIGHT_CORAL, radius=3.1, ec="#EBC4D1", z=2)
        icon_x = center - w / 2 + 6
        ax.add_patch(Circle((icon_x, 15.55), 4.35, fc="#FBE0E7", ec="none", zorder=4))
        bottleneck_icon(ax, icon_x, 15.55, kind)
        txt(ax, icon_x + 5.5, 11.5, name, 10.45, "#932240", bold=True, ha="left")
        label(ax, icon_x + 5.5, 15.75, detail, "#703B52", fs=8.25, ha="left")
        txt(ax, icon_x + 5.5, 20.0, timing, 7.95, CORAL, ha="left", family=MONO, bold=True)
        arc(ax, (center, 24.05), (center, 33.0), CORAL, 0, dash=True, width=1.1, scale=8.7)

    card(ax, 5, 49, "Input hardware", HEADER, r"2-copy security miter $\mathcal{M}$")
    card(ax, 60, 51, "Pure-AIGER", AQUA, "Observer synthesis")
    card(ax, 117, 46, "Cofactor-Split", ROYAL, "Mux-ACCC")
    card(ax, 169, 65, "Co-Inductive RelIC Core", PLUM, "Relational proof search")
    card(ax, 240, 51, "External Certification", DARK_GREEN, "Reference ABC")
    overview_miter(ax)
    overview_observers(ax, evidence["trace_count"])
    overview_mux(ax)
    overview_core(ax)
    overview_certification(ax, evidence)

    for x, y, end_y, caption, color in [(54, 76.5, 77.7, r"$\mathcal{M}$", BLUE),
                                        (111, 76.0, 76.85, r"$\mathcal{M}^+$", AQUA),
                                        (163, 98.7, 98.9, "Bridge", BLUE),
                                        (234, 76.05, 76.55, "$J$ / CEX", PLUM)]:
        arc(ax, (x, y), (x + 6, end_y), color, .24, width=1.65, scale=8.9)
        label(ax, x + 3, min(y, end_y) - 3.7, caption, color, fs=7.5,
              bbox=pill_style(ALABASTER))
    for y, c in [(60, TEAL), (88.45, AMBER)]:
        arc(ax, (240.15, 76.55), (243, y), c, .16 if y < 76 else -.16, width=.86, scale=7.3, z=4)
    ln(ax, (29.5, 112), (29.5, 119.5), (259.5, 119.5), (259.5, 109.2),
       c="#385577", dash=True, lw=1.15)
    label(ax, 147, 116.3,
          r"$\mathcal{M}^+\leftrightarrow\mathcal{M}$: zero-fanout bisimulation under checked binding"
          "   ·   Exact CEX replay uses the recorded input", HEADER, fs=10.1)

    rounded(ax, 5, 125.0, 286, 9.4, "#EAF0F6", radius=2.5, z=3)
    for i, (value, note) in enumerate(evidence["metrics"]):
        x = 41 + i * 71.5
        if i:
            ln(ax, (x - 37, 126.75), (x - 37, 132.65), c="#B8C8DA", lw=.62)
        txt(ax, x, 128.25, value, 12.2, DARK_GREEN, bold=True)
        label(ax, x, 132.1, note, HEADER, fs=9.7)
    return fig

# Fig. 1 (paper_figures/fig01_relic_architecture_overview.pdf) supplies the panel
# hierarchy, circuit glyphs, routed stage links, and footer. Fig. 2 opens up those
# stages to show the guarded paths and the checked proof obligations.
def mechanism_panel(ax, x, w, title, accent):
    rounded(ax, x + .65, 4.8, w, 132.0, "#D6DFEB", radius=3, z=.9)
    rounded(ax, x + .25, 4.25, w, 132.0, "#E7EDF5", radius=3, z=1)
    rounded(ax, x, 3.6, w, 132.0, PAPER, ec="#DCE4EE", radius=3, z=1.1)
    rounded(ax, x, 3.6, w, 12.4, accent, radius=3, z=3)
    txt(ax, x + 4.25, 9.8, title, 22, PAPER, ha="left", bold=True)


def observer_bank(ax, y, word, left, right):
    """Route both next-state buses through bitwise XOR, OR reduction and a D-FF."""
    teal = "#087F83"
    rounded(ax, 45.0, y - 3.05, 57.0, 6.1, "#ECFAFA", ec="#C6E8E8", radius=1.35, z=3)
    # The far bus returns across the top of the observer enclosure.
    ln(ax, (left, y + 1), (55.7, y + 1), c=teal, lw=1.32)
    ln(ax, (right, y), (103.8, y), (103.8, y - 2.65), (51.3, y - 2.65),
       (51.3, y - .9), (55.7, y - .9), c=teal, lw=1.32)
    dot(ax, left, y + 1, teal, .55)
    dot(ax, right, y, teal, .55)
    end = or_gate(ax, 56, y - 2.0, 6.0, 4.0, "#C0F0EE", xor=True)
    ln(ax, (end, y), (66.0, y), c=teal, lw=1.2)
    end = or_gate(ax, 66.0, y - 2.0, 6.1, 4.0, "#B1E8E5")
    net(ax, (end, y), (76.8, y), c=teal, lw=1.25)
    rounded(ax, 76.8, y - 2.08, 23.6, 4.16, "#D4F4F0", ec=teal, radius=.55, z=5)
    ln(ax, (76.8, y + .45), (77.9, y + 1.13), (76.8, y + 1.8), c=teal, lw=.85)
    txt(ax, 89, y, rf"${NEQ}({word})$", 14.4, "#095D61")


def datapath_copies(ax):
    compartment(ax, 7.5, 18.5, 133, 60, "#F4F7FC")
    txt(ax, 11, 22.6, "Enable-controlled MUX datapath", 16.2, ROYAL, ha="left", bold=True)
    txt(ax, 137.0, 22.6, "FP_MUL", 14.5, ROYAL, ha="right", family=MONO, bold=True)
    txt(ax, 73.5, 28.45, "Passive observers · XOR → OR", 15.3, "#095D61", bold=True)
    for i, cx, sense, color, fill, hatch in [
        (1, 24.5, 1, BLUE, COOL, "///"),
        (2, 122.5, -1, PLUM, VIOLET, "\\\\\\"),
    ]:
        rounded(ax, cx - 14.8, 26, 29.6, 50.8, fill, ec="#DDE6F1", radius=2.3, z=3)
        txt(ax, cx, 28.85, f"Copy {i}", 15.2, color, bold=True)
        xa, xb = cx + 6.6 * sense, cx - 6.6 * sense
        for x, word in ((xa, "a"), (xb, "b")):
            txt(ax, x, 33.05, rf"${word}_{{m{i}}}$", 15.6, color)
            ln(ax, (x, 35.45), (x, 46.45), c=color, lw=1.65)
            ln(ax, (x - .83, 40.88), (x + .83, 42.12), c=color, lw=1.05)
        txt(ax, cx, 41.3, "24", 13.6, color, family=MONO)
        # Downward 24x24 cone. The product and observer D inputs read the MUX output.
        vertices = [(cx - 10.4, 46.45), (cx + 10.4, 46.45), (cx + 6.1, 51.4),
                    (cx, 54.8), (cx - 6.1, 51.4)]
        ax.add_patch(Polygon([(x + .45, y + .55) for x, y in vertices],
                             fc="#0F172A", ec="none", alpha=.12, zorder=3.9))
        ax.add_patch(Polygon(vertices, fc=PAPER, ec=color, lw=1.15, zorder=4))
        ax.add_patch(Polygon(vertices, fc="none", ec=color, lw=0, hatch=hatch, alpha=.50, zorder=4.1))
        txt(ax, cx, 49.95, rf"$f_{i}$", 15.2, color, bbox=pill_style(PAPER))
        ln(ax, (cx, 54.8), (cx, 56.4), (cx + 2.7 * sense, 56.4), (cx + 2.7 * sense, 58.65),
           c=color, lw=1.55)
        ln(ax, (cx - .92, 55.5), (cx + .92, 54.4), c=color, lw=1.0)
        txt(ax, cx + 5.0 * sense, 55.0, "48", 13.6, color, family=MONO)
        ax.add_patch(Polygon([(cx - 5.3, 58.65), (cx + 5.3, 58.65),
                              (cx + 4.05, 64.55), (cx - 4.05, 64.55)],
                             fc="#FFF1BE", ec="#946313", lw=1.05, zorder=4))
        for port, off in (("1", 2.65), ("0", -2.65)):
            txt(ax, cx + off * sense, 61.3, port, 13.6, "#794906", family=MONO, bold=True)
        net(ax, (cx + 10.1 * sense, 61.65), (cx + 5.0 * sense, 61.65), c=AMBER, lw=1.1)
        txt(ax, cx + 13.0 * sense, 61.65, rf"$e_{i}$", 15, "#8C560A")
        ln(ax, (cx, 64.55), (cx, 69.1), c=color, lw=1.55)
        rounded(ax, cx - 9.15, 69.1, 18.3, 6.05, PAPER, ec=color, radius=.75, lw=1.15, z=4)
        ln(ax, (cx - 9.15, 71.1), (cx - 7.9, 72.1), (cx - 9.15, 73.1), c=color, lw=1)
        txt(ax, cx + .85, 72.0, rf"$\mathrm{{prod}}_{i}$", 15.1, color)
        net(ax, (cx - 8.15 * sense, 75.15), (cx - 13.3 * sense, 75.15),
            (cx - 13.3 * sense, 56.4), (cx - 2.7 * sense, 56.4), (cx - 2.7 * sense, 58.65),
            c=TEAL, lw=1.42)

    observer_bank(ax, 37.6, "a_m", 31.1, 115.9)
    observer_bank(ax, 43.9, "b_m", 17.9, 129.1)
    # Put a white gap under the upper bus at each non-joining crossing.
    for x, y, color, fill in ((31.1, 44.9, BLUE, COOL), (115.9, 43.9, PLUM, VIOLET)):
        ln(ax, (x, y - 1.2), (x, y + 1.2), c=fill, lw=4, z=5.1)
        ln(ax, (x, y - 1.2), (x, 46.45), c=color, lw=1.65, z=5.2)
    observer_bank(ax, 66.0, r"\mathrm{prod}", 24.5, 122.5)

    for x, end in ((36.5, 63.0), (110.5, 84.0)):
        ln(ax, (x, 49.9), (x, 53.2), (end, 53.2), c=ROYAL, lw=1.25)
    txt(ax, 73.5, 53.2, r"$f_1\cong f_2$", 17.2, ROYAL, bold=True)
    label(ax, 73.5, 58.35, "Verified aligned cofactors", ROYAL, fs=14.7)
    label(ax, 73.5, 73.5, r"Next-state taps in $T_r$ · zero fanout", "#095D61", fs=14.2)


def cofactor_regime(ax, x, write):
    prod = rf"{NEQ}(\mathrm{{prod}})"
    amber_ink = "#8C560A"
    accent, tint = (BLUE, COOL) if write else (DARK_GREEN, GREEN)
    selector = r"$e_1\wedge e_2$" if write else r"$\neg e_1\wedge\neg e_2$"
    inactive = "#B7C4D4"
    compartment(ax, x, 80.5, 65, 33.7, tint)
    rounded(ax, x, 80.5, 65, 7, accent, radius=2.1, z=4)
    txt(ax, x + 3, 84, "Write Regime" if write else "Hold Regime", 16.4, PAPER, ha="left", bold=True)
    txt(ax, x + 62, 84, selector, 16.3, PAPER, ha="right")
    # Both copies select the same port in the cofactor. Staggered cones show the pair.
    color = accent if write else inactive
    for offset in (0, 1.5):
        cone(ax, x + 4 + offset, 90.2 + offset, 16, 6.3, color, PAPER, "///")
    txt(ax, x + 12.1, 94.15, r"$24{\times}24$", 13.6, accent if write else MUTED, bbox=pill_style(PAPER))
    ax.add_patch(Polygon([(x + 28, 88.6), (x + 37, 89.7), (x + 37, 97.8),
                          (x + 28, 98.9)], fc="#FFF5D6", ec=amber_ink, lw=1, zorder=4))
    for port, y in (("1", 91.55), ("0", 96.1)):
        selected = port == ("1" if write else "0")
        txt(ax, x + 31.7, y, port, 14.2, accent if selected else MUTED, family=MONO, bold=selected)
    net(ax, (x + 21.5, 94.85), (x + 24.4, 94.85), (x + 24.4, 91.55), (x + 28, 91.55),
        c=color, lw=1.8 if write else 1.05)
    rounded(ax, x + 44, 90.75, 12.35, 6.15, PAPER, ec=accent, radius=.75, lw=1.1, z=4)
    txt(ax, x + 50.45, 93.8, "D-FF", 13.6, accent, family=MONO, bold=True)
    net(ax, (x + 37, 93.8), (x + 44, 93.8), c=accent, lw=1.65)
    net(ax, (x + 56.35, 93.8), (x + 61.35, 93.8), (x + 61.35, 99.45),
        (x + 24.35, 99.45), (x + 24.35, 96.08), (x + 28, 96.08),
        c=inactive if write else accent, lw=1.0 if write else 1.8, dash=write)
    cx, cy = (x + 58.8, 99.45) if write else (x + 21.7, 89.8)
    for sign in (-1, 1):
        ln(ax, (cx - 1.13, cy - 1.13 * sign), (cx + 1.13, cy + 1.13 * sign), c=CORAL, lw=2.1, z=7)
    txt(ax, x + 2.25, 102.6, "✗ Hold severed" if write else "Cones bypassed", 13.6, CORAL,
        ha="left", family=[SERIF, "Segoe UI Symbol"])
    txt(ax, x + 62.4, 102.6, "Bypasses hold loop" if write else "Bypasses 24×24 cones", 14.0, accent,
        ha="right", family=SERIF, style="italic", bbox=dict(pill_style(PAPER), boxstyle="round,pad=.18"))
    and_gate(ax, x + 3, 107.8, 4.6, 4.15, ICE if write else LEAF)
    ln(ax, (x + 7.6, 109.9), (x + 9.7, 109.9), c=accent, lw=1.15)
    antecedent = (rf"e_1\wedge e_2\wedge\neg {NEQ}(a_m)\wedge\neg {NEQ}(b_m)"
                  if write else rf"\neg e_1\wedge\neg e_2\wedge\neg {prod}")
    txt(ax, x + 11.3, 107.0, rf"${antecedent}$", 14.6, HEADER, ha="left")
    txt(ax, x + 11.3, 111.65, rf"$\Rightarrow\neg {prod}'$", 14.7, accent, ha="left")


def bridge_clauses(ax):
    prod = rf"{NEQ}(\mathrm{{prod}})"
    compartment(ax, 7.5, 115.25, 133, 19.25, "#EFF3FF")
    txt(ax, 11, 118.15, "Emitted unit-propagation bridge clauses", 16.2, ROYAL, ha="left", bold=True)
    for y, name, literals in [
        (123.7, "write", rf"\neg e_1\vee\neg e_2\vee {NEQ}(a_m)\vee {NEQ}(b_m)"),
        (130.5, "hold", rf"e_1\vee e_2\vee {prod}"),
    ]:
        rounded(ax, 10.1, y - 2.85, 125.7, 5.7, PAPER, radius=1.05, z=4)
        rounded(ax, 10.1, y - 2.65, 20, 5.3, "#DEE7FC", radius=1.05, z=4.1)
        txt(ax, 20.1, y, rf"$C_{{\mathrm{{{name}}}}}$", 15.2, ROYAL, bold=True)
        txt(ax, 33.4, y, rf"${literals}\vee\neg {prod}'$", 16.8, HEADER, ha="left")
        ln(ax, (135.8, y), (138.0, y), (138.0, 127.1), c=BLUE, lw=1.3)
    dot(ax, 138, 127.1, BLUE, .65)


def osri_core(ax):
    compartment(ax, 155.8, 18.5, 70.6, 58.75, "#F1F5FF")
    txt(ax, 159.5, 22.65, "OSRI dual-clause query", 16.2, ROYAL, ha="left", bold=True)
    # Five explicit solver ports, with the two orbit hypotheses under one activation literal.
    x, y, w, h, d = 187.8, 31.4, 16.9, 32.0, 3.0
    for vertices, fill in [
        ([(x, y), (x + d, y - d), (x + w + d, y - d), (x + w, y)], "#C9E0FE"),
        ([(x + w, y), (x + w + d, y - d), (x + w + d, y + h - d), (x + w, y + h)], "#79A8E7"),
        ([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], "#E2EEFF"),
    ]:
        ax.add_patch(Polygon(vertices, fc=fill, ec=ROYAL, lw=1.2, zorder=4.5))
    txt(ax, 196.25, 42.75, r"$\mathcal{Q}_{\mathrm{OSRI}}$", 20.9, ROYAL)
    txt(ax, 196.25, 49.35, "SAT", 16.3, ROYAL, family=MONO, bold=True)
    for k in range(3):
        for j in range(3):
            rounded(ax, 191.2 + 3.65 * j, 54.3 + k * 1.95, 2.55, .92,
                    ("#87B9F1", "#A78BFA", "#8AD4C5")[(k + j) % 3], radius=.3, z=5)

    txt(ax, 163.9, 33.8, r"$F_{k-1}$", 16, HEADER)
    net(ax, (169.3, 33.8), (x, 33.8), c=BLUE, lw=1.23)
    for yy, clause in ((39.8, r"\neg c"), (46.8, r"\neg\sigma(c)")):
        txt(ax, 164.1, yy - .45, "$" + clause + "$", 15.5, HEADER)
        ln(ax, (171.1, yy - .45), (178.85, yy - .45), c=ROYAL, lw=1.1)
        txt(ax, 173.45, yy + 2.2, r"$\neg\mathrm{act}$", 13.6, PLUM)
        ln(ax, (178.05, yy + 2.2), (178.05, yy + 1.0), (178.85, yy + 1.0), c=PLUM, lw=1.1)
        end = or_gate(ax, 178.0, yy - 2.1, 5.4, 4.2, "#E9DFFF")
        net(ax, (end, yy), (x, yy), c=ROYAL, lw=1.15)
    txt(ax, 172.5, 54.45, r"$\widehat{T}^{+}\,\cup\,\mathrm{Bridge}$", 16, ROYAL)
    txt(ax, 164.0, 61.1, r"$c'$", 16, HEADER)
    net(ax, (169.3, 61.1), (x, 61.1), c=BLUE, lw=1.23)

    txt(ax, 216.0, 32.95, "UNSAT", 13.8, DARK_GREEN, family=MONO, bold=True)
    arc(ax, (207.7, 37.1), (216.0, 41.3), TEAL, -.21, width=1.9, scale=11)
    rounded(ax, 208.5, 41.3, 17.1, 10.3, "#D5F7E7", ec="#A4DEC2", radius=1.7, z=4)
    txt(ax, 217.05, 44, "Install", 13.8, DARK_GREEN, bold=True)
    txt(ax, 217.05, 48.25, r"$\neg c\wedge\neg\sigma(c)$", 14.2, DARK_GREEN)
    txt(ax, 216.35, 55.9, r"$\mathrm{SAT}\ (\mu)$", 15.7, CORAL, bold=True)
    arc(ax, (207.7, 57.65), (213.2, 65.1), CORAL, -.21, width=1.85, scale=11)
    rounded(ax, 190, 65.1, 35.4, 7.3, "#FEE4EB", ec="#F3C5D2", radius=1.7, z=4)
    txt(ax, 207.7, 68.75, r"Extract $D(\mu)=\{1\}$", 14.4, CORAL, bold=True)
    txt(ax, 173.2, 68.65, r"$\mathrm{act}=1$", 14.4, PLUM, bold=True,
        bbox=pill_style("#EDE5FF"))
    label(ax, 173.2, 73.75, "Source orbit enabled", PLUM, fs=13.6)
    route(ax, [(225.4, 68.75), (229.35, 67.9), (227.0, 60.8), (230.1, 57.75),
               (231.4, 56.4), (234.1, 56.3), (236.55, 56.3)], CORAL, width=1.85, scale=11)


def witness_lattice(ax):
    compartment(ax, 228.2, 18.5, 60.3, 58.75, "#F8F3FC")
    txt(ax, 231.4, 22.65, "Witness-pruned lattice", 16.1, PLUM, ha="left", bold=True)
    txt(ax, 277.5, 32.25, r"$2^{\{1,2,3\}}$", 15.2, PLUM)
    # The contour follows exactly the four masks on the upward-closed branch.
    vertices = [(253, 27.7), (259, 26), (263.4, 28.45), (263.6, 33),
                (264.1, 38), (264.3, 45.0), (263.4, 47.2),
                (260.6, 53.2), (248.2, 47.5), (246.0, 53.8),
                (244.5, 60.5), (237.3, 62.05), (234.5, 58.1),
                (231.0, 53.6), (233.2, 44.0), (235.0, 41.6),
                (237.2, 38.3), (248, 31.0), (253, 27.7)]
    ax.add_patch(PathPatch(Path(vertices, [Path.MOVETO] + [Path.CURVE4] * 18),
                           fc="#FBE1E9", ec="#EEAEBD", lw=.85, zorder=3.2))
    points = {"123": (258.4, 33.4), "12": (239.7, 44.4), "13": (258.4, 44.4),
              "23": (277, 44.4), "1": (239.7, 56.3), "2": (258.4, 56.3), "3": (277, 56.3)}
    radii = {key: 3.9 if len(key) == 3 else 3.55 if len(key) == 2 else 3.15 for key in points}
    for s, (x, y) in points.items():
        for t, (u, v) in points.items():
            if len(s) == len(t) + 1 and set(t) <= set(s):
                length = hypot(u - x, v - y)
                dx, dy = (u - x) / length, (v - y) / length
                ln(ax, (x + radii[s] * dx, y + radii[s] * dy),
                   (u - radii[t] * dx, v - radii[t] * dy),
                   c=CORAL if "1" in t else "#9685B4", lw=1.1, z=3.55)

    for key, (x, y) in points.items():
        pruned, candidate = "1" in key, key == "23"
        color = CORAL if pruned else DARK_GREEN if candidate else PLUM
        if candidate:
            ax.add_patch(Circle((x, y), 5.4, fc="#D6F7E8", ec="none", zorder=3.4))
            ax.add_patch(Circle((x, y), 4.5, fc="#AEEDD0", ec="none", zorder=3.5))
        node(ax, x, y, radii[key], "", "#FFF8F9" if pruned else LEAF if candidate else PAPER, ec=color)
        txt(ax, x, y, key, 14.0, color, family=MONO, bold=True)
        if pruned:
            # A deliberate strikeout encoded as a filled mark, leaving the mask legible.
            half = 1.06 * len(key)
            ax.add_patch(Rectangle((x - half, y + .13), half * 2, .34,
                                   fc=CORAL, ec="none", zorder=10))
    txt(ax, 250.0, 62.75, r"$\uparrow D(\mu)=\{1,12,13,123\}$", 14.3, CORAL)
    label(ax, 247.2, 71.7, "4/7 pruned by 1 witness", CORAL, fs=13.8,
          bbox=pill_style("#FCE4EB"))
    arc(ax, (280.55, 44.4), (284.25, 62.6), TEAL, .30, dash=True, width=1.4, scale=10)
    txt(ax, 276.25, 67.6, "Candidate 23", 13.6, DARK_GREEN, bold=True)
    label(ax, 276.25, 71.7, "UNSAT check", DARK_GREEN, fs=13.8)


def induction_frames(ax):
    compartment(ax, 155.8, 79.4, 132.7, 31.25, "#F5F1FC")
    txt(ax, 159.5, 83.3, "IC3 frame chain", 16.2, PLUM, ha="left", bold=True)
    label(ax, 211, 83.4, "Feedback obligations", CORAL, fs=14.6)
    label(ax, 285, 83.4, "CTL-Lift · CTCI blocker", "#8C560A", fs=14.6, ha="right")
    centers = (166.6, 191.05, 215.5, 239.95, 264.4)
    frames = (r"$F_0=I^+$", r"$F_1$", r"$\cdots$", r"$F_{k-1}$", r"$F_k$")
    for i, (cx, name) in enumerate(zip(centers, frames)):
        for offset in (1.0, .48, 0):
            rounded(ax, cx - 8.05 + offset, 91 + offset, 16.1, 10.8,
                    PAPER if offset == 0 else "#E8DFFF", ec="#C9B5EF", radius=1.15, z=4.5 - offset)
        txt(ax, cx, 94.35, name, 15.9, PLUM)
        for j, length in enumerate((9.9, 7.4, 10.9)):
            rounded(ax, cx - 5.45, 97.18 + j * 1.23, length, .77,
                    ("#9C83DC", "#AB9BE0", "#B9A6E8")[j], radius=.25, z=5)
        if i < len(frames) - 1:
            arc(ax, (cx + 9.1, 96.35), (centers[i + 1] - 8.05, 96.35), PLUM, -.12, width=1.25, scale=10)
    arc(ax, (264.4, 91), (191.05, 91), CORAL, .116, width=1.45, scale=10, dash=True)
    node(ax, 282.65, 95.95, 3.25, "", "#FFF0CA", ec=AMBER)
    txt(ax, 282.65, 95.95, r"$\mu$", 16.7, "#8C560A")
    arc(ax, (273.5, 96.25), (279.4, 96.0), AMBER, -.13, width=1.3, scale=9)
    route(ax, [(285.55, 97.43), (288.5, 99.0), (289.1, 107.15), (277.6, 107.85),
               (263.5, 108.7), (249.15, 106.55), (248.9, 99.1)],
          AMBER, width=1.65, scale=11)
    txt(ax, 279.3, 103.7, r"$t_{\mathrm{CTCI}}$", 15.5, "#8C560A")
    # F0 already implies the reset-valid clauses. The learned orbit goes into F1 ... Fk.
    label(ax, 179.6, 105.5, "Initiation", DARK_GREEN, fs=13.7)
    for i, cx in enumerate(centers):
        net(ax, (cx - 3.75, 109.55), (cx - 3.75, 102), c=TEAL, lw=1.35, dash=i == 0, z=5.3)
        dot(ax, cx - 3.75, 109.55, TEAL, .47)
    rt = [(288.2, 126.5), (291.2, 123), (291.0, 109.55), (282.8, 109.55),
          (248, 109.55), (201.5, 109.55), (162.85, 109.55)]
    route(ax, rt, TEAL, width=2.4, scale=12, z=5.7)


def guarded_word_contraction(ax):
    compartment(ax, 155.8, 111.6, 132.7, 22.9, "#EDF9F4")
    txt(ax, 159.3, 115.15, "Guarded Word-GFP", 16, DARK_GREEN, ha="left", bold=True)
    txt(ax, 286, 115.15, r"Broadcast $\phi\Rightarrow\wedge_{w\in W^*}\neg w$ + mirrors",
        15.0, DARK_GREEN, ha="right", bold=True)
    cards = [(158.2, 29.9, PAPER), (191.8, 34.0, "#F3F0FC"), (229.5, 25.0, "#FFF3F6"), (258.3, 29.9, "#D8F4E6")]
    for x, w, fill in cards:
        rounded(ax, x, 119, w, 14.4, fill, ec="#CDDCD9", radius=1.45, z=4)
    for (x, w, _), (end, _, _) in zip(cards, cards[1:]):
        arc(ax, (x + w, 127.0), (end, 127.0), TEAL, -.13, width=1.25, scale=9)

    txt(ax, 173.15, 122.65, r"$W^{(0)}$ · Guard $\phi$", 14.3, DARK_GREEN)
    for i, (fill, ink) in enumerate(zip(("#DDEAFF", "#FCE3EB", "#EAE1FC", "#D8F4E6"),
                                        (BLUE, CORAL, PLUM, DARK_GREEN)), 1):
        txt(ax, 161.75 + (i - 1) * 7.6, 128.78, rf"$w_{i}$", 14.3, ink, bbox=pill_style(fill))
    txt(ax, 208.8, 121.65, r"$\Phi_{k,\phi}(W)$ check", 13.9, PLUM, bold=True)
    txt(ax, 208.8, 126.3, r"$F_{k-1}\wedge H(W)\wedge\widehat{T}^{+}$", 13.6, PLUM)
    txt(ax, 208.8, 131.0, r"$\wedge\,\phi'\wedge(\vee_{q\in W}\,q')$", 13.6, PLUM)
    txt(ax, 242, 122.2, r"Strip $V=\{w_2\}$", 14.7, CORAL, bold=True)
    txt(ax, 237, 128.8, r"$w_2$", 15.7, CORAL, bbox=pill_style("#FDE0E9"))
    ax.add_patch(Rectangle((234.55, 128.77), 4.9, .45, fc=CORAL, ec="none", zorder=10))
    txt(ax, 247, 129, r"$W\setminus V$", 14.7, CORAL)
    txt(ax, 273.25, 123.05, r"$W^*\!=\!\{w_1,w_3,w_4\}$", 14.3, DARK_GREEN, bold=True)
    arc(ax, (229.5, 131.3), (225.8, 131.3), CORAL, .29, width=1.1, scale=8, dash=True)
    txt(ax, 273.25, 129, r"$\Phi_{k,\phi}(W^*)=W^*$", 14.7, DARK_GREEN)


def mechanism_roles(ax):
    rounded(ax, 3.6, 139.0, 288.2, 9.7, "#EAF0F6", radius=2.65, z=3)
    for x, color, name, detail in [
        (48.3, ROYAL, "Cofactor Bridge", "Splits write cones from hold loops"),
        (145.7, PLUM, "OSRI + Pruning", "Joint orbit learning · upward witness cut"),
        (243.4, DARK_GREEN, "CTL-Lift + Word-GFP", "Predecessor rescue · guarded word fixpoint"),
    ]:
        tag(ax, x, 141.7, name, color, fs=13.6)
        label(ax, x, 146.25, detail, HEADER, fs=14.2)
    for x in (95.4, 195.2):
        ln(ax, (x, 140.55), (x, 147.25), c="#B8C8DA", lw=.82)


def relic_datapath():
    fig = plt.figure(figsize=(14.8, 7.6), facecolor=ALABASTER)
    ax = fig.add_axes([0, 0, 1, 1], xlim=(0, 296), ylim=(152, 0))
    ax.set_axis_off()
    mechanism_panel(ax, 3.6, 139.0, "(a)  Cofactor-Split Mux-ACCC Datapath Bridge", ROYAL)
    mechanism_panel(ax, 153.1, 138.7, "(b)  Co-Inductive RelIC Proof Engine", PLUM)
    datapath_copies(ax)
    cofactor_regime(ax, 7.5, write=True)
    cofactor_regime(ax, 75.5, write=False)
    bridge_clauses(ax)
    osri_core(ax)
    witness_lattice(ax)
    induction_frames(ax)
    guarded_word_contraction(ax)
    mechanism_roles(ax)

    route(ax, [(138, 127.1), (145.3, 127.1), (150.1, 123.2), (150.1, 116.2),
               (150.1, 99), (150.1, 77), (150.1, 65.1),
               (150.1, 61.8), (153.5, 57.55), (159, 57.55),
               (170, 57.55), (180, 57.55), (187.8, 57.55)],
          BLUE, width=3.35, scale=13, z=6.5)
    txt(ax, 146.55, 93.5, "Injected bridge clauses", 14.1, ROYAL, bold=True, rotation=90)
    return fig

