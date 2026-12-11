#!/usr/bin/env python3
"""Check dev invariants and replay every SAT witness with the reference ABC."""

import argparse
import ast
import csv
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from matrix_data import ROOT, result_rows, sha256


def abc_call(abc, command, work, timeout):
    return subprocess.run([abc, "-s", "-q", command], cwd=work, timeout=timeout,
                          text=True, encoding="utf-8", errors="replace",
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          env={**os.environ, "LC_ALL": "C"})


def read_folded_header(path):
    """Read the dimensions and reset vector of ABC's binary AIGER snapshot."""
    with path.open("rb") as stream:
        header = stream.readline().split()
        if len(header) < 6 or header[0] != b"aig":
            raise ValueError("Expected ABC to write a binary folded AIG")
        n_pi, n_latch, n_po = map(int, header[2:5])
        if len(header) >= 7:
            n_po += int(header[6])
        resets = []
        for i in range(n_latch):
            line = list(map(int, stream.readline().split()))
            if len(line) not in (1, 2):
                raise ValueError("Malformed AIGER latch line")
            reset = line[1] if len(line) == 2 else 0
            if reset in (0, 1):
                resets.append(str(reset))
            elif reset == 2 * (n_pi + i + 1):
                resets.append("x")
            else:
                raise ValueError("Invalid AIGER latch reset")
    return n_pi, n_latch, n_po, resets


def witness_lines(path):
    return [line for line in path.read_text(encoding="ascii").splitlines() if not line.startswith("#")]


def validate_witness(lines, output, frame, dimensions):
    n_pi, n_latch, n_po, resets = dimensions
    if not isinstance(output, int) or not 0 <= output < n_po or not isinstance(frame, int) or frame < 0:
        raise ValueError("Missing or invalid PDR bad-output index or frame")
    if n_pi == 0:
        raise ValueError("Reference read_cex requires a model with primary inputs")
    if len(lines) != frame + 5 or lines[:2] != ["1", f"b{output}"] or lines[-1] != ".":
        raise ValueError("Witness header or frame count does not match the PDR result")
    initial = lines[2]
    if len(initial) != n_latch or not re.fullmatch(r"[01]*", initial):
        raise ValueError("Witness does not provide a concrete initial state of the correct width")
    if any(reset != "x" and actual != reset for actual, reset in zip(initial, resets)):
        raise ValueError("Witness starts outside the model's initial states")
    if any(len(vector) != n_pi or not re.fullmatch(r"[01]+", vector) for vector in lines[3:-1]):
        raise ValueError("Witness input vectors do not match the folded AIG")


def replay(abc, evidence, row, work, timeout):
    folded = abc_call(abc, "read input.aig; fold; write_aiger folded.aig;", work, timeout)
    if folded.returncode or not (work / "folded.aig").is_file():
        raise ValueError(f"Reference fold failed: {folded.stdout.strip()[-500:]}")
    dimensions = read_folded_header(work / "folded.aig")
    lines = witness_lines(evidence)
    validate_witness(lines, row.get("bad_output"), row.get("bad_frame"), dimensions)
    (work / "witness.cex").write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
    check = abc_call(abc, "read input.aig; fold; read_cex witness.cex; write_cex -a -t checked.cex;", work, timeout)
    checked = work / "checked.cex"
    if (check.returncode or "Checking CEX for any PO" in check.stdout
            or re.search(r"\b(?:error|warning):.*(?:cex|witness|register|output|primary input)", check.stdout, re.I)
            or not checked.is_file() or witness_lines(checked) != lines):
        raise ValueError(f"Reference rejected the witness for the reported output: {check.stdout.strip()[-500:]}")
    return f"Output {row['bad_output']} asserted at frame {row['bad_frame']}"


def run_verifier(script, abc, work, timeout, flags):
    command = [sys.executable, str(ROOT / "tools" / script), "--abc", str(abc),
               "--aig", "input.aig", "--pla", "invariant.pla", "--rel", "input.relation", *flags]
    # GNU timeout caps the verifier process group, including its ABC subprocesses.
    return subprocess.run(["timeout", "--signal=KILL", str(timeout), *command], cwd=work,
                          text=True, encoding="utf-8", errors="replace", stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, env={**os.environ, "LC_ALL": "C", "TMPDIR": str(work)})


