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


def curved(ax, start, end, color, rad, *, both=False, dash=False):
    ax.add_patch(FancyArrowPatch(start, end, arrowstyle=Stealth(both),
                                connectionstyle=f"arc3,rad={rad}", mutation_scale=6.3,
                                shrinkA=0, shrinkB=0, lw=.70, color=color,
                                linestyle=(0, (2.4, 1.5)) if dash else "-",
                                joinstyle="round", capstyle="round", zorder=6))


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


def bus(ax, x, y, width, c=BLUE):
    ln(ax, (x - .6, y + .85), (x + .65, y - .85), c=c, lw=.64)
    txt(ax, x, y - 2.05, width, 5.8, c, family=MONO)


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


def cells(ax, x, y, h, spec, fs=6.0, family=SANS):
    for w, fc, label in spec:
        box(ax, x, y, w, h, fc, lw=.48, z=4)
        if label:
            txt(ax, x + w / 2, y + h / 2, label, fs, family=family)
        x += w


def shell(ax, x, y, w, h, title):
    rounded(ax, x, y, w, h, SHELL, ec=BORDER, z=1, shadow=True)
    rounded(ax, x, y, w, 5.9, HEADER, radius=1.9)
    txt(ax, x + 2.4, y + 2.92, title, 8.2, PAPER, ha="left", bold=True)


def zone(ax, x, y, w, h, body, band, title):
    rounded(ax, x, y, w, h, body, ec=BORDER, shadow=True)
    rounded(ax, x, y, w, 4.5, band, radius=1.55, z=3)
    txt(ax, x + 1.6, y + 2.25, title, 6.85, ha="left", bold=True)


def multiplier_cone(ax, x, y, idx, c, hatch):
    vertices = [(x, y), (x + 17.8, y + 2.5), (x + 22, y + 6), (x + 17.8, y + 9.5), (x, y + 12)]
    ax.add_patch(Polygon([(u + .55, v + .55) for u, v in vertices], fc="#0F172A", ec="none", alpha=.07, zorder=3.9))
    ax.add_patch(Polygon(vertices, fc=COOL if idx == 1 else VIOLET, ec=c, lw=.68, zorder=4))
    ax.add_patch(Polygon(vertices, fc="none", ec=c, lw=0, hatch=hatch, alpha=.48, zorder=4))
    txt(ax, x + 9, y + 6, rf"$f_{idx}$", 6.6, c,
        bbox=dict(boxstyle="square,pad=.12", fc=PAPER, ec="none"))


