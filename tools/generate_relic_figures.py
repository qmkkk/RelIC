#!/usr/bin/env python3
"""Rebuild and audit the six RelIC journal figures from the Plan A receipts."""

import argparse
import ast
import csv
from hashlib import sha256
from dataclasses import dataclass
from itertools import combinations
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "paper_figures"
EXP = ROOT / "experiments"
DEFAULT_SERVER = EXP / "server_planA"
DPI = 300

# Keep Matplotlib caches and Python bytecode out of the source directories.
sys.dont_write_bytecode = True
MPL_CACHE = tempfile.TemporaryDirectory(prefix="relic-mpl-")
os.environ["MPLCONFIGDIR"] = MPL_CACHE.name

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.lines import Line2D
from matplotlib.patches import FancyBboxPatch, Patch
from matplotlib.path import Path as VectorPath
from matplotlib.text import Text
from matplotlib.ticker import NullLocator
from matplotlib.transforms import Affine2D, Bbox
import numpy as np

from relic_schematic import (
    ALABASTER, AMBER, BERRY, BLUE, BORDER, CORAL, DARK_GREEN, GLOW, GREEN, HEADER, INK,
    MONO, MUTED, PAPER, PURP, ROSE, SANS, SERIF, SHELL, TEAL, Stealth,
    pill_style, relic_architecture, relic_datapath, sheet,
)
from relic_cert_evidence import ROCKET_CERT_LOG, read_rocket_certificate

ABC, RELIC = "ABC-PDR", "SymLift_Full"
AUTHOR = {
    "multiplier_miter": "Multiplier", "rsa_modexp_miter": "RSA", "gcd_miter": "GCD",
    "single_adder_ws_miter": "FP_ADD", "single_multiplier_ws_miter": "FP_MUL",
    "single_divider_ws_miter": "FP_DIV", "cache_miter": "Cache", "sodor5_miter_clean": "Sodor",
    "SE_leakymul_miter": "SE_leakymul", "rocket_clean": "Rocket",
}
SAFE = ("ct_mac_pipe_miter", "ct_sqrt_iter_miter", "dualrail_spad_miter", "ct_gf_round_miter")
LEAKY = ("leaky_mac_miter", "leaky_sqrt_miter", "leaky_spad_miter", "leaky_gcd_miter")
BASE = ("Sym", "AoN", "Maximal", "Maximum", "Sym+AoN", "Sym+Maximal", "Sym+Maximum")
STAGES = ("SymLift_Sym", "SymLift_OSRI", "SymLift_CP", "SymLift_CTL", "SymLift_ACCC", RELIC)
STAGE_FLAGS = ("sym", "+O", "+W", "+K", "+A", "+U")
GRAY, GRID = MUTED, "#E2E8F0"
INDIGO, SKY = "#4F46E5", "#0284C7"
BASE_COLORS = (GRAY, AMBER, "#BE185D", PURP, "#C2410C", BERRY, BLUE)
BASE_MARKS = ("o", "^", "<", "v", "D", ">", "s")
STAGE_COLORS = (GRAY, AMBER, PURP, SKY, BLUE, TEAL)
DASHES = ("-", (0, (2, 1.5)), (0, (1, 1.4)), "-.", "--", (0, (3, 1, 1, 1)), "-")
EXPECTED = {"planA_author_small_3600s": (7, (ABC, *BASE, *STAGES)),
            "planA_author_large_3600s": (3, (ABC, *BASE, *STAGES)),
            "planA_custom_3600s": (8, (ABC, *BASE, RELIC))}


@dataclass(frozen=True)
class Run:
    status: str
    time: float
    frame: int | None
    rss_kib: int | None
    certificate: str = ""
    batch: str = ""
    bad_frame: int | None = None
    aig_sha256: str = ""
    mechanisms: str = ""
    certificate_latches: int | None = None
    run_id: str = ""
    wall_s: float | None = None

    @property
    def proved(self):
        return self.status == "UNSAT"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def read_journal(path):
    with path.open(encoding="utf-8-sig") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def run_from(row, receipt=None, batch=""):
    cap = row["timeout_s"]
    if cap != 3600:
        raise ValueError(f"Unexpected cap for {row['run_id']}: {cap}")
    status = row["status"]
    time = float(row["wall_s"])
    if not math.isfinite(time) or time <= 0:
        raise ValueError(f"Invalid wall time: {row['run_id']}")
    certificate = receipt["certificate"] if receipt else ""
    folded_latches = None
    if status == "SAT" and certificate == "PASS":
        expected = f"Output {row['bad_output']} asserted at frame {row['bad_frame']}"
        if receipt["details"] != expected:
            raise ValueError(f"Replay receipt disagrees with the logged witness: {row['run_id']}")
    elif status == "UNSAT" and certificate == "PASS" and receipt["details"].startswith("{"):
        folded_latches = ast.literal_eval(receipt["details"])["n_lat"]
    return Run(status, min(time, cap) if status in ("UNSAT", "SAT") else cap,
               row.get("frames"), row.get("peak_rss_kib"), certificate, batch, row.get("bad_frame"),
               row.get("aig_sha256", ""), row.get("symlift_stats_line", ""), folded_latches,
               row["run_id"], time)


def load_server(directory):
    """Accept either the Plan A root or its results directory."""
    results = directory / "results" if (directory / "results").is_dir() else directory
    primary, sources = {}, []
    for batch, (size, modes) in EXPECTED.items():
        journal = results / batch / "results.jsonl"
        receipts = journal.with_name("certificates.csv")
        rows = [r for r in read_journal(journal) if r.get("seed") is None and r["repeat"] == 1]
        with receipts.open(encoding="utf-8-sig", newline="") as handle:
            certificate_rows = list(csv.DictReader(handle))
        certificates = {r["run_id"]: r for r in certificate_rows}
        if len(certificates) != len(certificate_rows):
            raise ValueError(f"Duplicate certificate rows in {receipts}")
        benches = {r["benchmark"] for r in rows}
        slots = {(r["benchmark"], r["config"]) for r in rows}
        if len(benches) != size or len(slots) != len(rows) or slots != {
            (b, m) for b in benches for m in modes
        }:
            raise ValueError(f"{batch} does not contain its complete default-repeat matrix")
        for row in rows:
            receipt = certificates[row["run_id"]]
            for key in ("benchmark", "config", "status"):
                if row[key] != receipt[key]:
                    raise ValueError(f"Run/certificate mismatch: {row['run_id']}")
            slot = row["benchmark"], row["config"]
            if slot in primary:
                raise ValueError(f"Duplicate primary run: {slot}")
            if slot == ("rocket_clean", RELIC):
                certificate_log = results / ROCKET_CERT_LOG
                details, _, _, _ = read_rocket_certificate(certificate_log, row)
                receipt = {**receipt, "certificate": "PASS", "details": repr(details)}
                sources.append(certificate_log)
            primary[slot] = run_from(row, receipt, batch)
        expected_benches = {*SAFE, *LEAKY} if batch == "planA_custom_3600s" else set(AUTHOR)
        if not benches <= expected_benches:
            raise ValueError(f"Unexpected benchmark names in {batch}")
        sources.extend((journal, receipts))

    ric = {}
    for cohort, budget in (("small", 4800), ("large", 18000)):
        journal = results / f"planA_ric3_{cohort}_3600s" / "results.jsonl"
        for row in read_journal(journal):
            slot = row["benchmark"], row["config"]
            if slot in ric or row["memory_mib"] != budget:
                raise ValueError(f"Duplicate or unmatched-budget rIC3 run: {slot}")
            if slot[0] in AUTHOR:
                ric[slot] = run_from(row)
        sources.append(journal)
    traces_path = results / "frame_traces.json"
    traces = read_json(traces_path)
    sources.append(traces_path)
    return primary, ric, traces, sources


def configure_fonts():
    for name in ("segoeui", "segoeuib", "segoeuii", "segoeuiz", "seguisym",
                 "times", "timesbd", "timesi", "timesbi", "consola", "consolab"):
        path = Path(f"C:/Windows/Fonts/{name}.ttf")
        if path.is_file():
            font_manager.fontManager.addfont(str(path))
    plt.rcParams.update({
        "font.family": [SANS, "DejaVu Sans"], "mathtext.fontset": "stix", "font.size": 7.0,
        "axes.titlesize": 8.3, "axes.titleweight": "bold", "axes.titlecolor": HEADER,
        "axes.labelsize": 7.3, "xtick.labelsize": 6.4, "ytick.labelsize": 6.4,
        "axes.linewidth": .55,
        "axes.edgecolor": MUTED, "axes.labelcolor": INK, "text.color": INK,
        "legend.fontsize": 6.6, "figure.dpi": DPI, "hatch.linewidth": .42,
        "pdf.fonttype": 42, "svg.fonttype": "none", "svg.hashsalt": "RelIC",
        "figure.facecolor": "white", "savefig.facecolor": "white", "lines.dash_capstyle": "butt",
    })


