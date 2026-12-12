#!/usr/bin/env python3
"""Check exact AIGER wiring under the observer-appending layout.

PI and original-latch identities are their AIGER ordinals. AND identities are
their ordinals among the AND definitions, which the augmenter also preserves.
AIGER 1.9 defines a missing latch reset literal as zero.
"""

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import subprocess


@dataclass
class Aiger:
    encoding: str
    inputs: list[int]
    latches: list[tuple[int, int, int]]
    outputs: list[int]
    bads: list[int]
    constraints: list[int]
    justice: list[list[int]]
    fairness: list[int]
    ands: dict[int, tuple[int, int]]
    symbols: dict[tuple[bytes, int], bytes]
    explicit_resets: int

    def properties(self):
        return {
            "outputs": self.outputs, "bad_states": self.bads,
            "constraints": self.constraints, "fairness": self.fairness,
            **{f"justice[{i}]": group for i, group in enumerate(self.justice)},
        }


def parse_aiger(data: bytes) -> Aiger:
    pos = 0

    def line():
        nonlocal pos
        end = data.find(b"\n", pos)
        if end < 0:
            raise ValueError("Truncated AIGER text section")
        fields = data[pos:end].split()
        pos = end + 1
        return fields

    def numbers(fields):
        if any(not value.isdigit() for value in fields):
            raise ValueError("Expected unsigned AIGER integers")
        return list(map(int, fields))

    def literals(count):
        result = []
        for _ in range(count):
            value, = numbers(line())
            result.append(value)
        return result

    def delta():
        nonlocal pos
        result = 0
        for shift in range(0, 35, 7):
            if pos == len(data):
                raise ValueError("Truncated AIGER AND section")
            byte = data[pos]
            pos += 1
            result |= (byte & 127) << shift
            if byte < 128:
                return result
        raise ValueError("Oversized AIGER delta")

    kind, *header = line()
    if kind not in {b"aig", b"aag"} or not 5 <= len(header) <= 9:
        raise ValueError("Invalid AIGER header")
    maximum, ni, nl, no, na, nb, nc, nj, nf = numbers(header) + [0] * (9 - len(header))
    binary = kind == b"aig"
    if maximum < ni + nl + na or binary and maximum != ni + nl + na:
        raise ValueError("Inconsistent AIGER variable count")

    inputs = [2 * (i + 1) for i in range(ni)] if binary else literals(ni)
    latches = []
    explicit_resets = 0
    for i in range(nl):
        fields = numbers(line())
        if binary:
            fields.insert(0, 2 * (ni + i + 1))
        if len(fields) == 2:
            fields.append(0)
        elif len(fields) == 3:
            explicit_resets += 1
        else:
            raise ValueError("Malformed AIGER latch")
        lhs, nxt, reset = fields
        if reset not in (0, 1, lhs):
            raise ValueError(f"Invalid reset literal for latch {i}")
        latches.append((lhs, nxt, reset))
    outputs, bads, constraints = literals(no), literals(nb), literals(nc)
    justice = [literals(size) for size in literals(nj)]
    fairness = literals(nf)
    ands = {}
    for i in range(na):
        if binary:
            lhs = 2 * (ni + nl + i + 1)
            left = lhs - delta()
            right = left - delta()
            if not 0 <= right <= left < lhs:
                raise ValueError(f"Invalid binary AND at literal {lhs}")
        else:
            lhs, left, right = numbers(line())
        if lhs in ands:
            raise ValueError(f"Multiple AND definitions for literal {lhs}")
        ands[lhs] = (left, right)

    definitions = [*inputs, *(lhs for lhs, _, _ in latches), *ands]
    defined = set(definitions)
    if len(defined) != len(definitions) or any(lhs <= 0 or lhs > 2 * maximum or lhs & 1 for lhs in defined):
        raise ValueError("Invalid or multiply defined AIGER variable")
    defined.add(0)
    references = [*(nxt for _, nxt, _ in latches), *outputs, *bads, *constraints, *fairness]
    references.extend(lit for group in justice for lit in group)
    references.extend(lit for pair in ands.values() for lit in pair)
    if any((lit & ~1) not in defined for lit in references):
        raise ValueError("Reference to undefined AIGER variable")

    if not binary:
        # ASCII definitions can be out of topological order.
        done, active = set(), set()
        for root in ands:
            stack = [(root, False)]
            while stack:
                node, exiting = stack.pop()
                if exiting:
                    active.remove(node)
                    done.add(node)
                elif node in ands and node not in done:
                    if node in active:
                        raise ValueError("Cycle in AIGER combinational graph")
                    active.add(node)
                    stack.append((node, True))
                    stack.extend((child & ~1, False) for child in ands[node])

    symbols = {}
    counts = dict(zip(b"ilobcjf", (ni, nl, no, nb, nc, nj, nf)))
    for raw in data[pos:].splitlines():
        if raw == b"c":
            break
        if not raw:
            continue
        match = re.fullmatch(rb"([ilobcjf])(\d+) (.+)", raw)
        if match is None:
            raise ValueError(f"Malformed AIGER symbol {raw[:80]!r}")
        tag, index = match[1], int(match[2])
        if index >= counts[tag[0]] or (tag, index) in symbols:
            raise ValueError(f"Invalid AIGER symbol index {tag!r}{index}")
        symbols[tag, index] = match[3]
    return Aiger(kind.decode(), inputs, latches, outputs, bads, constraints, justice,
                 fairness, ands, symbols, explicit_resets)


