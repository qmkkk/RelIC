#!/usr/bin/env python3
"""Find and replay a legal secret-divergence and activity witness on an AIGER miter.

The manifest names the secret PI ports and active-state latch patterns in each
copy. It also names every sticky violation latch used to fold an assumption
into the bad property. Yosys maps bind port names to the original AIGER order.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time

from augment_aig_rel import AigBuilder, write_leb128
from verify_model_binding import parse_aiger


def make_monitor(model, pairs, activity, reset_pis, folded):
    # Append one latch for prefix legality. Preserve original PI/latch and AND ordinals.
    inputs, latches = len(model.inputs), len(model.latches)
    first_and = 2 * (inputs + latches + 1)

    def renumber(lit):
        return lit + 2 if lit >= first_and else lit

    ands = [tuple(renumber(lit) for lit in edges) for edges in model.ands.values()]
    aig = AigBuilder(first_and // 2 + 1, ands)
    different = aig.make_or_tree([aig.make_xor(a, b) for a, b in pairs])
    illegal = aig.make_or_tree([first_and, *(renumber(lit) for lit in folded),
                                *(renumber(lit) ^ 1 for lit in model.constraints)])
    active_left, active_right = (aig.make_or_tree(group) for group in activity)
    active = aig.make_and(active_left, active_right)
    active = aig.make_and(active, aig.make_or_tree(reset_pis) ^ 1)
    goal = aig.make_and(aig.make_and(different, active), illegal ^ 1)

    total_latches = latches + 1
    gates = len(aig.ands)
    out = bytearray(f"aig {inputs + total_latches + gates} {inputs} {total_latches} 0 {gates} 1\n".encode())
    for nxt in [*(renumber(nxt) for _, nxt, _ in model.latches), illegal]:
        out.extend(f"{nxt} 0\n".encode())
    out.extend(f"{goal}\n".encode())
    for i, (a, b) in enumerate(aig.ands, aig.first_and_var):
        write_leb128(2 * i - a, out)
        write_leb128(a - b, out)
    return bytes(out)


def read_witness(path, inputs, latches):
    lines = path.read_text().splitlines()
    if lines[:3] != ["1", "b0", "0" * latches] or "." not in lines[3:]:
        raise ValueError("Invalid monitor witness header or terminator")
    frames = lines[3:lines.index(".", 3)]
    if not frames or any(len(frame) != inputs or set(frame) - {"0", "1"} for frame in frames):
        raise ValueError("Invalid monitor input vector")
    return frames


def replay(model, frames, pairs, activity, reset_pis, folded):
    """Simulate the concrete ABC witness directly on the original gate graph."""
    state = [0] * len(model.latches)
    for frame_number, frame in enumerate(frames):
        values = dict(zip(model.inputs, map(int, frame)))
        values.update((lhs, bit) for (lhs, _, _), bit in zip(model.latches, state))
        values[0] = 0

        def evaluate(lit):
            return values[lit & ~1] ^ (lit & 1)

        for lhs, (a, b) in model.ands.items():
            values[lhs] = evaluate(a) & evaluate(b)
        if any(evaluate(lit) for lit in folded) or not all(evaluate(lit) for lit in model.constraints):
            raise ValueError(f"Illegal witness at frame {frame_number}")
        left = "".join(str(evaluate(a)) for a, _ in pairs)
        right = "".join(str(evaluate(b)) for _, b in pairs)
        active = [[evaluate(lit) for lit in group] for group in activity]
        in_reset = any(evaluate(lit) for lit in reset_pis)
        state = [evaluate(nxt) for _, nxt, _ in model.latches]
    if left == right or in_reset or not all(any(group) for group in active):
        raise ValueError("Original-model replay did not confirm divergence and activity")
    divergence = {"frame": len(frames) - 1, "copy1_bits_lsb_first": left, "copy2_bits_lsb_first": right}
    return {"secret_divergence": divergence, "activity_frame": len(frames) - 1,
            "active_latches": [[lit for lit, value in zip(group, vals) if value]
                               for group, vals in zip(activity, active)],
            "legal_prefix_frames": len(frames)}


def check_design(original, pi_map, relation, spec, abc, frames, timeout, artifact_dir):
    data = original.read_bytes()
    model = parse_aiger(data)
    if model.encoding != "aig" or model.justice or model.fairness:
        raise ValueError("The monitor requires a binary safety AIGER")
    if any(reset != 0 for _, _, reset in model.latches):
        raise ValueError("The monitor requires definite zero initialization")
    ports = {}
    for line in pi_map.read_text().splitlines():
        fields = line.split()
        if fields and fields[0] == "input":
            _, index, bit, name = fields
            ports.setdefault(name, {})[int(bit)] = model.inputs[int(index)]
    secret_left, secret_right = spec["secret_ports"]
    p1, p2 = ports[secret_left], ports[secret_right]
    if not p1 or p1.keys() != p2.keys() or set(p1.values()) & set(p2.values()):
        raise ValueError("Secret words must be nonempty, distinct and bit-aligned")
    pairs = [(p1[bit], p2[bit]) for bit in sorted(p1)]
    reset_pis = [lit for port in spec.get("active_high_reset_ports", []) for lit in ports[port].values()]
    latch_by_name = {}
    for line in relation.read_text().splitlines():
        fields = line.split()
        if fields and fields[0].isdigit():
            latch_by_name[fields[4]] = model.latches[int(fields[0])]
    activity_names = [[name for name in latch_by_name if re.fullmatch(pattern, name)]
                      for pattern in spec["activity_latch_patterns"]]
    if len(activity_names) != 2 or not all(activity_names):
        raise ValueError("Expected a nonempty activity latch set in both copies")
    activity = [[latch_by_name[name][0] for name in group] for group in activity_names]
    folded_names = spec["folded_violation_latches"]
    folded = []

    def conjuncts(root):
        pending, terms, seen = [root], set(), set()
        while pending:
            lit = pending.pop()
            if lit not in seen:
                seen.add(lit)
                if lit in model.ands:
                    pending.extend(model.ands[lit])
                else:
                    terms.add(lit)
        return terms

    bad_properties = model.bads or model.outputs
    for name in folded_names:
        lhs, nxt, _ = latch_by_name[name]
        guard = conjuncts(nxt ^ 1)
        if (lhs ^ 1) not in guard:
            raise ValueError(f"{name} does not have the expected sticky OR update")
        if not bad_properties or any(not guard <= conjuncts(bad) for bad in bad_properties):
            raise ValueError(f"The legal guard for {name} was not found in the actual bad property")
        folded.append(nxt)

    monitor = make_monitor(model, pairs, activity, reset_pis, folded)
    result = {"status": "NO_WITNESS_WITHIN_BOUND", "original_sha256": hashlib.sha256(data).hexdigest(),
              "map_sha256": hashlib.sha256(pi_map.read_bytes()).hexdigest(),
              "relation_sha256": hashlib.sha256(relation.read_bytes()).hexdigest(),
              "monitor_sha256": hashlib.sha256(monitor).hexdigest(),
              "secret_ports": spec["secret_ports"], "secret_pi_literals": pairs,
              "activity_latches": activity_names, "activity_description": spec["activity_description"],
              "active_high_reset_ports": spec.get("active_high_reset_ports", []),
              "folded_violation_latches": folded_names, "folded_violation_next_literals": folded,
              "aiger_constraint_literals": model.constraints}
    with tempfile.TemporaryDirectory(prefix="nonvacuity-") as directory:
        directory = Path(directory)
        aig, witness = directory / "monitor.aig", directory / "witness.cex"
        aig.write_bytes(monitor)
        cmd = f'read "{aig}"; bmc3 -F {frames} -T {timeout}; write_cex -a -t "{witness}"'
        started = time.perf_counter()
        process = subprocess.run([abc, "-s", "-c", cmd], capture_output=True, text=True, timeout=timeout + 5)
        result["bmc_wall_s"] = time.perf_counter() - started
        result["abc_output"] = (process.stdout + process.stderr).strip().replace(str(directory), "<temp>")
        hit = re.search(r"was asserted in frame\s+(\d+)", process.stdout)
        if process.returncode != 0:
            result["status"] = "ERROR"
        elif hit:
            concrete = read_witness(witness, len(model.inputs), len(model.latches) + 1)
            if len(concrete) != int(hit[1]) + 1:
                raise ValueError("ABC witness length disagrees with its reported frame")
            result.update(replay(model, concrete, pairs, activity, reset_pis, folded))
            result.update(status="PASS", witness_sha256=hashlib.sha256(witness.read_bytes()).hexdigest())
        elif "time limit" in process.stdout.lower():
            result["status"] = "TIMEOUT"
        if artifact_dir:
            artifact_dir.mkdir(parents=True, exist_ok=True)
            (artifact_dir / aig.name).write_bytes(monitor)
            if witness.is_file():
                (artifact_dir / "nonvacuity.cex").write_bytes(witness.read_bytes())
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, required=True, help="Directory containing original model subdirectories")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--artifacts", type=Path)
    parser.add_argument("--abc", default="/usr/bin/yosys-abc")
    parser.add_argument("--frames", type=int, default=64)
    parser.add_argument("--timeout", type=int, default=60)
    args = parser.parse_args()
    if args.frames < 1 or args.timeout < 1:
        parser.error("Frame bound and timeout must be positive")
    rows = {}
    manifest = json.loads(args.manifest.read_bytes())
    for name, spec in manifest.items():
        directory = args.models / name
        try:
            rows[name] = check_design(directory / "original.aig", directory / "original.map",
                                      directory / "original.relation", spec, args.abc, args.frames,
                                      args.timeout, args.artifacts / name if args.artifacts else None)
        except subprocess.TimeoutExpired:
            rows[name] = {"status": "TIMEOUT"}
        except (OSError, ValueError, KeyError, IndexError) as error:
            rows[name] = {"status": "ERROR", "error": str(error)}
    report = {"passed": sum(row["status"] == "PASS" for row in rows.values()), "total": len(rows),
              "max_frames": args.frames, "time_limit_s": args.timeout,
              "abc_sha256": hashlib.sha256(Path(args.abc).read_bytes()).hexdigest(),
              "manifest_sha256": hashlib.sha256(args.manifest.read_bytes()).hexdigest(), "designs": rows}
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Non-vacuity: {report['passed']}/{report['total']} PASS")
    return 0 if rows and report["passed"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