def panel(fig, x, y, w, h):
    height = fig.get_figheight() * 25.4
    width = fig.get_figwidth() * 25.4
    millimetres = Affine2D().scale(1 / width, 1 / height) + fig.transFigure
    for offset, color, alpha in ((.55, "#0F172A", .07), (0, SHELL, 1)):
        fig.add_artist(FancyBboxPatch((x - .85 + offset, y - .85 - offset), w + 1.7, h + 1.7,
                                     boxstyle="round,pad=0,rounding_size=2", transform=millimetres,
                                     fc=color, ec="none", alpha=alpha, zorder=-2))
    return fig.add_axes([x / width, y / height, w / width, h / height], facecolor="none")


def style_axes(ax, grid="y"):
    ax.spines[["top", "right"]].set_visible(False)
    ax.tick_params(length=2.55, pad=2.1, width=.48, color=MUTED)
    ax.set_axisbelow(True)
    if grid:
        ax.grid(axis=grid, color=GRID, linewidth=.46)


def title(ax, label):
    ax.set_title(label, loc="left", pad=5)


def key(label, color, ls="-", marker=None, fill=None, lw=1.1):
    return Line2D([], [], label=label, color=color, ls=ls, lw=lw, marker=marker, ms=3.9,
                  mfc=color if fill is None else fill, mec=PAPER if fill is None else color, mew=.66)


def bar_key(label, color):
    return Patch(label=label, fc=color, ec=PAPER, lw=.5)


def leader(color, rad=.18, *, shrink_b=2.9):
    return dict(arrowstyle=Stealth(), connectionstyle=f"arc3,rad={rad}", mutation_scale=5.2,
                color=color, lw=.60, shrinkA=2.2, shrinkB=shrink_b,
                joinstyle="round", capstyle="round")


def badge(text_color=DARK_GREEN):
    return dict(fontsize=6.7, weight="bold", color=text_color, bbox=pill_style(), zorder=8)


def legend(fig, y, handles, x=.5, columns=None, size=6.6):
    return fig.legend(handles=handles, loc="center", bbox_to_anchor=(x, y),
                      ncol=columns or len(handles), frameon=False, fontsize=size,
                      handlelength=1.45, handletextpad=.43, columnspacing=1.02, borderaxespad=0,
                      labelspacing=.25)


def log_axis(ax, axis, limits, ticks):
    getattr(ax, f"set_{axis}scale")("log")
    getattr(ax, f"set_{axis}lim")(*limits)
    getattr(ax, f"set_{axis}ticks")(ticks, [f"{t:g}" for t in ticks])
    getattr(ax, f"{axis}axis").set_minor_locator(NullLocator())


def vbs(runs, bench, target):
    pool = [runs[bench, mode] for mode in BASE]
    return min((r for r in pool if r.status == target), key=lambda r: r.time,
               default=Run("TIMEOUT", 3600, None, None))


def cactus(ax, runs, color, linestyle="-", width=1, mark=None, *, hero=False, area=False):
    times = sorted(r.time for r in runs if r.proved)
    x = [.05, *times, 3600]
    y = [0, *range(1, len(times) + 1), len(times)]
    if area:
        ax.fill_between(x, 0, y, step="post", color=GLOW, alpha=.07, linewidth=0, zorder=1)
    if hero:
        ax.step(x, y, where="post", color=GLOW, lw=4.0, alpha=.18, zorder=4)
    ax.step(x, y, where="post", color=color, ls=linestyle, lw=2.0 if hero else width,
            zorder=5 if hero else 3)
    if times and mark:
        ax.plot(times, range(1, len(times) + 1), marker=mark, ls="none", color=color,
                mec=PAPER, mew=.55, ms=3.6 if hero else 2.8, zorder=6)
    return times


def author_scatter(ax, runs):
    # Trend lines are speedup ratios, with timeouts right-censored at the cap.
    lo, hi = ax.get_xlim()
    diagonal = np.geomspace(lo, hi, 100)
    ax.fill_between(diagonal, diagonal, hi, color=GLOW, alpha=.075, lw=0, zorder=0)
    ax.fill_between(diagonal, lo, diagonal, color=BERRY, alpha=.055, lw=0, zorder=0)
    for ratio in (1, 10, 100, 1000):
        left = np.geomspace(lo, hi / ratio, 50)
        ax.plot(left, ratio * left, c=MUTED if ratio == 1 else BORDER, lw=.55,
                ls="-" if ratio == 1 else "--", zorder=1)
    ax.axhline(3600, color=BERRY, lw=.7, ls=(0, (1.5, 1.5)), zorder=1)
    for ratio, x, y in [(1, 900, 300), (10, 55, 1740), (100, .13, 41.1), (1000, .077, 580)]:
        ax.text(x, y, f"{ratio}×", fontsize=5.85, color=MUTED, va="center", ha="center",
                family=SERIF, style="italic", rotation=27)
    ax.text(.055, 1550, "RelIC faster", family=SERIF, style="italic", fontsize=6.8, color=DARK_GREEN)
    ax.text(2800, .072, "RelIC slower", family=SERIF, style="italic", fontsize=6.8, color=BERRY, ha="right")

    for bench in (*AUTHOR, *SAFE, *LEAKY):
        target = "SAT" if bench in LEAKY else "UNSAT"
        sec = vbs(runs, bench, target)
        for base, filled in [(sec, True), (runs[bench, ABC], False)]:
            marker = "v" if base.status == "TIMEOUT" else "o" if bench in AUTHOR else "s" if bench in SAFE else "D"
            fill = filled and base.status != "TIMEOUT"
            color = (BLUE if filled else GRAY) if bench in AUTHOR else TEAL if bench in SAFE else PURP
            ax.plot(runs[bench, RELIC].time, base.time, ls="none", marker=marker, color=color,
                    mfc=color if fill else PAPER, mec=PAPER if fill else color,
                    mew=.62, ms=4.25 if filled else 4.50, alpha=.94, zorder=4 if filled else 3)

    # Hand-routed labels use leader lines for the cluster of timed-out and near-diagonal runs.
    for bench, label, xytext, rad in [
        ("single_adder_ws_miter", "FP_ADD", (71, 53), -.18),
        ("cache_miter", "Cache", (.17, 119), .18),
        ("rocket_clean", "Rocket", (.62, .31), .18),
        ("sodor5_miter_clean", "Sodor", (38, .58), -.18),
        ("ct_sqrt_iter_miter", "ct_sqrt", (43, 8.3), .18),
    ]:
        ref = vbs(runs, bench, "UNSAT")
        ax.annotate(label, (runs[bench, RELIC].time, ref.time), xytext=xytext,
                    fontsize=6.35, va="center", ha="left", weight="semibold", zorder=5,
                    arrowprops=leader(TEAL if bench in SAFE else BLUE, rad))
    for bench, label, x, base, rad in [
        ("SE_leakymul_miter", "SE_leakymul", .128, runs["SE_leakymul_miter", ABC], -.13),
        ("single_multiplier_ws_miter", "FP_MUL", .502, vbs(runs, "single_multiplier_ws_miter", "UNSAT"), .05),
        ("single_divider_ws_miter", "FP_DIV", .866, vbs(runs, "single_divider_ws_miter", "UNSAT"), .13),
    ]:
        time = runs[bench, RELIC].time
        style = dict(fontsize=6.35, weight="semibold")
        if label == "FP_MUL" and not base.proved:
            label = f"{label} · check open"
            style.update(fontsize=6.15, weight="bold", color="#BE123C", bbox=pill_style(ROSE))
        ax.annotate(label, (time, base.time), xytext=(x, 1.085),
                    textcoords="axes fraction", va="bottom", ha="center", **style,
                    arrowprops=leader(BERRY, rad, shrink_b=1.8))


