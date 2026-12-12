"""Check a RelIC PLA independently on the bound AIGER transition system.

R, M, E and J denote sets of forbidden cubes. The SAT solver checks their
complementary clauses. ABC is used only to recover the exported column names.
"""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

import pysat
from pysat.solvers import Solver
from verify_invariant import get_aig_latch_names, load_relation
from verify_model_binding import parse_aiger, verify_binding


def lit(x):
    return -(x // 2 + 1) if x & 1 else x // 2 + 1


def sha(data):
    return sha256(data).hexdigest()


def sparse(cubes):
    return b"".join((" ".join(map(str, c)) + " 0\n").encode() for c in sorted(cubes))


def normalized(xs):
    assert len(set(map(abs, xs))) == len(xs), xs
    return tuple(sorted(xs, key=abs))


def raw_cubes(pla, names):
    columns = []
    cubes = []
    n = -1
    size = -1
    pos = {k: i + 1 for i, k in enumerate(names)}
    assert len(pos) == len(names)
    for ln in pla.read_text().splitlines():
        if not ln or ln.startswith("#"):
            continue
        if ln.startswith(".ilb "):
            columns = [pos[lab] for lab in ln.split()[1:]]
        elif ln.startswith(".i "):
            n = int(ln.split()[1])
        elif ln.startswith(".p "):
            size = int(ln.split()[1])
        elif ln[0] != ".":
            bits, y = ln.split()
            assert (
                y == "1"
                and len(bits) == len(columns) == n
                and set(bits) <= {"0", "1", "-"}
            )
            cubes.append(
                normalized(
                    [
                        (1 if t == "1" else -1) * k
                        for t, k in zip(bits, columns)
                        if t != "-"
                    ]
                )
            )
    assert len(set(columns)) == n and len(cubes) == size > 0, (
        n,
        columns,
        len(cubes),
        size,
    )
    return cubes


def semantics(rel):
    s, neq, nz, nc, words, live, _, neqp, ncp = load_relation(rel)
    E = set()

    def add(*terms):
        E.add(normalized(terms))

    for i, q in neq.items():
        j = neqp[i]
        if q >= 0 and i != j:
            add(-i - 1, j + 1, -q - 1)
    for i, q in nz.items():
        if q >= 0:
            add(i + 1, -q - 1)
    for q, w in words.items():
        if len(w) >= 2:
            add(*[-i - 1 for i in w], q + 1)
    has = False
    for i, q in nc.items():
        j = ncp[i]
        if q >= 0 and i < j:
            has = True
            add(i + 1, j + 1, -q - 1)
            if live >= 0:
                add(-i - 1, -j - 1, -q - 1, live + 1)
    if has and live >= 0:
        for i in range(len(s)):
            if i != live:
                add(i + 1, -live - 1)
    return E, s


def mirrored(R, s):
    return {
        normalized([(1 if x > 0 else -1) * (1 + s[abs(x) - 1]) for x in c]) for c in R
    }


def signed(val, sgn):
    return val if sgn > 0 else -val


def solve(sol, assume):
    sol.conf_budget(150000)
    ans = sol.solve_limited(assumptions=assume)
    return "OPEN" if ans is None else ("SAT" if ans else "UNSAT")


def check(folder, pla, names):
    if not __debug__:
        raise ValueError("Assertions must be enabled")
    aig = folder / "rel_aug.aig"
    rel = folder / "rel_aug.relation"
    binding = verify_binding(folder / "original.aig", aig, relation=rel)
    if binding["status"] != "PASS":
        raise ValueError(f"Model binding failed: {binding}")
    data = aig.read_bytes()
    g = parse_aiger(data)
    assert (
        not (g.outputs or g.constraints or g.justice or g.fairness) and len(g.bads) == 1
    )
    assert all(rst == 0 for _, _, rst in g.latches)
    E, sw = semantics(rel)
    assert len(g.latches) == len(sw) == len(names)
    cubes = raw_cubes(pla, names)
    R = set(cubes)
    M = mirrored(R, sw)
    closed = R | M | E
    # A distinct solver with only the AIG checks E directly. Each query tests whether
    # one forbidden cube is true after a transition from an arbitrary state.
    curr = [0] + [lit(x) for x, _, _ in g.latches]
    nxt = [0] + [lit(x) for _, x, _ in g.latches]
    next_cube = lambda c: [signed(nxt[abs(x)], x) for x in c]
    state_clause = lambda c: [-signed(curr[abs(x)], x) for x in c]
    assert all(any(i > 0 for i in c) for c in E)
    with Solver(name="cadical195") as sol:
        sol.add_clause([-1])
        used = set()

        def add_tseitin(edges):
            stack = [2 * (abs(x) - 1) for x in edges]
            while stack:
                node = stack.pop()
                if node in used or node not in g.ands:
                    continue
                used.add(node)
                p, q = g.ands[node]
                stack.extend((p & ~1, q & ~1))
                z = lit(node)
                f = lit(p)
                h = lit(q)
                sol.add_clause([-z, f])
                sol.add_clause([-z, h])
                sol.add_clause([z, -f, -h])

        bad = lit(g.bads[0])
        add_tseitin([bad])
        # All gates receive a fixed ID. Selectors start beyond the entire model.
        high = max([max(g.ands, default=0) // 2 + 1] + curr)
        for c in E:
            add_tseitin(next_cube(c))
        for c in R | M:
            add_tseitin(next_cube(c))
        e_results = Counter()
        for c in sorted(E):
            v = solve(sol, next_cube(c))
            e_results[v] += 1
            if v != "UNSAT":
                break
        epass = e_results["UNSAT"] == len(E)
        record = dict(
            aig_sha256=sha(data),
            pla_sha256=sha(pla.read_bytes()),
            relation_sha256=sha(rel.read_bytes()),
            binding="PASS",
            raw_n=len(cubes),
            R=len(R),
            M=len(M),
            added_mirrors=len(M - R),
            E=len(E),
            J=len(closed),
            E_next="PASS" if epass else "OPEN",
            E_counts=dict(e_results),
            pysat=pysat.__version__,
        )
        for key, xs in [("R", R), ("M", M), ("E", E), ("J", closed)]:
            record[key + "_sha256"] = sha(sparse(xs))
        for label, subset, with_E in [
            ("R", R, False),
            ("RM", R | M, False),
            ("RE", R, True),
            ("J", R | M, True),
        ]:
            C = subset | E if with_E else subset
            record[label + "_init"] = (
                "PASS" if all(any(x > 0 for x in c) for c in C) else "FAIL"
            )
            high += 1
            selector = high
            for c in C:
                sol.add_clause([-selector, *state_clause(c)])
            safe = solve(sol, [selector, bad])
            record[label + "_bad"] = safe
            step = "SKIP"
            count = 0
            if safe == "UNSAT":
                step = "UNSAT"
                for c in sorted(subset if epass else C):
                    count += 1
                    step = solve(sol, [selector, *next_cube(c)])
                    if step != "UNSAT":
                        break
            record[label + "_step"] = step
            record[label + "_checked"] = count
            record[label + "_valid"] = (
                record[label + "_init"] == "PASS"
                and safe == "UNSAT"
                and step == "UNSAT"
            )
            sol.add_clause([-selector])

    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model",
        type=Path,
        required=True,
        help="Directory with original.aig, rel_aug.aig and rel_aug.relation",
    )
    parser.add_argument(
        "--pla", type=Path, required=True, help="Invariant exported by A0-A5"
    )
    parser.add_argument(
        "--abc", type=Path, default=Path(__file__).resolve().parent / "ref_abc"
    )
    args = parser.parse_args()
    # ABC reads an internally generated command. Restrict its data path to simple names.
    folder = args.model.resolve()
    if not re.fullmatch(r"[/a-zA-Z0-9_.+-]+", str(folder)):
        parser.error("Use a Linux model path with simple directory names")
    labels = get_aig_latch_names(folder / "rel_aug.aig", str(args.abc.resolve()))
    assert set(labels.values()) == set(range(len(labels)))
    result = check(folder, args.pla, sorted(labels, key=labels.get))
    print(json.dumps(result, indent=2))
    return 0 if result["J_valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
