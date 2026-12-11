#!/usr/bin/env python3
"""Check FP_MUL's w520 product-register congruence in Yosys QF_BV SMT-LIB2."""

import argparse
from functools import reduce
import hashlib
from itertools import groupby
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


COPIES = ("copy1", "copy2")
WIDTHS = {"rst": 1, "state": 4, "a_m_full": 24, "b_m_full": 24, "product": 48}
SMT_NAME = "w520_btor.smt2"
CERT_NAME = "w520_btor_cert.json"


def executable(name):
    path = shutil.which(name)
    if path is None:
        raise ValueError(f"Executable not found: {name}")
    return str(Path(path).resolve())


def version(path, flag):
    result = subprocess.run([path, flag], check=True, capture_output=True, text=True)
    value = result.stdout.strip() or result.stderr.strip()
    if not value:
        raise ValueError(f"No version reported by {path}")
    return value


def elaborate(yosys, work):
    signals = [f"top/w:{copy}.{signal}" for copy in COPIES for signal in WIDTHS]
    script = "\n".join([
        "read_verilog -sv -formal -noassert -noassume -norestrict -DASSUME_ON=0 source.sv",
        "hierarchy -check -top top",
        "proc",
        "flatten -noscopeinfo",
        # Keep the product and its dependencies even though top leaves output_z open.
        "expose " + " ".join(signals),
        "prep -top top",
        "opt_clean",
        "check -assert",
        "write_smt2 -stbv -wires rtl.smt2",
        "",
    ])
    (work / "elaborate.ys").write_text(script, encoding="ascii")
    result = subprocess.run([yosys, "-Q", "-q", "-s", "elaborate.ys"], cwd=work,
                            capture_output=True, text=True)
    if result.returncode != 0:
        raise ValueError(f"Yosys elaboration failed: {result.stderr.strip() or result.stdout.strip()}")
    return (work / "rtl.smt2").read_bytes()


def multiply_state(model):
    """Build a packed current state with two shared operands before bit-blasting."""
    sort = re.search(r"^\(define-sort \|top_s\| \(\) \(_ BitVec (\d+)\)\)$", model, re.M)
    if sort is None:
        raise ValueError("Missing packed top state sort")
    width = int(sort[1])
    definitions = dict(re.findall(
        r"^\(define-fun (\|[^|]+\|) \(\(state \|top_s\|\)\) (?:Bool|\(_ BitVec \d+\)) ([^;\n]*)\)(?:[ \t]*;[^\n]*)?$",
        model, re.M))

    def bits(term):
        # Yosys wire accessors here consist of slices, concatenation, aliases,
        # and the Bool/BV conversions used for the one-bit mantissa registers.
        match term:
            case "state":
                return list(range(width))
            case [["_", "extract", high, low], argument]:
                return bits(argument)[int(low):int(high) + 1]
            case ["concat", high, low]:
                return bits(low) + bits(high)
            case ["ite", argument, "#b1", "#b0"] | ["=", argument, "#b1"]:
                return bits(argument)
            case [name, "state"] if isinstance(name, str) and name in definitions:
                stack = [[]]
                for token in re.findall(r"\|[^|]+\||[()]|[^\s()]+", definitions[name]):
                    if token == "(":
                        stack.append([])
                    elif token == ")":
                        expression = stack.pop()
                        stack[-1].append(expression)
                    else:
                        stack[-1].append(token)
                expression, = stack[0]
                return bits(expression)
            case _:
                raise ValueError(f"Unsupported Yosys state accessor: {term}")

    fields = {}
    seen = set()
    for copy in COPIES:
        for signal in ("state", "a_m_full", "b_m_full", "product"):
            name = f"{copy}.{signal}"
            positions = bits([f"|top_n {name}|", "state"])
            unique = set(positions)
            if len(positions) != WIDTHS[signal] or len(unique) != len(positions) or seen & unique:
                raise ValueError(f"Expected disjoint packed bits for {name}")
            seen.update(unique)
            fields[copy, signal] = positions

    mapping = list(range(width))
    for copy in COPIES:
        for position, bit in zip(fields[copy, "state"], reversed("0110"), strict=True):
            mapping[position] = bit
    for signal in ("a_m_full", "b_m_full"):
        for dst, src in zip(fields["copy2", signal], fields["copy1", signal], strict=True):
            mapping[dst] = src

    # Group runs of adjacent packed-state slices to keep the SMT term small.
    chunks = []
    for _, group in groupby(enumerate(mapping), key=lambda item: (
        item[1] - item[0] if isinstance(item[1], int) else "literal"
    )):
        values = [value for _, value in group]
        if isinstance(values[0], int):
            chunks.append(f"((_ extract {values[-1]} {values[0]}) free_write)")
        else:
            chunks.append("#b" + "".join(reversed(values)))
    return reduce(lambda low, high: f"(concat {high} {low})", chunks)