def sota(runs):
    fig = sheet(70)
    a = panel(fig, 11.8, 13.4, 47.5, 40.4)
    b = panel(fig, 73.4, 13.4, 46.0, 40.4)
    c = panel(fig, 139.1, 13.4, 32.0, 40.4)
    title(a, "(a) Solver-reported UNSAT")
    b.set_title("(b) Head-to-head wall time", loc="left", pad=25)
    fig.text(.736, .924, "(c) Wall time and RelIC peak RSS",
             fontsize=7.1, weight="bold", color=HEADER)
    for ax in (a, b, c):
        style_axes(ax, "y" if ax is a else "x" if ax is c else None)
    log_axis(a, "x", (.05, 4000), (.1, 1, 10, 100, 1000))
    a.set(xlabel="Wall time (s)", ylabel="UNSAT results", ylim=(0, 11.45), yticks=range(0, 11, 2))

    cactus(a, [runs[n, ABC] for n in AUTHOR], GRAY, "--")
    family = []
    for mode, color, ls in zip(BASE, BASE_COLORS, DASHES):
        family.append(cactus(a, [runs[n, mode] for n in AUTHOR], color, ls, .76))
    family.append(cactus(a, [vbs(runs, n, "UNSAT") for n in AUTHOR], INK, "--", 1.24))
    events = sorted({.05, 3600, *(t for curve in family for t in curve)})
    counts = np.array([np.searchsorted(curve, events, side="right") for curve in family])
    a.fill_between(events, counts.min(axis=0), counts.max(axis=0), step="post",
                   color="#FB7185", alpha=.14, lw=0, zorder=1)
    times = cactus(a, [runs[n, RELIC] for n in AUTHOR], TEAL, mark="o", hero=True)
    a.annotate(f"10/10 by ≈{times[-1]:.2f} s", (times[-1], 10), xytext=(23, 8.48),
               va="center", arrowprops=leader(TEAL, -.18), **badge())

    handles = [key(ABC, GRAY, "--")]
    handles += [key(m, col, ls) for m, col, ls in zip(BASE, BASE_COLORS, DASHES)]
    handles += [key("SecIC3 VBS", INK, "--"), Patch(label="SecIC3 envelope", fc="#FB7185", alpha=.28),
                key("RelIC", TEAL, marker="o", lw=2)]
    legend(fig, .970, handles, size=6.1)

    log_axis(b, "x", (.03, 5000), (.1, 1, 10, 100, 1000))
    log_axis(b, "y", (.03, 5000), (.1, 1, 10, 100, 1000))
    b.set(xlabel="RelIC (s)", ylabel="Baseline (s)")
    author_scatter(b, runs)
    legend(fig, .047, [key("Author UNSAT", BLUE, "none", "o"),
                        key("Timeout", BERRY, "none", "v", "white"),
                        key("Custom UNSAT", TEAL, "none", "s"),
                        key("Custom SAT", PURP, "none", "D")], x=.41, size=6.2)
    fig.text(.978, .047, "Filled: VBS  ·  Open: ABC-PDR or timeout", ha="right", va="center", fontsize=6.45,
             family=SERIF, style="italic", color=MUTED)

    legend(fig, .892, [bar_key(ABC, GRAY), bar_key("SecIC3 VBS", INDIGO), bar_key("RelIC", TEAL)],
           x=.855, size=5.85)
    log_axis(c, "x", (.05, 3600), (.1, 1, 10, 100, 1000))
    c.set(xlabel="Wall time (s)", ylim=(len(AUTHOR) - .44, -.53))
    c.set_yticks(range(len(AUTHOR)), list(AUTHOR.values()))
    c.tick_params(axis="y", length=0)
    c.axvline(3600, lw=.58, color=BERRY, ls=":")
    for i, bench in enumerate(AUTHOR):
        best = vbs(runs, bench, "UNSAT")
        for offset, run, color in [(-.24, runs[bench, ABC], GRAY), (0, best, INDIGO),
                                   (.24, runs[bench, RELIC], TEAL)]:
            c.barh(i + offset, run.time - .05, left=.05, height=.195,
                   color=color if run.proved else ROSE, edgecolor=color if run.proved else BERRY, lw=.48,
                   hatch=None if run.proved else "////", zorder=3)
        rss_mib = runs[bench, RELIC].rss_kib / 1024
        c.text(1.132, i, f"{rss_mib:.0f}", transform=c.get_yaxis_transform(), ha="center", va="center",
               fontsize=6.55, color=DARK_GREEN, family=MONO, bbox=pill_style("#F1F5F9"))
    c.text(1.132, -.92, "MiB", transform=c.get_yaxis_transform(), ha="center",
           va="center", fontsize=6.45, color=DARK_GREEN, family=MONO, weight="bold")
    return fig

def frame_profile(ax, traces, bench, mode, run, color, ls, marker):
    trace_id = f"{run.batch}:{bench}:{mode}"
    record = traces[trace_id]
    frames = record["frames"]
    if len(frames) < 10 or record["status"] != run.status:
        raise ValueError(f"Incomplete or inconsistent frame trajectory: {trace_id}")
    depth = [p["f"] for p in frames]
    times = [p["t"] for p in frames]
    if any(f < 0 for f in depth) or any(not math.isfinite(t) or t < 0 for t in times):
        raise ValueError(f"Invalid frame sample: {trace_id}")
    if any(v <= u for u, v in zip(depth, depth[1:])) or any(v < u for u, v in zip(times, times[1:])):
        raise ValueError(f"Nonmonotone frame samples: {trace_id}")

    hero = mode == RELIC
    if hero:
        ax.plot(depth, times, color=GLOW, lw=4.0, alpha=.18, zorder=4)
    ax.plot(depth, times, color=color, ls=ls, lw=1.8 if hero else .95, zorder=5 if hero else 3,
            gid=f"pdr-{bench}-{mode}")
    # The trace counts actual logged PDR frames. Journal depths can use a different counter.
    ax.plot(depth[-1], times[-1], ls="none", marker=marker, color=color, ms=9 if hero else 4.2,
            mfc=color, mec=PAPER, mew=.72, zorder=7 if hero else 4)
    if run.status == "TIMEOUT":
        ax.plot(depth[-1], 3600, ls="none", marker="v", color=color, mfc=PAPER, mec=color,
                mew=.75, clip_on=False, zorder=6)
    return {"series": trace_id, "run_id": run.run_id, "samples": len(depth),
            "last_frame": depth[-1], "last_sample_s": times[-1], "scalar_frames": run.frame,
            "process_wall_s": run.wall_s, "status": run.status}


