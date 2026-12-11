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


def verify_binding(original: Path, augmented: Path, require_explicit_zero=False):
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
    parser.add_argument("--report", type=Path)
    parser.add_argument("--require-explicit-zero", action="store_true",
                        help="Require a literal zero reset field on every latch")
    args = parser.parse_args()
    if args.batch is not None and args.original is None and args.augmented is None:
        rows = {}
        for directory in sorted(args.batch.iterdir()):
            if directory.is_dir():
                rows[directory.name] = verify_binding(directory / "original.aig", directory / "rel_aug.aig",
                                                      args.require_explicit_zero)
        report = {"passed": sum(row["status"] == "PASS" for row in rows.values()), "total": len(rows),
                  "designs": rows}
        ok = bool(rows) and report["passed"] == report["total"]
    elif args.batch is None and args.original is not None and args.augmented is not None:
        report = verify_binding(args.original, args.augmented, args.require_explicit_zero)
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