def read_involution(data, inputs, latches, original_count):
    """Read the actual permutation used by the extended relation, by ordinal."""
    pi, latch, members = {}, {}, {}
    for line in data.decode("utf-8").splitlines():
        fields = line.split()
        if not fields or fields[0] == "latch":
            continue
        if fields[0] == "#":
            if fields[1:2] != ["sym_pi"]:
                continue
            if len(fields) != 4:
                raise ValueError(f"Malformed PI mapping: {line}")
            mapping = pi
            i, j = map(int, fields[2:])
        else:
            mapping = latch
            i, j = map(int, fields[:2])
            if (i < original_count) != (j < original_count):
                raise ValueError(f"Observer paired with an original latch: {i}, {j}")
            if i < original_count and len(fields) in (8, 10):
                # v3 uses sigma as the implicit partner. v4 can describe
                # different partners for NEQ and NCOMPL on the same bit.
                neq, _, nz, nc = map(int, fields[2:6])
                a, b = map(int, fields[6:8]) if len(fields) == 10 else (j, j)
                members[i] = ((neq, a), (nz, i), (nc, b))
        if i in mapping:
            raise ValueError(f"Duplicate symmetry declaration: {line}")
        mapping[i] = j
    for name, mapping, count in (("PI", pi, inputs), ("latch", latch, latches)):
        if set(mapping) != set(range(count)) or any(mapping.get(j) != i for i, j in mapping.items()):
            raise ValueError(f"Expected a total {name} involution in augmented relation")
    if members and len(members) != original_count:
        raise ValueError("Incomplete observer member declarations")
    for i, operators in members.items():
        for op, (q, partner) in enumerate(operators):
            if q == -1:
                continue
            if (not original_count <= q < latches or partner not in members
                    or members[partner][op] != (q, i)
                    or members[latch[i]][op] != (latch[q], latch[partner])):
                raise ValueError(f"Incorrect observer mirror membership at latch {i}, observer {q}")
    return pi, latch


