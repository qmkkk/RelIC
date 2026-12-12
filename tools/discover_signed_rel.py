#!/usr/bin/env python3
"""
Domain-Agnostic Valid-Trace Relational Discovery (Theorem 5).
Given ANY raw (original.aig, original.relation):
  1. Automatically detects sticky assumption-violation latch(es) `next(a) = OR(a, viol)`
     entering `Bad` negatively (zero hardcoded signal names).
  2. Samples N=64 diverse valid PI vectors per cycle satisfying `viol == 0` via Z3/SAT
     and runs 64-bit bit-parallel simulation of `original.aig` for T=40 cycles.
  3. Discovers exact signed & cross-word bit-level relations (EQ / COMPL / mixed-field slices)
     between Copy-1 and Copy-2 equal-width RTL words!
"""
import random, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from augment_aig_rel import parse_aig, parse_relation, split_word_bit


def find_assume_latch(aig, sym_map):
    """Find sticky shared latch a with next(a) = OR(a, f) = NAND(~a, ~f)."""
    I, L = aig["I"], aig["L"]
    ands = aig["ands"]
    lats = aig["latches"]
    sticky = []
    for r in range(L):
        if sym_map[r] != r:
            continue
        nxt = lats[r][0]
        if (nxt & 1) == 1 and (nxt >> 1) > I + L:
            r0, r1 = ands[(nxt >> 1) - I - L - 1]
            lo_neg = 2 * (I + 1 + r) + 1
            if r0 == lo_neg or r1 == lo_neg:
                other = r1 if r0 == lo_neg else r0
                sticky.append((r, other ^ 1))  # (latch_id, viol_lit)
    return sticky