def check_invariant(abc, row, work, timeout):
    symmetric = "-s" in row["flags"]
    timeouts = (124, 137, -9)
    child = run_verifier("verify_invariant.py", abc, work, timeout, ["--sem", "--sym"] if symmetric else ["--sem"])
    if child.returncode in timeouts:
        fallback = run_verifier("certify_compositional.py", abc, work, timeout, [] if symmetric else ["--no-sym"])
        if fallback.returncode in timeouts:
            return "TIMEOUT", "Direct and compositional invariant checks reached their time limits"
        details = fallback.stdout.strip()[-700:]
        passed = fallback.returncode == 0 and "FULL COMPOSITIONAL CERTIFICATION SUCCEEDED" in details
        return "PASS" if passed else "FAIL", f"Direct check timed out. Compositional check: {details}"
    try:
        details = ast.literal_eval(child.stdout.strip().splitlines()[-1])
    except (IndexError, SyntaxError, ValueError):
        return "FAIL", child.stdout.strip()[-700:]
    passed = child.returncode == 0 and isinstance(details, dict) and details.get("valid") is True
    return "PASS" if passed else "FAIL", str(details)


def checked_path(directory, row, key, hashes):
    if not row.get(key):
        raise ValueError(f"Run did not produce {key}")
    path = (directory / row[key]).resolve(strict=True)
    if path not in hashes:
        hashes[path] = sha256(path)
    if hashes[path] != row.get(f"{key}_sha256"):
        raise ValueError(f"SHA-256 mismatch for {key}: {path}")
    return path


def certify(abc, directory, row, timeout, hashes):
    if not (row["status"] == "SAT" or (row["status"] == "UNSAT" and row["group"] == "ours")):
        return "SKIP", ""
    try:
        aig = checked_path(directory, row, "aig", hashes)
        with tempfile.TemporaryDirectory(prefix="secic3-cert-") as temporary:
            work = Path(temporary)
            (work / "input.aig").symlink_to(aig)
            if row["status"] == "SAT":
                evidence = checked_path(directory, row, "cex", hashes)
                return "PASS", replay(abc, evidence, row, work, timeout)
            (work / "input.relation").symlink_to(checked_path(directory, row, "relation", hashes))
            (work / "invariant.pla").symlink_to(checked_path(directory, row, "invariant", hashes))
            return check_invariant(abc, row, work, timeout)
    except subprocess.TimeoutExpired:
        return "TIMEOUT", "Reference ABC reached its replay time limit"
    except (KeyError, OSError, TypeError, ValueError) as error:
        return "FAIL", str(error)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=ROOT / "results/results.jsonl")
    parser.add_argument("--abc", type=Path, default=ROOT / "tools/ref_abc")
    parser.add_argument("--out", type=Path, help="default certificates.csv next to the JSONL")
    parser.add_argument("--timeout", type=int, default=3600, help="seconds per reference command or certification attempt")
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error("timeout must be positive")
    results = args.results.resolve()
    out = args.out or results.with_name("certificates.csv")
    abc = args.abc.resolve()
    try:
        ref_hash = sha256(abc)
        rows = result_rows(results)
    except (ValueError, OSError) as error:
        parser.exit(2, f"{error}\n")
    if not os.access(abc, os.X_OK):
        parser.error(f"Reference ABC is not executable: {abc}")
    if not rows:
        parser.error("No matrix results to certify")
    if out.resolve() == results:
        parser.error("Choose an output path distinct from the results JSONL")
    out.parent.mkdir(parents=True, exist_ok=True)
    counts = dict(PASS=0, FAIL=0, TIMEOUT=0, SKIP=0)
    hashes = {}
    fields = ("run_id", "benchmark", "config", "seed", "repeat", "status")
    with out.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow([*fields, "certificate", "reference_sha256", "details"])
        for row in sorted(rows.values(), key=lambda row: row["run_id"]):
            needs_check = row["status"] == "SAT" or (row["status"] == "UNSAT" and row["group"] == "ours")
            if needs_check and ref_hash == row["binary_sha256"]:
                outcome, details = "FAIL", "Reference ABC has the same SHA-256 as the solver"
            else:
                outcome, details = certify(abc, results.parent, row, args.timeout, hashes)
            writer.writerow([*(row[field] for field in fields), outcome, ref_hash, details])
            counts[outcome] += 1
            stream.flush()
    print(" ".join(f"{status}={count}" for status, count in counts.items()), out)
    return 1 if counts["FAIL"] or counts["TIMEOUT"] else 0


if __name__ == "__main__":
    sys.exit(main())