def equivalent_roots(gates, differences):
    """Prove all unresolved pairs equal. No reachable-state or PI assumptions."""
    pending = [lit & ~1 for pair in differences for lit in pair]
    nodes, leaves = set(), set()
    while pending:
        node = pending.pop()
        if not node or node in nodes:
            continue
        if node in gates:
            nodes.add(node)
            pending.extend(x & ~1 for x in gates[node])
        else:
            leaves.add(node)

    if len(leaves) <= 10:
        # Exhaustive truth tables keep tiny models and regressions self-contained.
        size = 1 << len(leaves)
        mask = (1 << size) - 1
        values = {0: 0}
        for index, node in enumerate(sorted(leaves)):
            values[node] = sum(1 << row for row in range(size) if row & (1 << index))

        def value(lit):
            return values[lit & ~1] ^ (mask if lit & 1 else 0)

        for node in sorted(nodes):
            a, b = gates[node]
            values[node] = value(a) & value(b)
        return all(value(a) == value(b) for a, b in differences)

    # Synthesis can produce structurally different but equivalent logic. Check
    # one shared Boolean miter. Only a conclusive UNSAT discharges the check.
    def term(lit):
        base = f"n{lit & ~1}" if lit > 1 else "false"
        return f"(not {base})" if lit & 1 else base

    query = ["(set-logic QF_UF)"]
    query.extend(f"(declare-const n{node} Bool)" for node in sorted(leaves))
    for node in sorted(nodes):
        a, b = gates[node]
        query.append(f"(declare-const n{node} Bool)")
        query.append(f"(assert (= n{node} (and {term(a)} {term(b)})))")
    mismatch = " ".join(f"(xor {term(a)} {term(b)})" for a, b in differences)
    query.extend([f"(assert (or {mismatch}))", "(check-sat)"])
    result = subprocess.run(["z3", "-in"], input="\n".join(query) + "\n",
                            capture_output=True, text=True)
    answer = result.stdout.strip()
    if result.returncode or answer not in {"sat", "unsat"}:
        raise ValueError(f"Inconclusive observer miter: {answer} {result.stderr.strip()}")
    return answer == "unsat"


def _collect_reachable(gates, differences):
    nodes, leaves = set(), set()
    stack = [lit & ~1 for pair in differences for lit in pair if lit > 1]
    while stack:
        node = stack.pop()
        if node in nodes or node in leaves:
            continue
        if node in gates:
            nodes.add(node)
            a, b = gates[node]
            if a > 1:
                stack.append(a & ~1)
            if b > 1:
                stack.append(b & ~1)
        else:
            leaves.add(node)
    return nodes, leaves


def _observer_layer_commutation(model, original_count, orig_and_count, pi, latch):
    """Verify observer-added gates commute modulo original next-state symmetry."""
    if orig_and_count is None or orig_and_count > len(model.ands):
        return None
    roots = [row[1] for row in model.latches]
    orig_and_nodes = set(list(model.ands.keys())[:orig_and_count])
    obs_nodes = set(model.ands.keys()) - orig_and_nodes

    sym_root_map = {0: 0}
    for r in range(original_count):
        a, b = roots[r], roots[latch[r]]
        na, pa = a & ~1, a & 1
        target = b ^ pa
        if na in sym_root_map and sym_root_map[na] != target:
            return None
        sym_root_map[na] = target

    im = {0: (0, 0)}
    for ports, permutation in ((model.inputs, pi), ([row[0] for row in model.latches], latch)):
        for i, node in enumerate(ports):
            im[node] = node, ports[permutation[i]]
    for na, target in sym_root_map.items():
        if na not in im:
            im[na] = (na, target)

    first_gate = max(max(im), max(model.ands) if model.ands else 0) + 2
    interned = {}

    def translate(lit, side):
        return im[lit & ~1][side] ^ (lit & 1)

    def combine(a, b, side):
        x, y = translate(a, side), translate(b, side)
        return interned.setdefault((min(x, y), max(x, y)), first_gate + 2 * len(interned))

    pending = [lit & ~1 for lit in roots[original_count:]]
    while pending:
        node = pending[-1]
        if node in im:
            pending.pop()
            continue
        if node not in obs_nodes:
            # Observer tapped an internal original gate outside orig next-state roots.
            return None
        a, b = model.ands[node]
        if (a & ~1) not in im:
            pending.append(a & ~1)
        elif (b & ~1) not in im:
            pending.append(b & ~1)
        else:
            im[node] = combine(a, b, 0), combine(a, b, 1)

    pairs = {(translate(roots[q], 1), translate(roots[latch[q]], 0))
             for q in range(original_count, len(roots)) if q <= latch[q]}
    diffs = sorted((a, b) for a, b in pairs if a != b)
    if not diffs:
        return True, "observer_layer_modulo_orig_sym"
    ok = equivalent_roots({v: k for k, v in interned.items()}, diffs)
    return ok, ("observer_layer_semantic_modulo_orig_sym" if ok else "observer_layer_failed")