def ablation(runs, traces):
    fig = sheet(102)
    a = panel(fig, 12.5, 62.5, 75.4, 27.5)
    b = panel(fig, 105, 62.5, 64.6, 27.5)
    title(a, "(a) Cumulative ablation on the 10 author designs")
    title(b, "(b) PAR-2 and unsolved designs")
    modes = [[runs[n, mode] for n in AUTHOR] for mode in STAGES]
    stage_styles = (*DASHES[:5], "-")
    stage_keys = [key(f"A{i} ({flag})" if i < 5 else "A5 (+U, RelIC)", color, ls,
                      marker="o" if i == 5 else None, lw=2 if i == 5 else 1)
                  for i, (flag, color, ls) in enumerate(zip(STAGE_FLAGS, STAGE_COLORS, stage_styles))]
    legend(fig, .971, stage_keys)
    for i, (rs, color, ls) in enumerate(zip(modes, STAGE_COLORS, stage_styles)):
        cactus(a, rs, color, ls, hero=i == 5, area=i == 5, mark="o" if i == 5 else None)
    log_axis(a, "x", (.05, 3600), (.1, 1, 10, 100, 1000))
    a.set(xlabel="Wall time (s)", ylabel="UNSAT results", ylim=(0, 11.65), yticks=range(0, 11, 2))
    style_axes(a)
    a.text(18, 11.05, f"10/10 by ≈{max(r.time for r in modes[-1]):.2f} s", va="center", **badge())

    scores = [sum(r.time if r.proved else 7200 for r in rs) / len(rs) for rs in modes]
    remaining = [sum(not r.proved for r in rs) for rs in modes]
    log_axis(b, "y", (2, 3900), (10, 100, 1000))
    b.set(xlim=(-.45, 5.55), ylabel="Mean PAR-2 (s)")
    b.set_xticks(range(6), [f"A{i}" for i in range(6)])
    b.fill_between(range(6), 2, scores, color=GLOW, alpha=.10, lw=0, zorder=1)
    b.plot(range(6), scores, c=GLOW, lw=3.5, alpha=.18, zorder=3)
    b.plot(range(6), scores, c=TEAL, marker="o", mec=PAPER, mew=.62, ms=4.2, lw=1.55, zorder=4)
    style_axes(b)
    start_score, end_score = round(scores[0]), round(scores[-1], 1)
    b.text(-.21, 1200, f"{start_score:,}", color=DARK_GREEN, fontsize=6.6, weight="bold")
    b.text(5.11, 7.2, f"{end_score:.1f}", color=DARK_GREEN, fontsize=6.6, weight="bold", va="center")
    b.annotate(f"≈{scores[0] / scores[-1]:.0f}× PAR-2 drop",
               (4.56, np.exp(np.interp(4.56, [4, 5], np.log(scores[4:])))), xytext=(2.0, 180),
               va="center", arrowprops=leader(TEAL, .18, shrink_b=1.5), **badge())
    b.yaxis.label.set_color(DARK_GREEN)
    residual = b.twinx()
    residual.set(ylim=(-.18, 5.1), yticks=range(4), ylabel="Unsolved")
    residual.plot(range(6), remaining, c=BERRY, ls="--", marker="s",
                  ms=3.5, mfc="white", mew=.74, lw=.86, zorder=4)
    b.text(.07, .11, "Unsolved A0–A5: " + " / ".join(map(str, remaining)),
           transform=b.transAxes, fontsize=6.05, color=BERRY)
    residual.spines[["top", "left", "bottom"]].set_visible(False)
    residual.tick_params(axis="y", length=2.5, pad=2.1, width=.48, colors=BERRY)
    residual.yaxis.label.set_color(BERRY)
    fig.text(.575, .529, "A2 FP_ADD UNSAT  ·  A4 FP_MUL UNSAT",
             fontsize=6.7, color=MUTED, family=SERIF, style="italic")
    cache = runs["cache_miter", STAGES[4]].time / runs["cache_miter", RELIC].time
    cache_vbs = vbs(runs, "cache_miter", "UNSAT").time / runs["cache_miter", RELIC].time
    fig.text(.575, .492, f"A5 FP_DIV UNSAT  ·  Cache {cache:.0f}× vs A4, {cache_vbs:.0f}× vs VBS",
             fontsize=6.7, color=MUTED, family=SERIF, style="italic")

    profiles = [(ABC, GRAY, "-", "o", "ABC-PDR"),
                ("Sym+Maximal", INDIGO, "-", "o", "SecIC3 Sym+Maximal"),
                ("Sym+AoN", CORAL, ":", "D", "SecIC3 Sym+AoN"),
                (STAGES[3], PURP, "--", "s", "A3"),
                (STAGES[4], SKY, "-.", "P", "A4"),
                (RELIC, TEAL, "-", "*", "RelIC (A5)")]
    mini_keys = [key(label, color, ls, marker, lw=1.8 if mode == RELIC else 1.05)
                 for mode, color, ls, marker, label in profiles]
    mini_keys.append(key("Timeout at budget", GRAY, "none", "v", PAPER))
    legend(fig, .416, mini_keys, x=.530, size=6.2)
    plotted = []
    for i, (bench, name, right, step) in enumerate([
        ("cache_miter", "Cache", 49, 10),
        ("single_adder_ws_miter", "FP_ADD", 43, 10),
        ("single_divider_ws_miter", "FP_DIV", 77, 15),
    ]):
        ax = panel(fig, 12.5 + i * 56.5, 11.3, 53.0, 24.8)
        title(ax, name)
        style_axes(ax)
        ax.set(xlim=(0, right), xticks=range(0, right, step))
        log_axis(ax, "y", (.01, 3600), (.01, .1, 1, 10, 100, 3600))
        ax.axhline(3600, color=BERRY, ls=":", lw=.64)
        if i == 0:
            ax.set_ylabel(r"Cumulative trace time (s)")
        else:
            ax.tick_params(labelleft=False)
        for mode, color, ls, marker, _ in profiles:
            plotted.append(frame_profile(ax, traces, bench, mode, runs[bench, mode], color, ls, marker))
        last = plotted[-1]
        f, t = last["last_frame"], last["last_sample_s"]
        ax.annotate(rf"$F={f}$ · {t:.2f} s", (f, t), xytext=(f + right * .15, .32),
                    va="center", arrowprops=leader(TEAL, -.18, shrink_b=4.8), **badge())
    fig.text(.069, .46, "(c) PDR frame trajectories", fontsize=8.3, weight="bold", va="center", color=HEADER)
    fig.text(.533, .033, r"Logged IC3 frame $f$", fontsize=7.3, ha="center")
    return fig, plotted


FP_ADD = "single_adder_ws_miter"
FP_MUL = "single_multiplier_ws_miter"
FP_DIV = "single_divider_ws_miter"
CACHE = "cache_miter"
SQRT = "ct_sqrt_iter_miter"
MAXIMAL, AON = "Sym+Maximal", "Sym+AoN"
CLAUSE_PROFILES = {
    ABC: ("ABC-PDR", GRAY, "--"),
    MAXIMAL: ("SecIC3 Sym+Maximal", INDIGO, "-"),
    AON: ("SecIC3 Sym+AoN", CORAL, "-"),
    STAGES[3]: ("A3 (+K)", PURP, "-."),
    STAGES[4]: ("A4 (+A)", SKY, (0, (3, 1.6))),
    RELIC: ("RelIC (A5)", TEAL, "-"),
}


def trace_samples(traces, runs, bench, mode):
    run = runs[bench, mode]
    trace_id = f"{run.batch}:{bench}:{mode}"
    record = traces[trace_id]
    frames = record["frames"]
    if (not frames or record["status"] != run.status or
            not math.isclose(min(record["wall_s"], 3600), run.time)):
        raise ValueError(f"Inconsistent clause trajectory: {trace_id}")
    for i, point in enumerate(frames):
        if not isinstance(point["clauses"], int) or point["clauses"] < 0:
            raise ValueError(f"Invalid clause count: {trace_id} at {point['f']}")
        if i and point["f"] <= frames[i - 1]["f"]:
            raise ValueError(f"Invalid frame order: {trace_id}")
    return frames


def clause_end(traces, runs, bench, mode):
    return trace_samples(traces, runs, bench, mode)[-1]


def architecture_evidence(runs):
    signed_tool = (ROOT / "server_pkg" / "tools" / "discover_signed_rel.py").read_text(encoding="utf-8")
    trace_def = next(node for node in ast.parse(signed_tool).body
                     if isinstance(node, ast.FunctionDef) and node.name == "sample_valid_traces")
    trace_count = dict(zip([arg.arg for arg in trace_def.args.args][-len(trace_def.args.defaults):],
                           [ast.literal_eval(default) for default in trace_def.args.defaults]))["n_traces"]
    leaky = [runs[n, m] for n in LEAKY for m in (ABC, *BASE, RELIC)]
    replayed = sum(r.status == "SAT" and r.certificate == "PASS" for r in leaky)
    proved = sum(runs[n, RELIC].proved for n in AUTHOR)
    author_pass = sum(runs[n, RELIC].certificate == "PASS" for n in AUTHOR)
    custom_pass = sum(runs[n, RELIC].certificate == "PASS" for n in SAFE)
    missed = sum(r.status != "SAT" for r in leaky)
    return {
        "trace_count": trace_count,
        "certificates": (author_pass, len(AUTHOR), custom_pass, len(SAFE)),
        "replays": (replayed, len(leaky)),
        "leaky_sat_wall_s": (min(r.time for r in leaky), max(r.time for r in leaky)),
        "bottlenecks": [
            (85.5, 51, "skew", "Cache", "Complemented addresses", "Cross-index relations"),
            (140, 46, "cone", "FP_MUL", "Guarded product update", "Mapped check open"),
            (201.5, 65, "loop", "FP_DIV", "Iterative division feedback", "Joint word relations"),
        ],
        "metrics": [
            (f"{proved}/{len(AUTHOR)}", "Author searches reported UNSAT"),
            (f"{author_pass + custom_pass}/{len(AUTHOR) + len(SAFE)}", "Extended-model invariants accepted"),
            (f"{missed}/{len(leaky)}", "Missed leaks in control runs"),
            (f"{replayed}/{len(leaky)}", "Recorded-input CEX replays"),
        ],
    }


def wide_panel(fig, x, y, w, h):
    width, height = fig.get_size_inches() * 25.4
    return panel(fig, x * width, y * height, w * width, h * height)


def print_note(fig, y, note, *, x=.5, size=8.5):
    fig.text(x, y, note, ha="center", va="center", family=SERIF, style="italic",
             color=MUTED, fontsize=size)