def make_obligation(rtl):
    model = rtl.decode("utf-8").replace("\r\n", "\n")
    metadata = set(model.splitlines())
    if {"; yosys-smt2-stbv", "; yosys-smt2-topmod top"} - metadata:
        raise ValueError("Yosys did not export a bit-vector transition model for top")
    for copy in COPIES:
        for signal, width in WIDTHS.items():
            kind = "register" if signal in ("state", "product") else "output"
            if f"; yosys-smt2-{kind} {copy}.{signal} {width}" not in metadata:
                raise ValueError(f"Missing {width}-bit {kind} {copy}.{signal} in the Yosys model")

    query = f"""
; A packed state contains both copies. In multiply_0 (= 6), construct a state
; with pairwise equal operands and otherwise independent data registers.
(declare-fun free_write () |top_s|)
(define-fun write_current () |top_s| {multiply_state(model)})
(declare-fun write_next () |top_s|)
(declare-fun hold_current () |top_s|)
(declare-fun hold_next () |top_s|)
(define-fun transition ((s |top_s|) (n |top_s|)) Bool
    (and (|top_h| s) (|top_h| n) (|top_t| s n)
         (= (|top_n copy1.rst| s) (|top_n copy2.rst| s))))
(define-fun products_differ ((s |top_s|)) Bool
    (distinct (|top_n copy1.product| s) (|top_n copy2.product| s)))
; Reset updates the FSM but does not clear product in this RTL.
; Seek any one-edge violation of write congruence, hold congruence, or hold.
(assert (or (and (transition write_current write_next) (products_differ write_next))
    (and (transition hold_current hold_next)
         (= (|top_n copy1.state| hold_current) (|top_n copy2.state| hold_current))
         (distinct (|top_n copy1.state| hold_current) #b0110)
         (or (and (not (products_differ hold_current)) (products_differ hold_next))
             (distinct (|top_n copy1.product| hold_next) (|top_n copy1.product| hold_current))
             (distinct (|top_n copy2.product| hold_next) (|top_n copy2.product| hold_current))))))
(check-sat)
(exit)
"""
    return b"(set-logic QF_BV)\n" + rtl.rstrip() + b"\n" + query.encode("ascii")


def certify(args):
    yosys = executable(args.yosys)
    solver = args.solver
    if solver == "auto":
        solver = "bitwuzla" if shutil.which("bitwuzla") else "z3"
    solver_path = executable(solver)
    yosys_version = version(yosys, "-V")
    solver_version = version(solver_path, "-version" if solver == "z3" else "--version")
    sv = args.sv.read_bytes()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=".w520-", dir=args.out_dir) as tmp:
        work = Path(tmp)
        (work / "source.sv").write_bytes(sv)
        smt = make_obligation(elaborate(yosys, work))
        proof = work / SMT_NAME
        proof.write_bytes(smt)
        solver_args = ["-smt2"] if solver == "z3" else ["--lang", "smt2"]
        result = subprocess.run([solver_path, *solver_args, SMT_NAME], cwd=work,
                                capture_output=True, text=True)
        if result.stdout.strip() != "unsat" or result.returncode not in (0, 20):
            details = "\n".join(part.strip() for part in (result.stdout, result.stderr) if part.strip())
            raise ValueError(f"{solver} did not certify w520 (exit {result.returncode}): {details or 'no output'}")

        cert = work / CERT_NAME
        cert.write_text(json.dumps({
            "obligation": "FP_MUL w520 RTL product congruence and hold",
            "logic": "QF_BV",
            "sv": args.sv.name,
            "sv_sha256": hashlib.sha256(sv).hexdigest(),
            "yosys_version": yosys_version,
            "solver": solver,
            "solver_version": solver_version,
            "smt2": SMT_NAME,
            "smt2_sha256": hashlib.sha256(smt).hexdigest(),
            "result": "UNSAT",
        }, indent=2) + "\n", encoding="utf-8")
        proof.replace(args.out_dir / SMT_NAME)
        cert.replace(args.out_dir / CERT_NAME)
    print(f"w520 UNSAT ({solver})")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sv", required=True, type=Path, help="path to single_multiplier_ws_miter.sv")
    parser.add_argument("--yosys", default="yosys", help="Yosys executable or path (default: yosys)")
    parser.add_argument("--solver", choices=("bitwuzla", "z3", "auto"), default="auto",
                        help="SMT solver on PATH (auto prefers Bitwuzla)")
    parser.add_argument("--out-dir", required=True, type=Path, help="directory for the SMT2 and provenance JSON")
    args = parser.parse_args()
    try:
        certify(args)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"w520 certification failed: {exc}\n")


if __name__ == "__main__":
    main()