def observer_commutation_detail(model, original_count, relation, orig_and_count=None):
    pi, latch = read_involution(relation, len(model.inputs), len(model.latches), original_count)
    # Each entry contains the original and permuted literals in ONE shared DAG.
    # Intern unordered AND children with polarity. Neither gate numbers nor
    # observer labels are evidence of equivalence.
    images = {0: (0, 0)}
    for ports, permutation in ((model.inputs, pi), ([row[0] for row in model.latches], latch)):
        for i, node in enumerate(ports):
            images[node] = node, ports[permutation[i]]
    first_gate = max(images) + 2
    interned = {}

    def translate(lit, side):
        return images[lit & ~1][side] ^ (lit & 1)

    def combine(a, b, side):
        x, y = translate(a, side), translate(b, side)
        return interned.setdefault((min(x, y), max(x, y)), first_gate + 2 * len(interned))

    roots = [row[1] for row in model.latches]
    pending = [lit & ~1 for lit in roots[original_count:]]
    while pending:
        node = pending[-1]
        if node in images:
            pending.pop()
            continue
        a, b = model.ands[node]
        if (a & ~1) not in images:
            pending.append(a & ~1)
        elif (b & ~1) not in images:
            pending.append(b & ~1)
        else:
            images[node] = combine(a, b, 0), combine(a, b, 1)
    # One direction per orbit suffices because the leaf map is involutive.
    pairs = {(translate(roots[q], 1), translate(roots[latch[q]], 0))
             for q in range(original_count, len(roots)) if q <= latch[q]}
    differences = sorted((a, b) for a, b in pairs if a != b)
    if not differences:
        return True, "full_cone_structural"
    gates = {v: k for k, v in interned.items()}
    nodes, leaves = _collect_reachable(gates, differences)
    if len(leaves) <= 16 or len(nodes) <= 2000:
        ok = equivalent_roots(gates, differences)
        return ok, ("full_cone_semantic" if ok else "full_cone_failed")
    layered = _observer_layer_commutation(model, original_count, orig_and_count, pi, latch)
    if layered is not None:
        return layered
    ok = equivalent_roots(gates, differences)
    return ok, ("full_cone_semantic" if ok else "full_cone_failed")


def observer_commutation(model, original_count, relation, orig_and_count=None):
    return observer_commutation_detail(model, original_count, relation, orig_and_count)[0]