def sample_valid_traces(aig, sticky, n_traces=64, n_cycles=64, seed=42):
    """Use Z3 CLI on ONLY the tiny combinational cone of viol_lit to sample valid PI assignments,
    then run 64-way bit-parallel simulation of original.aig!"""
    import subprocess, shutil
    z3_bin = shutil.which("z3")
    rng = random.Random(seed)
    I, L = aig["I"], aig["L"]
    ands = aig["ands"]
    lats = aig["latches"]

    # Check which PIs and latches appear in viol_lit cone
    viol_lits = [vl for _, vl in sticky]
    vis = set(); st = [vl >> 1 for vl in viol_lits]
    viol_pis, viol_lats, viol_ands = set(), set(), []
    while st:
        v = st.pop()
        if v == 0 or v in vis: continue
        vis.add(v)
        if 1 <= v <= I: viol_pis.add(v - 1)
        elif I < v <= I + L: viol_lats.add(v - I - 1)
        else:
            r0, r1 = ands[v - I - L - 1]
            viol_ands.append(v)
            st.append(r0 >> 1); st.append(r1 >> 1)
    viol_ands.sort()

    # Build SMT2 for viol == 0
    pure_pi = (len(viol_lats) == 0)
    pi_pool = []
    if pure_pi and viol_pis:
        vp_list = sorted(viol_pis)
        smt = ["(set-logic QF_UF)"]
        for p in vp_list:
            smt.append(f"(declare-const p{p} Bool)")
        for v in viol_ands:
            smt.append(f"(declare-const a{v} Bool)")
        def slit(lit):
            v = lit >> 1; inv = (lit & 1) == 1
            if v == 0: base = "false"
            elif 1 <= v <= I: base = f"p{v-1}"
            else: base = f"a{v}"
            return f"(not {base})" if inv else base
        for v in viol_ands:
            r0, r1 = ands[v - I - L - 1]
            smt.append(f"(assert (= a{v} (and {slit(r0)} {slit(r1)})))")
        for vl in viol_lits:
            smt.append(f"(assert (not {slit(vl)}))")

        if not z3_bin:
            raise RuntimeError("Z3 is required for input-constrained discovery")
        proc = subprocess.Popen([z3_bin, "-T:60", "-in"], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            proc.stdin.write("\n".join(smt) + "\n")
            proc.stdin.flush()

            for _ in range(n_traces * 2):
                perm = list(vp_list); rng.shuffle(perm)
                seed_i = rng.randint(1, 1000000)
                rp = rng.choice(vp_list)
                rv = "true" if rng.randint(0, 1) else "false"
                proc.stdin.write(f"(set-option :smt.random_seed {seed_i})\n(push)\n")
                chosen_k = rng.sample(vp_list, min(len(vp_list), 8))
                assumps = [f"(assert (= p{p} {'true' if rng.randint(0,1) else 'false'}))" for p in chosen_k]
                proc.stdin.write("\n".join(assumps) + "\n(check-sat)\n")
                proc.stdin.flush()
                ans = proc.stdout.readline().strip()
                if ans == "unsat":
                    proc.stdin.write("(pop)\n(push)\n(check-sat)\n")
                    proc.stdin.flush()
                    ans = proc.stdout.readline().strip()
                if ans != "sat":
                    raise RuntimeError(f"No admissible stimulus from Z3: {ans!r}")
                if ans == "sat":
                    proc.stdin.write("(get-value (" + " ".join(f"p{p}" for p in vp_list) + "))\n")
                    proc.stdin.flush()
                    lines = []
                    while True:
                        ln = proc.stdout.readline()
                        if not ln or ln.lstrip().startswith("(error"):
                            raise RuntimeError(f"Incomplete Z3 response: {ln!r}")
                        lines.append(ln)
                        if ln.strip().endswith("))"):
                            break
                    txt = " ".join(lines)
                    import re
                    vec = {int(m.group(1)): (m.group(2) == "true") for m in re.finditer(r"\(p(\d+)\s+(true|false)\)", txt)}
                    if set(vec) != set(vp_list):
                        raise RuntimeError("Incomplete Z3 input assignment")
                    pi_pool.append(vec)
                proc.stdin.write("(pop)\n")
            proc.stdin.write("(exit)\n")
            proc.stdin.flush()
            if proc.wait(timeout=5):
                raise RuntimeError("Z3 exited with a nonzero status")
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait()
            proc.stdin.close()
            proc.stdout.close()

    # Bit-parallel 64-trace simulation
    MASK = (1 << n_traces) - 1
    lat_val = [0] * L
    history = []
    # Also force reset=0 after cycle 1? Notice reset is a PI! Random reset=1 half the time clears cache constantly!
    # So set each PI independently with low reset probability? Better: simulate half traces with normal random PIs
    # and half with sparse-1 PIs (10% probability of 1) so reset=0 runs long sequences!
    def rand_sparse(prob_1=0.5):
        if prob_1 == 0.5:
            return rng.getrandbits(n_traces)
        v = 0
        for b in range(n_traces):
            if rng.random() < prob_1:
                v |= (1 << b)
        return v

    for t in range(n_cycles):
        # Mix 32 traces at p=0.5, 32 traces with low-prob control (p=0.02) for deep FSM runs without frequent reset!
        pi_val = []
        for i in range(I):
            lo = rng.getrandbits(n_traces // 2)
            hi = 0
            for b in range(n_traces // 2, n_traces):
                # Use varied probabilities across lanes so some lanes never assert reset while asserting read/write/valid!
                prob = 0.02 if (b % 4 == 0) else (0.5 if (i % 2 == 0) else 0.15)
                if rng.random() < prob:
                    hi |= (1 << b)
            pi_val.append(lo | hi)
        if pi_pool:
            chosen = [rng.choice(pi_pool) for _ in range(n_traces)]
            for p in viol_pis:
                bits = 0
                for ti in range(n_traces):
                    if chosen[ti].get(p, False):
                        bits |= (1 << ti)
                pi_val[p] = bits
        vals = [0] * (aig["M"] + 1)
        for i in range(I): vals[i + 1] = pi_val[i]
        for r in range(L): vals[I + 1 + r] = lat_val[r]
        for idx, (r0, r1) in enumerate(ands):
            v0 = vals[r0 >> 1] ^ (MASK if (r0 & 1) else 0)
            v1 = vals[r1 >> 1] ^ (MASK if (r1 & 1) else 0)
            vals[I + L + 1 + idx] = v0 & v1
        lat_val = [vals[nxt >> 1] ^ (MASK if (nxt & 1) else 0) for nxt, _ in lats]
        bad_mask = 0
        for r, _ in sticky:
            bad_mask |= lat_val[r]
        if bad_mask == 0:
            history.append(list(lat_val))
    return history, MASK


def discover_signed_relations(aig_path: Path, rel_path: Path):
    t0 = time.perf_counter()
    aig = parse_aig(aig_path)
    rows = parse_relation(rel_path, aig["L"])
    sym_map = [r[1] for r in rows]
    sticky = find_assume_latch(aig, sym_map)
    print(f"Detected sticky assume latches: {[(r, rows[r][4]) for r, _ in sticky]}")
    history, MASK = sample_valid_traces(aig, sticky, n_traces=64, n_cycles=160)
    print(f"Simulated {len(history)} valid cycles x 64 traces in {time.perf_counter()-t0:.2f}s")

    # Group latches into multi-bit words
    words = {}
    for flop, sym, _, _, vname, sname in rows:
        base, bit = split_word_bit(vname)
        if bit >= 0:
            words.setdefault(base, []).append((bit, flop, sym, vname, sname))

    # Partition words into Copy-1 vs Copy-2 canonical sides (using base < sym_base)
    c1_words, c2_words = {}, {}
    for base, items in words.items():
        if len(items) < 2: continue
        items.sort(key=lambda x: x[0])
        sbase, _ = split_word_bit(items[0][4])
        if sbase == base or sbase not in words or len(words[sbase]) != len(items):
            continue
        flops = [x[1] for x in items]
        if base < sbase:
            c1_words[base] = (flops, sbase)
            c2_words[sbase] = (sorted(words[sbase], key=lambda x: x[0]), base)

    # Compute per-word active mask per cycle (traces where word != 0)
    def word_active_masks(flops):
        out = []
        for st in history:
            m = 0
            for f in flops: m |= st[f]
            out.append(m)
        return out

    # Also compute whether a bit EVER took both 0 and 1 (non-constant)
    ever_1 = [0] * aig["L"]
    ever_0 = [0] * aig["L"]
    for st in history:
        for r in range(aig["L"]):
            ever_1[r] |= st[r]
            ever_0[r] |= (MASK ^ st[r])

    c2_flops_map = {b: [x[1] for x in items] for b, (items, _) in c2_words.items()}

    discovered = []
    for b1, (f1s, sb1) in sorted(c1_words.items()):
        w = len(f1s)
        # Skip words that never become non-zero in simulation
        act1 = word_active_masks(f1s)
        if not any(act1):
            continue
        # Compare b1 against ALL equal-width Copy-2 words b2
        best_cand = None
        for b2, f2s in sorted(c2_flops_map.items()):
            if len(f2s) != w: continue
            act2 = word_active_masks(f2s)
            eq_bits, nc_bits = [], []
            for bi in range(w):
                r1, r2 = f1s[bi], f2s[bi]
                # Check EQ across ALL valid cycles
                all_eq = True
                all_nc_act = True
                act_cnt = 0
                for ci, st in enumerate(history):
                    if st[r1] != st[r2]:
                        all_eq = False
                    am = act1[ci] | act2[ci]
                    if am:
                        act_cnt += bin(am).count("1")
                        if ((st[r1] ^ st[r2]) & am) != am:
                            all_nc_act = False
                if all_eq and (ever_1[r1] != 0):
                    eq_bits.append(bi)
                elif all_nc_act and act_cnt >= 32:
                    nc_bits.append(bi)
            score = len(eq_bits) + len(nc_bits)
            # Require high coverage (>= 75% of word width OR >= 8 bits)
            if score >= max(2, int(0.75 * w)):
                # Prefer same-name partner on ties, else highest score
                key = (score, 1 if b2 == sb1 else 0)
                if best_cand is None or key > best_cand[0]:
                    best_cand = (key, b2, eq_bits, nc_bits)
        if best_cand is not None:
            _, b2, eq_bits, nc_bits = best_cand
            tag = "SAME" if b2 == sb1 else "CROSS"
            print(f"  [{tag:5s}] {b1:32s} <-> {b2:32s}  w={w:2d}  EQ={len(eq_bits):2d}  COMPL={len(nc_bits):2d}")
            discovered.append((b1, b2, eq_bits, nc_bits))
    return discovered


if __name__ == "__main__":
    d = Path(sys.argv[1])
    discover_signed_relations(d / "original.aig", d / "original.relation")