def mux_datapath(ax):
    shell(ax, .65, .65, 89.7, 86.9, "(a)  Cofactor-split Mux-ACCC on FP_MUL")
    zone(ax, 2.4, 8.1, 86.2, 40.35, WARM, ORANGE,
         "Root-AIG enable MUX and hold loop   ·   24 × 24")
    for idx, y, c, hatch in [(1, 16.4, BLUE, "///"), (2, 32.3, PURP, r"\\")]:
        x = 25.0
        for offset, word in [(3.0, "a"), (8.7, "b")]:
            txt(ax, 5.2, y + offset, rf"${word}_{{m{idx}}}$", 6.6, c, ha="left")
            net(ax, (12.0, y + offset), (x, y + offset), c=c)
            bus(ax, 19.1, y + offset, "24", c)
        multiplier_cone(ax, x, y, idx, c, hatch)
        mux(ax, 56.4, y + 3.3, 6.8, 9.35)
        net(ax, (47, y + 6), (56.4, y + 6), c=c)
        txt(ax, 52.8, y + 3.3, "48", 5.8, c, family=MONO)
        ln(ax, (52.15, y + 6.85), (53.45, y + 5.15), c=c, lw=.64)
        txt(ax, 59.9, y - .9, rf"$e_{idx}$", 6.6, c)
        net(ax, (59.9, y + .5), (59.9, y + 3.98), c=c, lw=.65)
        unit(ax, 67.0, y + 5.4, 12.7, 5.15, rf"$\mathrm{{prod}}_{idx}$", GOLD, ff=True)
        net(ax, (63.2, y + 7.975), (67.0, y + 7.975), c=c)
        net(ax, (79.7, y + 7.975), (85.3, y + 7.975), c=c, head=False)
        dot(ax, 83.0, y + 7.975, c)
        net(ax, (83.0, y + 7.975), (83.0, y + 13.4), (53.5, y + 13.4),
            (53.5, y + 10.05), (56.4, y + 10.05), c=BERRY, lw=.68, dash=True)
    txt(ax, 35.5, 46.05, "Illustrative write and hold paths", 6.15, MUTED, family=SERIF, style="italic")

    zone(ax, 2.4, 50.2, 86.2, 35.55, COOL, ICE, "Verified cofactor correspondence")
    for y, color, fill, branch, signals in [
        (61.9, BLUE, ICE, "Write", (r"$e_1$", r"$e_2$", rf"${NEQ}(a_m)$", rf"${NEQ}(b_m)$")),
        (76.3, TEAL, LEAF, "Hold", (r"$e_1$", r"$e_2$", rf"${NEQ}(\mathrm{{prod}})$")),
    ]:
        txt(ax, 5.3, y - 3.4, branch, 6.4, color, ha="left", bold=True)
        for j, label in enumerate(signals):
            yy = y - 4.2 + j * 2.8 if branch == "Write" else y - 2.9 + j * 2.9
            txt(ax, 16.7, yy, label, 5.8, color, ha="left")
            if branch == "Hold" or j >= 2:
                ln(ax, (37.7, yy), (39.05, yy), c=color, lw=.65)
                node(ax, 40.3, yy, 1.25, "¬", PAPER, 5.8, color)
                ln(ax, (41.55, yy), (48.0, yy), c=color, lw=.65)
            else:
                ln(ax, (37.7, yy), (48.0, yy), c=color, lw=.65)
        end = and_gate(ax, 48.0, y - 5.25, 7.0, 10.5, fill)
        node(ax, end + .64, y, .64, "", PAPER)
        ln(ax, (end + 1.28, y), (59.1, y), (59.1, y - 1.18),
           (64.1, y - 1.18), c=color, lw=.68)
        ln(ax, (63.7, y + 4.7), (61.4, y + 4.7), (61.4, y + 1.18),
           (64.1, y + 1.18), c=color, lw=.68)
        end = or_gate(ax, 63.1, y - 2.9, 7.8, 5.8, fill)
        net(ax, (end, y), (78.3, y), c=color)
        node(ax, 80.3, y, 2.0, "1", PAPER, 6.0, color)
        txt(ax, 64.5, y + 4.7, rf"$\neg {NEQ}(\mathrm{{prod}})'$", 6.45, color, ha="left")
    ln(ax, (5, 69.45), (86, 69.45), lw=.44, c=BORDER)


def osri_lattice(ax):
    zone(ax, 93.4, 8.1, 86.2, 30.9, WARM, ORANGE, "OSRI and witness-pruned lattice")
    txt(ax, 107.1, 15.1, r"$\boldsymbol{\mathcal{Q}}_{\mathrm{OSRI}}$", 7.55, BLUE)
    for y, label, guarded in [(18.8, r"$F_{k-1}$", False), (22.65, r"$\neg c$", True),
                              (27.0, r"$\neg\sigma(c)$", True), (31.35, r"$T_r,\ c'$", False)]:
        txt(ax, 95.9, y, label, 6.3, ha="left")
        net(ax, (106.2, y), (110.0, y), c=INK, lw=.62, head=False)
        if guarded:
            end = or_gate(ax, 110, y - 1.82, 5, 3.64, GOLD)
            net(ax, (end, y), (121.6, y), c=BLUE)
        else:
            net(ax, (110, y), (121.6, y), c=INK, lw=.62)
    ln(ax, (107.4, 34.6), (107.4, 28.2), (110.7, 28.2), c=PURP, lw=.67)
    ln(ax, (107.4, 28.2), (107.4, 23.85), (110.7, 23.85), c=PURP, lw=.67)
    dot(ax, 107.4, 28.2, PURP, .32)
    txt(ax, 103.9, 34.6, "act", 5.8, PURP)
    unit(ax, 121.6, 17.1, 9.2, 16.1, "SAT", ICE, 6.3, bold=True)
    ln(ax, (132.65, 14.5), (132.65, 36.9), c=BORDER, lw=.5)

    points = {"123": (155.0, 18.05), "12": (140.2, 26.25), "13": (155.0, 26.25),
              "23": (169.8, 26.25), "1": (140.2, 34.1), "2": (155.0, 34.1), "3": (169.8, 34.1)}
    radii = {key: 2.12 if len(key) == 1 else 3.35 for key in points}
    for s, (x, y) in points.items():
        for t, (u, v) in points.items():
            if len(s) != len(t) + 1 or not set(t) <= set(s):
                continue
            d = hypot(u - x, v - y)
            dx, dy = (u - x) / d, (v - y) / d
            ln(ax, (x + radii[s] * dx, y + radii[s] * dy),
               (u - radii[t] * dx, v - radii[t] * dy), c=BERRY if "1" in t else MUTED, lw=.56, z=3)
    for key, (x, y) in points.items():
        fc = LEAF if key == "23" else ROSE if "1" in key else PAPER
        edge = TEAL if key == "23" else BERRY if "1" in key else INK
        node(ax, x, y, radii[key], key, fc, 5.8, edge)
        if len(key) > 1 and "1" in key:
            ln(ax, (x - 2.25, y - 2.28), (x + 2.25, y - 2.28), c=BERRY, lw=.83, z=6)
    txt(ax, 139.8, 15.05, r"$D(\mu)=\{1\}$", 6.25, BERRY)
    txt(ax, 169.6, 15.05, "Candidate 23", 6.2, DARK_GREEN, bold=True)
    curved(ax, (158.22, 17.12), (169.80, 22.90), TEAL, -.22, dash=True)