def clause_gradient(ax, upper, lower):
    # Compare only at frames that both configurations actually logged.
    up = {p["f"]: p["clauses"] for p in upper}
    low = {p["f"]: p["clauses"] for p in lower}
    frames = sorted(f for f in up.keys() & low.keys() if min(up[f], low[f]) > 0)
    if len(frames) > 1:
        outer = np.log([up[f] for f in frames])
        inner = np.log([low[f] for f in frames])
        for i in range(16):
            a, b = i / 16, (i + 1) / 16
            color = matplotlib.colors.to_hex((1 - a) * np.array(matplotlib.colors.to_rgb(TEAL))
                                             + a * np.array(matplotlib.colors.to_rgb(CORAL)))
            ax.fill_between(frames, np.exp(inner + a * (outer - inner)),
                            np.exp(inner + b * (outer - inner)), color=color, alpha=.16,
                            where=outer >= inner, lw=0, zorder=1)


def clause_curves(ax, runs, traces, bench, modes, *, ylim, right, xtick, yticks, ylabel=False):
    entries = {}
    for mode in modes:
        frames = trace_samples(traces, runs, bench, mode)
        x = [p["f"] for p in frames]
        y = [p["clauses"] or np.nan for p in frames]
        _, color, dashes = CLAUSE_PROFILES[mode]
        hero = mode == RELIC
        ax.plot(x, y, color=color, ls=dashes, lw=2.6 if hero else 1.55, zorder=4 if hero else 3,
                gid=f"clauses-{bench}-{mode}")
        endpoint = x[-1], y[-1]
        if hero:
            ax.plot(*endpoint, color=GLOW, marker="o", ms=17, alpha=.23, zorder=5)
            ax.plot(*endpoint, color=DARK_GREEN, marker="*", ms=13, mec=PAPER, mew=.8, zorder=6)
        if runs[bench, mode].status == "TIMEOUT":
            ax.plot(*endpoint, color=CORAL, marker="v", ms=6.6, mfc=PAPER, mec=color, mew=1.0, zorder=5)
        entries[mode] = {"last_frame": x[-1], "clauses": int(y[-1]), "samples": len(x),
                         "status": runs[bench, mode].status}
    log_axis(ax, "y", ylim, yticks)
    ax.set(xlim=(-.5, right), xticks=range(0, right, xtick), xlabel=r"Logged frame $f$")
    if ylabel:
        ax.set_ylabel("Active clauses")
    style_axes(ax)
    ax.tick_params(labelsize=8)
    return entries


def clause_endpoints(fig, x, y, entries, *, size=9, step=.043, labels=None):
    fig.text(x, y, "LAST LOGGED", fontsize=size - .6, color=MUTED, family=MONO,
             va="center")
    for i, (mode, row) in enumerate(entries.items(), 1):
        name, color, _ = CLAUSE_PROFILES[mode]
        name = (labels or {}).get(mode, name.removeprefix("SecIC3 "))
        yy = y - i * step
        emphasis = mode == RELIC
        suffix = " ∇" if row["status"] == "TIMEOUT" else ""
        fig.text(x, yy, name + suffix, fontsize=size, color=color, weight="bold", va="center")
        fig.text(x, yy - step * .42, f"{row['clauses']:,}  /  F{row['last_frame']}",
                 color=DARK_GREEN if emphasis else INK, fontsize=size - .5,
                 family=MONO, va="center", weight="bold" if emphasis else "normal")


def log_bar(ax, row, run, *, floor, height, fill, hero=False):
    timeout = not run.proved
    if hero:
        ax.barh(row, run.time - floor, left=floor, height=height, color=GLOW, ec=GLOW,
                lw=4, alpha=.19, zorder=2)
    ax.barh(row, run.time - floor, left=floor, height=height,
            color=ROSE if timeout else fill, ec=BERRY if timeout else PAPER,
            hatch="////" if timeout else None, lw=.65, zorder=3)


def generalization(fig, runs, traces, evidence):
    a = wide_panel(fig, .088, .086, .254, .350)
    b = wide_panel(fig, .405, .086, .217, .350)
    c = wide_panel(fig, .679, .086, .212, .350)
    ordered = sorted((ABC, *BASE, RELIC), key=lambda m: (runs[SQRT, m].time, m))
    title(a, "(d) ct_sqrt_iter · nine solver modes")
    log_axis(a, "x", (2.5, 14500), (3, 10, 100, 1000, 3600))
    a.set(xlabel="Wall time (s)", ylim=(8.66, -.62))
    a.set_yticks(range(len(ordered)), ["RelIC" if m == RELIC else m for m in ordered])
    style_axes(a, "x")
    a.tick_params(labelsize=8, axis="both")
    a.tick_params(axis="y", length=0)
    for i, mode in enumerate(ordered):
        run = runs[SQRT, mode]
        log_bar(a, i, run, floor=2.5, height=.73,
                fill=TEAL if mode == RELIC else GRAY if mode == ABC else INDIGO, hero=mode == RELIC)
        runtime = f"{run.time:.2f}" if run.time < 10 else f"{run.time:.2f}".rstrip("0").rstrip(".")
        a.text(run.time * 1.105, i, f"{runtime} s" if run.proved else f"{run.time:g} s TO",
               color=DARK_GREEN if mode == RELIC else CORAL if not run.proved else INK,
               fontsize=8.2, family=MONO, va="center", weight="bold" if mode == RELIC else "normal",
               bbox=dict(facecolor=SHELL, edgecolor="none", pad=.25))
    time = runs[SQRT, RELIC].time
    a.text(.965, .985, f"{vbs(runs, SQRT, 'UNSAT').time / time:.2f}× vs Sym+Maximum"
                       f"\n{runs[SQRT, AON].time / time:.0f}× vs Sym+AoN",
           transform=a.transAxes, ha="right", va="top", linespacing=1.3, **badge())

    title(b, "(e) Custom safe miters · wall time")
    companions = ("ct_mac_pipe_miter", "ct_gf_round_miter", "dualrail_spad_miter")
    colors = (GRAY, INDIGO, CORAL, TEAL)
    legend(fig, .467, [bar_key(name, color) for name, color in
                      zip((ABC, "SecIC3 VBS", "SecIC3 worst", "RelIC"), colors)],
           x=.513, size=7.6)
    b.set(xlim=(-.58, 2.58), ylim=(0, 3.15), ylabel="Wall time (s)", yticks=[0, .5, 1, 1.5, 2, 2.5, 3])
    b.set_xticks(range(len(companions)), [n.removesuffix("_miter") for n in companions])
    style_axes(b)
    b.tick_params(labelsize=7.8)
    companion_data = {}
    for i, bench in enumerate(companions):
        series = [runs[bench, ABC], vbs(runs, bench, "UNSAT"),
                  max((runs[bench, mode] for mode in BASE), key=lambda r: r.time), runs[bench, RELIC]]
        if not all(r.proved for r in series):
            raise ValueError(f"Expected solved custom runs for the grouped bars: {bench}")
        for dx, run, color in zip((-.30, -.10, .10, .30), series, colors):
            b.bar(i + dx, run.time, width=.183, color=color, ec=PAPER, lw=.5, zorder=3)
        companion_data[bench] = [r.time for r in series]

    title(c, "(f) ct_sqrt_iter · active clauses")
    modes = (ABC, MAXIMAL, AON, RELIC)
    result = clause_curves(c, runs, traces, SQRT, modes, ylim=(20, 44000), right=36, xtick=8,
                           yticks=(100, 1000, 10000), ylabel=True)
    end = result[RELIC]
    ratio = result[AON]["clauses"] / end["clauses"]
    c.annotate(f"{ratio:.1f}× fewer clauses", (end["last_frame"], end["clauses"]),
               xytext=(.59, .22), textcoords="axes fraction", va="center",
               arrowprops=leader(TEAL, .22, shrink_b=6), **badge())
    clause_endpoints(fig, .905, .413, result, size=8.4, step=.061)
    passed, total = evidence["replays"]
    lo, hi = evidence["leaky_sat_wall_s"]
    print_note(fig, .024, f"{passed}/{total} exact recorded-input CEX replays passed. "
               f"Process wall time: {lo:.2f}–{hi:.2f} s", size=9.15)
    return {"sqrt_solver_wall_s": {m: runs[SQRT, m].time for m in ordered},
            "sqrt_timeouts": [m for m in ordered if runs[SQRT, m].status == "TIMEOUT"],
            "sqrt_clauses": result, "sqrt_clause_ratio": ratio,
            "other_safe_wall_s_abc_vbs_worst_relic": companion_data}