def verify_binding(original: Path, augmented: Path, require_explicit_zero=False, relation=None):
    report = {"original": original.name, "augmented": augmented.name, "status": "FAIL"}
    try:
        original_bytes, augmented_bytes = original.read_bytes(), augmented.read_bytes()
        report["original_sha256"] = hashlib.sha256(original_bytes).hexdigest()
        report["augmented_sha256"] = hashlib.sha256(augmented_bytes).hexdigest()
        orig, aug = parse_aiger(original_bytes), parse_aiger(augmented_bytes)
    except (OSError, ValueError) as error:
        report["error"] = str(error)
        return report

    orig_latches, aug_latches = len(orig.latches), len(aug.latches)
    original_pi_symbols = {i: name for (tag, i), name in orig.symbols.items() if tag == b"i"}
    augmented_pi_symbols = {i: name for (tag, i), name in aug.symbols.items() if tag == b"i"}
    same_inputs = len(orig.inputs) == len(aug.inputs) and original_pi_symbols == augmented_pi_symbols

    def identities(model):
        ids = {0: ("constant", 0)}
        ids.update((lit, ("input", i)) for i, lit in enumerate(model.inputs))
        ids.update((lit, ("latch", i)) for i, (lit, _, _) in enumerate(model.latches))
        ids.update((lit, ("and", i)) for i, lit in enumerate(model.ands))
        return ids

    orig_ids, aug_ids = identities(orig), identities(aug)

    def key(lit, identities):
        return (*identities[lit & ~1], lit & 1)

    def compare(left, right):
        if len(left) != len(right):
            return False
        stack = list(zip(left, right))
        checked = set()
        while stack:
            a, b = stack.pop()
            if key(a, orig_ids) != key(b, aug_ids):
                return False
            a, b = a & ~1, b & ~1
            if a not in orig.ands or a in checked:
                continue
            checked.add(a)
            a_fanins = sorted(orig.ands[a], key=lambda lit: key(lit, orig_ids))
            b_fanins = sorted(aug.ands[b], key=lambda lit: key(lit, aug_ids))
            stack.extend(zip(a_fanins, b_fanins))
        return True

    orig_props, aug_props = orig.properties(), aug.properties()
    same_properties = orig_props.keys() == aug_props.keys() and all(
        compare(lits, aug_props[name]) for name, lits in orig_props.items())
    orig_next = [nxt for _, nxt, _ in orig.latches]
    aug_next = [nxt for _, nxt, _ in aug.latches[:orig_latches]]
    same_next = compare(orig_next, aug_next)
    observer_lits = {lhs for lhs, _, _ in aug.latches[orig_latches:]}
    protected = set()
    stack = [*aug_next, *(lit for group in aug_props.values() for lit in group)]
    while stack:
        node = stack.pop() & ~1
        if node not in protected:
            protected.add(node)
            stack.extend(aug.ands.get(node, ()))
    no_fanout = not (observer_lits & protected)
    all_zero = all(reset == 0 for _, _, reset in orig.latches + aug.latches)
    checks = {"same_pi_count_and_order": same_inputs, "same_property_counts_and_wiring": same_properties,
              "identical_original_next_state_cones": same_next, "observer_zero_fanout": no_fanout,
              "all_zero_initial_state": all_zero, "sha256_recorded": True}
    if observer_lits:
        relation = Path(relation) if relation is not None else augmented.with_suffix(".relation")
        checks["observer_mirror_commutation"] = False
        try:
            data = relation.read_bytes()
            report.update(relation=relation.name, relation_sha256=hashlib.sha256(data).hexdigest())
            checks["observer_mirror_commutation"], mode = observer_commutation_detail(
                aug, orig_latches, data, orig_and_count=len(orig.ands))
            report["observer_commutation_mode"] = mode
            if not checks["observer_mirror_commutation"]:
                report["error"] = "Observer next-state cones do not commute with the declared involution"
        except (OSError, ValueError) as error:
            report["error"] = str(error)
    if require_explicit_zero:
        checks["all_zero_resets_explicitly_encoded"] = (
            all_zero and orig.explicit_resets == orig_latches and aug.explicit_resets == aug_latches)
    report.update(status="PASS" if all(checks.values()) else "FAIL", checks=checks,
                  original_encoding=orig.encoding, augmented_encoding=aug.encoding,
                  primary_inputs=len(orig.inputs), named_primary_inputs=len(original_pi_symbols),
                  original_latches=orig_latches, augmented_latches=aug_latches,
                  observer_latches=max(0, aug_latches - orig_latches),
                  original_explicit_reset_fields=orig.explicit_resets,
                  augmented_explicit_reset_fields=aug.explicit_resets,
                  property_counts={name: len(lits) for name, lits in orig_props.items()})
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path, nargs="?")
    parser.add_argument("augmented", type=Path, nargs="?")
    parser.add_argument("--batch", type=Path, help="Directory of design subdirectories")
    parser.add_argument("--relation", type=Path, help="Defaults to the augmented AIG's sibling .relation")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--require-explicit-zero", action="store_true",
                        help="Require a literal zero reset field on every latch")
    args = parser.parse_args()
    if args.batch is not None and args.original is None and args.augmented is None and args.relation is None:
        rows = {}
        for directory in sorted(args.batch.iterdir()):
            if directory.is_dir() and not directory.name.startswith("."):
                rows[directory.name] = verify_binding(directory / "original.aig", directory / "rel_aug.aig",
                                                      args.require_explicit_zero)
        report = {"passed": sum(row["status"] == "PASS" for row in rows.values()), "total": len(rows),
                  "designs": rows}
        ok = bool(rows) and report["passed"] == report["total"]
    elif args.batch is None and args.original is not None and args.augmented is not None:
        report = verify_binding(args.original, args.augmented, args.require_explicit_zero, args.relation)
        ok = report["status"] == "PASS"
    else:
        parser.error("Pass original and augmented paths, or use --batch")
    encoded = json.dumps(report, indent=2) + "\n"
    if args.report:
        args.report.write_text(encoded, encoding="utf-8")
    else:
        print(encoded, end="")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