def word_gfp(ax):
    zone(ax, 93.4, 40.7, 86.2, 45.0, VIOLET, LILAC, "CTL-Lift and guarded Word-GFP")
    frames = [(96.2, r"$F_0$"), (109.4, r"$F_1$"), (123, r"$\cdots$"),
              (136.0, r"$F_{k-1}$"), (151.3, r"$F_k$")]
    for (x, label), (end, _) in zip(frames, frames[1:] + [(165.6, "")]):
        cells(ax, x, 49.8, 4.5, [(2.0, LILAC, ""), (7.1, PAPER, label)], 6.25)
        net(ax, (x + 9.1, 52.05), (end, 52.05), c=PURP, lw=.71)
    node(ax, 168, 52.05, 2.4, r"$\mu$", ORANGE, 6.65)
    curved(ax, (154.5, 49.8), (114.1, 49.8), BERRY, .22, dash=True)
    txt(ax, 134.4, 48.05, "Feedback obligations", 6.3, BERRY, family=SERIF, style="italic")
    curved(ax, (166.9, 54.17), (157.0, 60.1), BLUE, .22)
    txt(ax, 165.1, 58.8, r"$t_{\mathrm{CTCI}}$", 7.0, BLUE)
    unit(ax, 141.5, 57.85, 15.5, 4.5, "CTCI blocker", GOLD, 5.8)
    net(ax, (141.5, 60.1), (140.55, 60.1), (140.55, 54.30), c=BLUE, lw=.72)
    txt(ax, 128.6, 60.0, "strengthen frame", 5.8, BLUE)
    net(ax, (170.4, 52.05), (173.2, 52.05), (173.2, 73.0), (166.8, 73.0),
        c=TEAL, lw=.69, dash=True)
    for x, w, formula, description in [
        (111.0, 22.8, r"$W\leftarrow W\setminus V$", "Drop violated words"),
        (142.2, 24.6, r"$\boldsymbol{\Phi}_{k,\phi}(W)$", "Check guarded family"),
    ]:
        rounded(ax, x, 69.75, w, 6.5, GREEN, ec=LEAF, radius=1.1, z=4)
        txt(ax, x + w / 2, 73, formula, 7.0, DARK_GREEN)
        txt(ax, x + w / 2, 78.9, description, 6.4, DARK_GREEN, family=SERIF, style="italic")
    curved(ax, (142.2, 73), (133.8, 73), TEAL, -.14)
    net(ax, (111, 73), (101.5, 73), (101.5, 54.3), c=TEAL, lw=.73, dash=True)


def relic_datapath():
    fig, ax = drawing(95.0)
    ax.set(ylim=(88.5, 0), aspect="auto")
    mux_datapath(ax)
    shell(ax, 91.65, .65, 89.7, 86.9, "(b)  Co-inductive RelIC proof engine")
    osri_lattice(ax)
    word_gfp(ax)
    return fig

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