def clauses_and_generalization(runs, traces, evidence):
    fig = plt.figure(figsize=(14, 7.8), facecolor=ALABASTER)
    legend(fig, .972, [key(name, color, ls, marker="*" if mode == RELIC else None,
                          lw=2.5 if mode == RELIC else 1.4)
                      for mode, (name, color, ls) in CLAUSE_PROFILES.items()] +
           [key("3600 s timeout", CORAL, "none", "v", PAPER)], size=9.0)
    results = {}
    for i, (bench, ablated, reference, right, tick) in enumerate([
        (FP_ADD, STAGES[4], ABC, 42, 8),
        (FP_DIV, STAGES[3], ABC, 77, 15),
        (CACHE, STAGES[4], AON, 48, 10),
    ]):
        x = .055 + i * .318
        ax = wide_panel(fig, x, .551, .220, .342)
        ax.set_title(f"({chr(97 + i)}) {AUTHOR[bench]} · per-frame active clauses",
                     loc="left", fontsize=10, pad=5)
        modes = (ABC, MAXIMAL, AON, ablated, RELIC)
        ends = clause_curves(ax, runs, traces, bench, modes, ylim=(1, 210000), right=right,
                             xtick=tick, yticks=(10, 100, 1000, 10000, 100000), ylabel=(i == 0))
        upper = trace_samples(traces, runs, bench, reference)
        lower = trace_samples(traces, runs, bench, RELIC)
        clause_gradient(ax, upper, lower)
        lf, lc = lower[-1]["f"], lower[-1]["clauses"]
        ratio = upper[-1]["clauses"] / lc
        placements = ((.43, .93), (.53, .95), (.44, .92))
        note = (f"{math.floor(ratio)}× vs Sym+AoN\n"
                f"{math.floor(ends[MAXIMAL]['clauses'] / lc)}× vs Sym+Maximal"
                if bench == CACHE else f"{math.floor(ratio)}× fewer clauses")
        ax.annotate(note, (lf, lc), xytext=placements[i],
                    textcoords="axes fraction", va="center", arrowprops=leader(TEAL, .13, shrink_b=7),
                    **badge())
        clause_endpoints(fig, x + .228, .862, ends, size=8.45, step=.056,
                         labels={STAGES[3]: "A3 (+K)", STAGES[4]: "A4 (+A)"})
        results[bench] = {"series": ends, "comparison": reference, "ratio": ratio}
    return fig, {"author": results, "custom": generalization(fig, runs, traces, evidence)}


COUNTERS = re.compile(r"\bPruned=(?P<pruned>\d+)\b.*?\bACCC=(?P<accc>\d+)\(w=\d+,mux=(?P<mux>\d+)\)"
                      r"\s+WGfp=\d+/\d+\(\+(?P<word_gfp>\d+)\)")


def aiger_header(path, expected_hash):
    digest = sha256()
    with path.open("rb") as stream:
        head = stream.readline(256)
        digest.update(head)
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != expected_hash:
        raise ValueError(f"AIGER SHA-256 disagrees with the Plan A journal: {path}")
    fields = head.split()
    if len(fields) < 6 or fields[0] not in (b"aig", b"aag"):
        raise ValueError(f"Invalid AIGER header: {path}")
    return int(fields[3]), int(fields[5])


def load_sizes(runs, cache):
    path = EXP / "augmentation_stats_8bench.json"
    sizes = read_json(path)
    sources = [path]
    for bench, row in sizes.items():
        row["source"] = "Local AIGER metadata"
        for key, label in [("L", "latch"), ("A", "and")]:
            exact = 100 * (row[f"new_{key}"] - row[f"orig_{key}"]) / row[f"orig_{key}"]
            if abs(exact - row[f"{label}_overhead_pct"]) > .011:
                raise ValueError(f"Inconsistent augmentation count for {bench}")
    server_sizes_path = ROOT / "experiments" / "server_planA" / "results" / "aiger_sizes.json"
    if server_sizes_path.is_file():
        raw_srv = read_json(server_sizes_path)
        sources.append(server_sizes_path)
        for bench in AUTHOR:
            orig_k = f"server_pkg/aig_cache/{bench}/original.aig"
            aug_k = f"server_pkg/aig_cache/{bench}/rel_aug.aig"
            if orig_k in raw_srv and aug_k in raw_srv:
                sizes[bench] = {
                    "orig_L": int(raw_srv[orig_k]["L"]),
                    "orig_A": int(raw_srv[orig_k]["A"]),
                    "new_L": int(raw_srv[aug_k]["L"]),
                    "new_A": int(raw_srv[aug_k]["A"]),
                    "source": "Plan A server AIGER headers",
                }
    if cache is not None:
        if not cache.is_dir():
            raise ValueError(f"AIGER cache does not exist: {cache}")
        for bench in AUTHOR:
            original, extended = [cache / bench / f for f in ("original.aig", "rel_aug.aig")]
            if not (original.is_file() and extended.is_file()):
                continue
            fields = {}
            for path, prefix, mode in [(original, "orig", ABC), (extended, "new", RELIC)]:
                latches, ands = aiger_header(path, runs[bench, mode].aig_sha256)
                fields.update({f"{prefix}_L": latches, f"{prefix}_A": ands})
                sources.append(path)
            sizes[bench] = {**fields, "source": "Plan A AIGER headers (SHA-256 matched)"}
    for bench, row in sizes.items():
        receipt_latches = runs[bench, RELIC].certificate_latches
        if row["source"] == "Local AIGER metadata" and receipt_latches is not None and receipt_latches != row["new_L"]:
            raise ValueError(f"Augmented latch metadata conflicts with the certificate for {bench}")
        row.update({label: 100 * (row[f"new_{key}"] - row[f"orig_{key}"]) / row[f"orig_{key}"]
                    for key, label in (("L", "latch_overhead_pct"), ("A", "and_overhead_pct"))})
    return sizes, sources


def _fmt_latches(n):
    return f"{n / 1000:.1f}k" if n >= 1000 else str(n)


def scaling_axes(fig, runs, sizes):
    known = sorted(sizes, key=lambda n: sizes[n]["orig_L"])
    missing = [n for n in AUTHOR if n not in sizes]
    x, y, w = .054, .418, .326
    a = wide_panel(fig, x, y, w, .384)
    m = wide_panel(fig, x, .165, w, .162)
    legend(fig, .849, [bar_key(ABC, GRAY), bar_key("SecIC3 VBS", INDIGO),
                       bar_key("RelIC", TEAL), Patch(fc=ROSE, ec=CORAL, hatch="////", label="Timeout")],
           x=.217, size=7.85)
    fig.text(x, .910, "(a) Circuit scale · runtime and peak RSS", weight="bold",
             fontsize=10.7, color=HEADER)
    peak = {n: {mode: runs[n, mode].rss_kib / 1024 for mode in (ABC, RELIC)} for n in AUTHOR}
    xs = np.arange(len(known), dtype=float)
    short_names = {
        "gcd_miter": "GCD", "rsa_modexp_miter": "RSA", "single_adder_ws_miter": "FP_A",
        "single_multiplier_ws_miter": "FP_M", "multiplier_miter": "Mul", "cache_miter": "Cache",
        "single_divider_ws_miter": "FP_D", "SE_leakymul_miter": "SE_lm",
        "sodor5_miter_clean": "Sodor", "rocket_clean": "Rocket",
    }
    tick_labels = [f"{short_names.get(n, AUTHOR[n])}\n({_fmt_latches(sizes[n]['orig_L'])})" for n in known]
    for ax in (a, m):
        ax.set_xlim(-.58, len(known) - .42)
        ax.set_xticks(xs)
    a.tick_params(labelbottom=False)
    m.set_xticklabels(tick_labels, fontsize=6.55, linespacing=1.08)
    m.set_xlabel("Designs ordered by original AIGER latches", labelpad=4)
    a.set_ylabel("Wall time (s)")
    m.set_ylabel("Peak RSS (MiB)")

    full_rss = max(value for row in peak.values() for value in row.values())
    rss_ticks = [v for v in (30, 100, 300, 1000) if v < full_rss * 1.26]
    log_axis(a, "y", (.10, 6800), (.1, 1, 10, 100, 1000, 3600))
    log_axis(m, "y", (15, full_rss * 1.32), rss_ticks)
    style_axes(a)
    style_axes(m)
    a.axhline(3600, color=CORAL, lw=.8, ls=":")
    a.axhline(10, color=TEAL, lw=.65, ls=":", alpha=.55)
    for offset, mode, color in [(-.27, ABC, GRAY), (0.0, "VBS", INDIGO), (.27, RELIC, TEAL)]:
        group_runs = [vbs(runs, n, "UNSAT") if mode == "VBS" else runs[n, mode] for n in known]
        for pos, run in zip(xs + offset, group_runs):
            censored = not run.proved
            a.bar(pos, max(run.time, .12) - .10, width=.24, bottom=.10,
                  color=ROSE if censored else color,
                  ec=CORAL if censored else PAPER,
                  hatch="////" if censored else None, lw=.45, zorder=3)
    for pos, n in zip(xs, known):
        m.bar(pos - .19, peak[n][ABC] - 15, width=.35, bottom=15, color=GRAY, ec=PAPER, lw=.38, zorder=3)
        m.bar(pos + .19, peak[n][RELIC] - 15, width=.35, bottom=15, color=TEAL, ec=PAPER, lw=.38, zorder=3)
    a.text(.98, .92, "RelIC: ≤ 8.67 s", transform=a.transAxes,
           ha="right", va="top", fontsize=7.5, color=DARK_GREEN, weight="bold", bbox=pill_style(GREEN), zorder=6)
    count = sum(row[RELIC] < 140 for row in peak.values())
    fig.text(x + .001, .368, f"RelIC <140 MiB on {count}/{len(peak)} designs",
             weight="bold", color=DARK_GREEN, fontsize=8.7, va="center")
    legend(fig, .354, [bar_key(ABC, GRAY), bar_key("RelIC", TEAL)], x=.322, size=7.55)
    return {"ordered_with_latch_metadata": known, "missing_original_sizes": missing, "peak_rss_mib": peak,
            "relic_under_140_mib": count,
            "abc_timeouts": [n for n in AUTHOR if not runs[n, ABC].proved],
            "sec_vbs_timeouts": [n for n in AUTHOR if not vbs(runs, n, "UNSAT").proved]}


