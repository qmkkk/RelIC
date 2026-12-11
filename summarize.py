#!/usr/bin/env python3
"""Summarize a completed matrix using wall time and PAR-2 in seconds."""

import argparse
import csv
import json
import math
import sys
from pathlib import Path
from statistics import mean

from matrix_data import ROOT, SOLVED, result_rows


def read_matrix(results):
    plan = json.loads(results.with_name("matrix.json").read_text(encoding="utf-8"))
    rows = result_rows(results)
    jobs = plan["jobs"]
    expected = {job["run_id"] for job in jobs}
    missing, extra = expected - rows.keys(), rows.keys() - expected
    if not expected or len(expected) != len(jobs) or missing or extra:
        raise ValueError(f"Expected a complete matrix with unique runs ({len(missing)} missing, {len(extra)} extra)")
    for job in jobs:
        row = rows[job["run_id"]]
        if any(row.get(key) != value for key, value in job.items()):
            raise ValueError(f"Result differs from the saved matrix for {job['run_id']}")
        elapsed = row["wall_s"]
        if not math.isfinite(elapsed) or elapsed < 0:
            raise ValueError(f"Invalid wall time for {row['run_id']}")
    return [rows[job["run_id"]] for job in jobs]


def virtual_best(rows):
    slots = {}
    for row in rows:
        slot = row["benchmark"], row["seed"], row["repeat"]
        slots.setdefault(slot, []).append(row)
    if len({len(candidates) for candidates in slots.values()}) > 1:
        raise ValueError("Virtual best needs the same configs in each benchmark/seed/repeat slot")
    return [min(candidates, key=lambda row: (row["status"] not in SOLVED, row["wall_s"], row["config"]))
            for candidates in slots.values()]


def build_tables(rows):
    by_config, by_group = {}, {}
    for row in rows:
        by_config.setdefault((row["group"], row["config"]), []).append(row)
        by_group.setdefault(row["group"], []).append(row)
    series = [(group, name, "config", selected) for (group, name), selected in by_config.items()]
    series.extend((group, f"Virtual best ({group})", "virtual_best", virtual_best(selected))
                  for group, selected in by_group.items())
    scores, best_times, curves = [], [], []
    for group, name, kind, selected in series:
        solved = [row for row in selected if row["status"] in SOLVED]
        scores.append((group, name, kind, len(selected), len(solved),
                       sum(row["status"] == "SAT" for row in solved),
                       sum(row["status"] == "UNSAT" for row in solved),
                       mean(row["wall_s"] if row["status"] in SOLVED else 2 * row["timeout_s"] for row in selected)))
        curves.append((name, kind, sorted(row["wall_s"] for row in solved)))
        for benchmark in dict.fromkeys(row["benchmark"] for row in selected):
            candidates = [row for row in solved if row["benchmark"] == benchmark]
            best = min(candidates, key=lambda row: row["wall_s"], default=None)
            best_times.append((benchmark, group, name, kind, len(candidates),
                               best["wall_s"] if best else None, best["config"] if best else None,
                               best["status"] if best else None, best["seed"] if best else None,
                               best["repeat"] if best else None))
    return scores, best_times, curves


def table_csv(path, fields, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(fields)
        writer.writerows(rows)


def table_markdown(fields, rows):
    def render(value):
        if value is None:
            return "—"
        return f"{value:.3f}" if isinstance(value, float) else str(value)

    lines = ["| " + " | ".join(fields) + " |", "| " + " | ".join(["---"] * len(fields)) + " |"]
    lines.extend("| " + " | ".join(map(render, row)) + " |" for row in rows)
    return "\n".join(lines)


def cactus(path, curves):
    try:
        import matplotlib
    except ImportError:
        print(f"Warning: matplotlib not installed; skipping {path.name}", file=sys.stderr)
        return

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(10, 5.5), constrained_layout=True)
    for name, kind, times in curves:
        if not times:
            continue
        weight = 2.5 if kind == "virtual_best" else 1.1
        line_style = "--" if kind == "virtual_best" else "-"
        ax.step(range(1, len(times) + 1), times, where="post", label=name,
                linestyle=line_style, linewidth=weight, marker=".", markersize=3)
    ax.set(xlabel="Solved benchmark / seed / repeat slots", ylabel="Wall time (s)", xlim=(0, None), ylim=(0, None))
    ax.grid(alpha=0.22)
    if ax.lines:
        ax.legend(loc="upper left", bbox_to_anchor=(1, 1), frameon=False)
    else:
        ax.text(0.5, 0.5, "No solved runs", ha="center", va="center", transform=ax.transAxes)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def summarize(results, out):
    rows = read_matrix(results)
    scores, best_times, curves = build_tables(rows)
    out.mkdir(parents=True, exist_ok=True)
    score_fields = ("group", "config", "kind", "runs", "solved", "sat", "unsat", "par2_s")
    best_fields = ("benchmark", "group", "config", "kind", "solved_runs", "best_wall_s",
                   "winning_config", "status", "seed", "repeat")
    table_csv(out / "scores.csv", score_fields, scores)
    table_csv(out / "best_times.csv", best_fields, best_times)
    statuses = {}
    for row in rows:
        if row["status"] in SOLVED:
            statuses.setdefault(row["benchmark"], set()).add(row["status"])
    disagreements = [bench for bench, seen in statuses.items() if seen == SOLVED]
    note = ""
    if disagreements:
        note = "\nSAT and UNSAT were both reported for " + ", ".join(disagreements) + ". See the certification CSV.\n"
    (out / "summary.md").write_text(
        "# Matrix results\n\n"
        "Solves are SAT or UNSAT solver outcomes. Each unsolved run contributes twice its time limit to mean PAR-2. "
        "Virtual best picks the fastest solved configuration within each group for each benchmark, seed and repeat.\n"
        f"{note}\n## Scores\n\n{table_markdown(score_fields, scores)}\n\n"
        f"## Per-benchmark best times\n\n{table_markdown(best_fields, best_times)}\n", encoding="utf-8")
    cactus(out / "cactus.png", curves)
    print(f"Summarized {len(rows)} runs in {out}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=ROOT / "results/results.jsonl")
    parser.add_argument("--out", type=Path, help="default summary/ next to the JSONL")
    args = parser.parse_args()
    try:
        summarize(args.results, args.out or args.results.with_name("summary"))
    except (KeyError, ValueError, OSError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