def observer_bars(fig, sizes):
    b = wide_panel(fig, .452, .140, .166, .662)
    fig.text(.452, .910, "(b) Pure-AIGER observer footprint", weight="bold",
             fontsize=10.7, color=HEADER)
    legend(fig, .849, [bar_key("Latches", SKY), bar_key("AND gates", AMBER)], x=.527, size=8.25)
    socs = {"sodor5_miter_clean", "SE_leakymul_miter", "rocket_clean"}
    order = sorted(AUTHOR, key=lambda n: (n in socs, sizes.get(n, {}).get("orig_L", math.inf)))
    b.set(xlim=(0, 44), ylim=(len(order) - .37, -.58), xlabel="Verification model growth (%)",
          xticks=(0, 10, 20, 30, 40))
    b.set_yticks(range(len(order)), [AUTHOR[n] for n in order])
    b.tick_params(axis="y", length=0, labelsize=8.2)
    style_axes(b, "x")
    b.axhspan(len(order) - len(socs) - .48, len(order) - .44, color=GREEN, ec="none", zorder=0)
    for i, bench in enumerate(order):
        if bench not in sizes:
            b.text(2, i, "Size pair unavailable", fontsize=8.35, color=MUTED, va="center",
                   family=SERIF, style="italic", bbox=pill_style(GREEN))
            continue
        for offset, field, color in [(-.19, "latch_overhead_pct", SKY), (.19, "and_overhead_pct", AMBER)]:
            value = sizes[bench][field]
            b.barh(i + offset, value, height=.365, color=color, ec=PAPER, lw=.55, zorder=3)
            b.text(value + .75, i + offset, f"{value:.2f}%", va="center", color=INK,
                   fontsize=7.55, family=MONO,
                   bbox=dict(facecolor=GREEN if bench in socs else SHELL, edgecolor="none", pad=.3))
    return order


def compression_bars(fig, runs, traces):
    c = wide_panel(fig, .689, .140, .203, .662)
    fig.text(.652, .910, "(c) Proof-state compression and mechanisms",
             weight="bold", fontsize=10.7, color=HEADER)
    legend(fig, .849, [bar_key(ABC, GRAY), bar_key("Selected SecIC3", INDIGO),
                       bar_key("RelIC", TEAL), Patch(fc=ROSE, ec=CORAL, hatch="////", label="Timeout")],
           x=.817, size=8.2)
    benches = (FP_ADD, FP_DIV, FP_MUL, CACHE, "gcd_miter", "multiplier_miter", "rocket_clean",
               "SE_leakymul_miter")
    log_axis(c, "x", (3, 135000), (10, 100, 1000, 10000, 100000))
    c.set(ylim=(len(benches) - .43, -.57), xlabel="Active clauses at last logged frame (log scale)")
    c.set_yticks(range(len(benches)), [AUTHOR[n] for n in benches])
    c.tick_params(axis="y", length=0, labelsize=8.1)
    style_axes(c, "x")
    series = {}
    for i, bench in enumerate(benches):
        sec = min((MAXIMAL, AON), key=lambda mode: (not runs[bench, mode].proved, runs[bench, mode].time,
                  clause_end(traces, runs, bench, mode)["clauses"]))
        modes = (ABC, sec, RELIC)
        active = {mode: clause_end(traces, runs, bench, mode)["clauses"] for mode in modes}
        counters = COUNTERS.search(runs[bench, RELIC].mechanisms)
        if not counters:
            raise ValueError(f"Missing RelIC mechanism counters in the Plan A journal: {bench}")
        counts = {k: int(v) for k, v in counters.groupdict().items()}
        for offset, mode, color in zip((-.26, 0, .26), modes, (GRAY, INDIGO, TEAL)):
            censored = runs[bench, mode].status == "TIMEOUT"
            c.barh(i + offset, active[mode] - 3, left=3, height=.249,
                   color=ROSE if censored else color, ec=CORAL if censored else PAPER,
                   hatch="////" if censored else None, lw=.55, zorder=3)
        count = active[RELIC]
        c.text(count / 1.12, i + .26, f"{count:,}", ha="right", va="center", color=PAPER,
               fontsize=7.05, family=MONO, weight="bold", zorder=4,
               bbox=dict(facecolor=TEAL, edgecolor="none", pad=.18))
        reference = max((ABC, sec), key=active.get)
        ratio = active[reference] / active[RELIC]
        if ratio < 1:
            comparison, tint = f"{1 / ratio:.1f}× more", CORAL
        elif ratio >= 10:
            comparison, tint = f"{math.floor(ratio):,}× fewer", DARK_GREEN
        else:
            comparison, tint = f"{ratio:.1f}× fewer", DARK_GREEN
        c.text(1.037, i, comparison, transform=c.get_yaxis_transform(), va="center",
               fontsize=8.05, color=tint, weight="bold")
        series[bench] = {"active_clauses": active, "reference": reference, "ratio": ratio, **counts}
    return series


def scalability_and_mechanisms(runs, traces, sizes):
    fig = plt.figure(figsize=(14.2, 5.6), facecolor=ALABASTER)
    scaling = scaling_axes(fig, runs, sizes)
    order = observer_bars(fig, sizes)
    clauses = compression_bars(fig, runs, traces)
    size_note = ("AIGER sizes from local metadata where available. The shaded band groups the large-design batch."
                 if any(s["source"] == "Local AIGER metadata" for s in sizes.values())
                 else "Original and augmented AIGER headers match the archived evaluation input hashes.")
    print_note(fig, .035, size_note, x=.325, size=8.05)
    return fig, {"scaling": scaling, "observer_order": order, "aiger_sizes": sizes, "clauses": clauses}


def stroke_paths(fig):
    """Collect visible path strokes in display coordinates and their clip regions."""
    for ax in fig.axes:
        tick_lines = [] if not ax.axison else [
            line for axis in (ax.xaxis, ax.yaxis) for tick in axis.get_major_ticks()
            for line in (tick.gridline, tick.tick1line, tick.tick2line)
        ]
        for line in [*ax.lines, *tick_lines]:
            if (line.get_visible() and line.get_gid() != "paper-grid" and
                    line.get_linestyle() not in (None, "", "None", "none", " ")):
                yield (line.get_transform().transform_path(line.get_path()), line.get_clip_box(),
                       line.get_label() if line.get_label() and not line.get_label().startswith("_") else "line",
                       line.get_zorder(), ax)
        patches = [*ax.patches, *(artist.arrow_patch for artist in ax.texts
                    if getattr(artist, "arrow_patch", None) is not None)]
        if ax.axison:
            patches.extend(ax.spines.values())
        for patch in patches:
            if patch.get_visible() and patch.get_linewidth() and patch.get_edgecolor()[-1]:
                yield (patch.get_transform().transform_path(patch.get_path()), patch.get_clip_box(),
                       type(patch).__name__, patch.get_zorder(), ax)
        for coll in ax.collections:
            if not coll.get_visible() or not np.any(coll.get_linewidths()):
                continue
            for path in coll.get_paths():
                yield (coll.get_transform().transform_path(path), coll.get_clip_box(),
                       "collection", coll.get_zorder(), ax)


def stroke_subpaths(path):
    """Flatten Béziers and use the actual closing point of each stroked subpath."""
    points = []
    for point, code in path.iter_segments(curves=False, simplify=False):
        if code == VectorPath.MOVETO:
            if len(points) > 1:
                yield VectorPath(points)
            points = [point]
        elif code == VectorPath.LINETO:
            points.append(point)
        elif code == VectorPath.CLOSEPOLY:
            points.append(points[0])
    if len(points) > 1:
        yield VectorPath(points)


def audit_figure(fig):
    """Measure text, clipping and vector-stroke intersections at export resolution."""
    fig.canvas.draw()
    canvas, renderer = fig.bbox, fig.canvas.get_renderer()
    labels, overlaps, clipping, crossings = [], [], [], []
    tolerance = .3  # Fractional raster pixels at 300 dpi.
    for artist in fig.findobj(Text):
        label = artist.get_text()
        if not artist.get_visible() or not label.strip():
            continue
        extent = Text.get_window_extent(artist, renderer)
        if not np.isfinite(extent.extents).all() or not extent.width or not extent.height:
            continue
        labels.append((label, extent, artist))
        clip = artist.get_clip_box() if artist.get_clip_on() else None
        frame = Bbox.intersection(canvas, clip) if clip is not None else canvas
        if frame is None or (extent.x0 < frame.x0 - tolerance or extent.y0 < frame.y0 - tolerance or
                             extent.x1 > frame.x1 + tolerance or extent.y1 > frame.y1 + tolerance):
            clipping.append(label)
    for (an, a, _), (bn, b, _) in combinations(labels, 2):
        overlap = Bbox.intersection(a, b)
        if overlap is not None and min(overlap.width, overlap.height) > tolerance:
            overlaps.append([an, bn])
    for path, clip, label, zorder, ax in stroke_paths(fig):
        segments = [(part, part.get_extents()) for part in stroke_subpaths(path)]
        for name, bounds, artist in labels:
            bg = artist.get_bbox_patch()
            if (bg is not None and artist.axes is ax and artist.get_zorder() > zorder
                    and bg.get_facecolor()[-1] == 1):
                continue
            # Ignore the empty edge around the metrics box caused by font side bearings.
            inner = bounds.padded(-.8)
            visible = Bbox.intersection(inner, clip) if clip is not None else inner
            if visible and visible.width > 0 and visible.height > 0 and any(
                extent.overlaps(visible) and part.intersects_bbox(visible, filled=False)
                for part, extent in segments
            ):
                crossings.append({"text": name, "stroke": label})
    return {
        "width_mm": round(fig.get_figwidth() * 25.4, 3), "height_mm": round(fig.get_figheight() * 25.4, 3), "dpi": DPI,
        "text_count": len(labels), "minimum_text_pt": min(artist.get_fontsize() for _, _, artist in labels),
        "overlap_count": len(overlaps), "overlaps": overlaps,
        "clipped_text_count": len(clipping), "clipped_text": clipping,
        "text_line_crossing_count": len(crossings), "text_line_crossings": crossings,
    }


def collect_figures(server_dir, aig_cache=None):
    runs, ric, traces, sources = load_server(server_dir)
    sizes, metadata_sources = load_sizes(runs, aig_cache)
    overview = architecture_evidence(runs)
    ablation_fig, plotted = ablation(runs, traces)
    clauses_fig, clauses_audit = clauses_and_generalization(runs, traces, overview)
    scalability_fig, scalability_audit = scalability_and_mechanisms(runs, traces, sizes)
    figures = {
        "fig01_relic_architecture_overview": relic_architecture(overview),
        "fig02_relic_datapath_engine": relic_datapath(),
        "fig03_server_3600s_sota": sota(runs),
        "fig04_ablation_and_trajectories": ablation_fig,
        "fig05_clause_explosion_and_generalization": clauses_fig,
        "fig06_scalability_and_mechanisms": scalability_fig,
    }
    sources.extend((*metadata_sources, ROOT / "docs" / "THEORY_AND_DESIGN.md",
                    ROOT / "server_pkg" / "tools" / "discover_signed_rel.py"))
    evidence = {
        "data_sources": [Path(os.path.relpath(p, ROOT)).as_posix() if p.drive == ROOT.drive
                         else p.as_posix() for p in sources],
        "layout_references": {
            "fig01–02": {
                "layout": "Wired subcircuits, stage boundaries and feedback routes.",
                "references": [
                    "TCJAP Integration Fig. 1 and JARL Integration Fig. 1 (local academic reference pack)",
                    "B’MOJO (NeurIPS 2024) Fig. 10, p. 23",
                ],
            },
            "fig03–04": {
                "layout": "Completed-design staircase and curved comparison callouts.",
                "references": ["TCJAP Integration Fig. 2", "REPA (ICLR 2025) Fig. 1, p. 1"],
            },
            "fig05–06": {
                "layout": "Repeated trajectory panels and aligned, directly labeled comparison bars.",
                "references": ["JARL Integration Figs. 2–4"],
            },
        },
        "matrix_cells": len(runs),
        "ric3_cells": len(ric),
        "frame_trace_records": len(traces),
        "frame_trace_nonempty_records": sum(bool(record["frames"]) for record in traces.values()),
        "fig01_checks": overview,
        "fig04_rendered_trajectories": len(plotted),
        "fig04_minimum_frame_samples": min(row["samples"] for row in plotted),
        "fig04_trajectory_series": plotted,
        "fig05_checks": clauses_audit,
        "fig06_checks": scalability_audit,
        "author_relic_certificates": {AUTHOR[n]: runs[n, RELIC].certificate for n in AUTHOR},
    }
    return figures, evidence


def save_figures(figures, folder):
    for name, fig in figures.items():
        for suffix, metadata in (("pdf", {"CreationDate": None}), ("png", None), ("svg", {"Date": None})):
            fig.savefig(folder / f"{name}.{suffix}", dpi=DPI, metadata=metadata, facecolor=fig.get_facecolor())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server-dir", type=Path, default=DEFAULT_SERVER,
                        help="Plan A root or results directory containing the run journals")
    parser.add_argument("--out-dir", type=Path, default=OUT,
                        help="Output folder (default: paper_figures)")
    parser.add_argument("--aig-cache", type=Path,
                        help="Optional Plan A aig_cache with the original and augmented AIGER files")
    args = parser.parse_args()
    configure_fonts()
    figures, audit = collect_figures(args.server_dir.resolve(), args.aig_cache.resolve() if args.aig_cache else None)
    audit["figures"] = {name: audit_figure(fig) for name, fig in figures.items()}
    passed = True
    for name, check in audit["figures"].items():
        print(f"{name}.{{pdf,png,svg}}  |  {check['overlap_count']} overlaps, {check['clipped_text_count']} clipped, "
              f"{check['text_line_crossing_count']} text-line crossings")
        if any(check[k] for k in ("overlap_count", "clipped_text_count", "text_line_crossing_count")):
            passed = False
            print(json.dumps(check, ensure_ascii=False))
    if not passed:
        parser.exit(1, "Figure audit failed\n")

    # Replace only the named outputs in the requested directory.
    folder = args.out_dir.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".relic-export-", dir=folder) as export:
        stage = Path(export)
        save_figures(figures, stage)
        (stage / "figure_audit.json").write_text(json.dumps(audit, indent=2, ensure_ascii=False) + "\n",
                                                encoding="utf-8")
        for path in stage.iterdir():
            path.replace(folder / path.name)
    proof = audit["fig01_checks"]
    cert = proof["certificates"]
    print(f"Plan A: {audit['matrix_cells']} matrix cells, {audit['frame_trace_records']} frame traces, "
          f"{cert[0]}/{cert[1]} author and {cert[2]}/{cert[3]} custom-safe invariant checks passed, "
          f"{proof['replays'][0]}/{proof['replays'][1]} exact CEX replays passed.")
    print(f"AIGER size pairs: {len(audit['fig06_checks']['aiger_sizes'])}/{len(AUTHOR)}. "
          f"Missing original sizes: {', '.join(audit['fig06_checks']['scaling']['missing_original_sizes']) or 'none'}.")
    plt.close("all")
    MPL_CACHE.cleanup()


if __name__ == "__main__":
    main()

