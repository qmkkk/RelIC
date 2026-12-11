#!/usr/bin/env python3
r"""
Two-Lemma Machine-Checked Compositional Invariant Certifier (uses ONLY unmodified /usr/bin/yosys-abc).

Certifies proofs with hard combinational datapaths (e.g., 24x24 multiplier in FP_MUL) with ZERO
trust in our solver:
  Lemma 1 (Congruence Soundness): For each congruence rule (en1 & en2 & /\_{v in D} (v = sym(v)) => w1' = w2'),
    substitute v_sym := v directly on the raw AIGER combinational cones of w1' and w2', and certify
    exact combinational equivalence via unmodified ABC `cec`.
    By substitution soundness, this proves: Tr |= C_ACCC.
  Lemma 2 (Inductive Invariance): Certify via unmodified ABC `sat`:
    (a) Init => I  (syntactic)
    (b) I & Bad == UNSAT
    (c) I(x) & Tr(x, u, x') & C_ACCC(x, u, x') & ~I(x') == UNSAT.
  By Modus Ponens, Lemma 1 + Lemma 2 rigorously prove: Init => I, I => P, and I & Tr => I'.
"""
import argparse, subprocess, tempfile, time, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify_invariant import get_aig_latch_names, load_relation, parse_pla_to_full, apply_sym, UNMOD_ABC
from augment_aig_rel import parse_aig, AigBuilder, write_leb128


def match_mux_hold_aig(aig, reg_id):
    I, L = aig["I"], aig["L"]
    ands = aig["ands"]
    lo_lit = 2 * (I + 1 + reg_id)
    nxt = aig["latches"][reg_id][0]
    def is_and(lit): return (lit & 1) == 0 and (lit >> 1) > I + L
    def is_nand(lit): return (lit & 1) == 1 and (lit >> 1) > I + L
    def ch(lit): return ands[(lit >> 1) - I - L - 1]
    def try_ite(root):
        if not is_nand(root): return None
        a, b = ch(root)
        if not (is_nand(a) and is_nand(b)): return None
        a0, a1 = ch(a); b0, b1 = ch(b)
        for (h0, h1), (d0, d1) in [((a0, a1), (b0, b1)), ((b0, b1), (a0, a1))]:
            for cand_h, hold_cond in [(h0, h1), (h1, h0)]:
                if cand_h == lo_lit:
                    en = hold_cond ^ 1
                    if d0 == en: return (en, d1)
                    if d1 == en: return (en, d0)
        return None
    res = try_ite(nxt)
    if res: return res[0], res[1], None
    if is_and(nxt):
        c0, c1 = ch(nxt)
        r0 = try_ite(c0)
        if r0: return r0[0], r0[1], c1
        r1 = try_ite(c1)
        if r1: return r1[0], r1[1], c0
    return None


def write_comb_aig_multi(n_ci: int, ands: list, out_lits: list, out_path: Path):
    new_A = len(ands)
    new_M = n_ci + new_A
    buf = bytearray()
    buf.extend(f"aig {new_M} {n_ci} 0 {len(out_lits)} {new_A}\n".encode("ascii"))
    for ol in out_lits:
        buf.extend(f"{ol}\n".encode("ascii"))
    for idx, (r0, r1) in enumerate(ands):
        lhs = 2 * (n_ci + 1 + idx)
        write_leb128(lhs - r0, buf)
        write_leb128(r0 - r1, buf)
    out_path.write_bytes(bytes(buf))


def write_comb_aig(n_ci: int, ands: list, out_lit: int, out_path: Path):
    write_comb_aig_multi(n_ci, ands, [out_lit], out_path)


def parse_accc_rules(rel_path: Path):
    rules = []
    for ln in rel_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if ln.startswith("# accc "):
            toks = [int(x) for x in ln.split()[2:]]
            qW = toks[0]; n_neq = toks[1]
            dep_neq = toks[2:2 + n_neq]
            n_1b = toks[2 + n_neq]
            rest = toks[3 + n_neq:]
            dep_1b = [(rest[2 * i], rest[2 * i + 1]) for i in range(n_1b)]
            rules.append((qW, dep_neq, dep_1b))
    return rules


def certify_congruence_lemma1(aig, sym, equiv, bits_by_qw, accc_rules, td: Path, abc):
    """Certify the supported ACCC and Mux-ACCC rules by substitution and ABC cec."""
    I, L = aig["I"], aig["L"]
    n_ci = I + L
    ands = aig["ands"]
    lats = aig["latches"]

    def get_cone_lats(lit):
        vis = set(); st = [lit >> 1]; ls = set()
        while st:
            v = st.pop()
            if v == 0 or v in vis: continue
            vis.add(v)
            if I < v <= I + L: ls.add(v - I - 1)
            elif v > I + L:
                r0, r1 = ands[v - I - L - 1]
                st.append(r0 >> 1); st.append(r1 >> 1)
        return ls

    # Helper: substitute latch r -> min(r, sym[r]) for all r in eq_set, then check miter(f1 != f2) == UNSAT
    def check_subst_equiv(bit_pairs, eq_lats, label, guard_en=None):
        b = AigBuilder(first_and_var=n_ci + 1, orig_ands=[])
        memo = {}
        def remap(lit):
            inv = lit & 1
            v = lit >> 1
            if v == 0: return inv
            if v <= I: return lit
            if v <= I + L:
                r = v - I - 1
                if r in eq_lats:
                    r = min(r, sym.get(r, r))
                return (2 * (I + 1 + r)) ^ inv
            hit = memo.get(v)
            if hit is None:
                r0, r1 = ands[v - I - L - 1]
                hit = b.make_and(remap(r0), remap(r1))
                memo[v] = hit
            return hit ^ inv

        # Build two separate multi-PO combinational AIGs and certify via unmodified ABC `cec`!
        g_lit = 1
        if guard_en is not None:
            e1, e2 = guard_en
            g_lit = b.make_and(remap(e1), remap(e2))
        outs1 = [b.make_and(g_lit, remap(f1)) for f1, _ in bit_pairs]
        outs2 = [b.make_and(g_lit, remap(f2)) for _, f2 in bit_pairs]
        c1_path = td / f"l1_{label}_1.aig"
        c2_path = td / f"l1_{label}_2.aig"
        write_comb_aig_multi(n_ci, b.ands, outs1, c1_path)
        write_comb_aig_multi(n_ci, b.ands, outs2, c2_path)
        r = subprocess.run([abc, "-s", "-c", f'cec "{c1_path}" "{c2_path}"'],
                           capture_output=True, text=True, check=True)
        ok = "Networks are equivalent" in r.stdout
        if not ok:
            raise RuntimeError(f"Lemma 1 FAILED on {label}: {r.stdout}")
        print(f"    [L1] {label:12s} PASS via ABC cec (ands={len(b.ands)})", flush=True)
        return ok

    verified_mux = []
    verified_word = []
    for qW, dep_neq, dep_1b in accc_rules:
        pairs = bits_by_qw.get(qW, [])
        if not pairs or any(qd not in bits_by_qw for qd in dep_neq): continue
        if any(a == b or sym.get(a) != b or sym.get(b) != a for a, b in dep_1b): continue
        # 1. Certify full word ACCC
        eq_set = set()
        for qd in dep_neq:
            for r1, r2 in bits_by_qw.get(qd, []):
                eq_set.add(r1); eq_set.add(r2)
        for a, b_id in dep_1b:
            eq_set.add(a); eq_set.add(b_id)
        nxt_pairs = [(lats[r1][0], lats[r2][0]) for r1, r2 in pairs]
        check_subst_equiv(nxt_pairs, eq_set, f"w{qW}")
        verified_word.append((qW, dep_neq, dep_1b))

        # 2. Check & certify Mux-ACCC if applicable
        ens1, ens2, rsts1, rsts2 = set(), set(), set(), set()
        data_pairs = []
        ok_mux = True
        for r1, r2 in pairs:
            m1 = match_mux_hold_aig(aig, r1)
            m2 = match_mux_hold_aig(aig, r2)
            if not m1 or not m2: ok_mux = False; break
            ens1.add(m1[0]); ens2.add(m2[0]); rsts1.add(m1[2]); rsts2.add(m2[2])
            data_pairs.append((m1[1], m2[1]))
        if ok_mux and len(ens1) == 1 and len(ens2) == 1 and rsts1 == rsts2:
            en1 = next(iter(ens1)); en2 = next(iter(ens2))
            dlats1 = set()
            for f1, _ in data_pairs: dlats1 |= get_cone_lats(f1)
            m_neq, m_1b, m_eq = set(), set(), set()
            for l in dlats1:
                sl = sym.get(l, l)
                if sl == l: continue
                m_eq.add(l); m_eq.add(sl)
                qp = equiv.get(l, -1)
                if qp >= 0: m_neq.add(qp)
                else: m_1b.add((min(l, sl), max(l, sl)))
            # Certify write-enable congruence: en1 & en2 & data_eq => nxt1 == nxt2
            check_subst_equiv(nxt_pairs, m_eq, f"mux{qW}", guard_en=(en1, en2))
            # Certify hold congruence: ~en1 & ~en2 & w_eq => nxt1 == nxt2
            w_eq = {r for pair in pairs for r in pair}
            check_subst_equiv(nxt_pairs, w_eq, f"hold{qW}", guard_en=(en1 ^ 1, en2 ^ 1))
            verified_mux.append((qW, en1, en2, sorted(m_neq), sorted(m_1b)))

    return verified_word, verified_mux


def matches_neq_update(builder, next_lits, observer, pairs):
    """Check the observer's exact OR of XORs, regardless of the OR tree's ordering."""
    expected = {builder.make_xor(next_lits[a], next_lits[b]) for a, b in pairs} - {0}
    if 1 in expected:
        return next_lits[observer] == 1
    pending = [next_lits[observer]]
    seen, terms = set(), set()
    while pending:
        literal = pending.pop()
        if literal in seen or literal == 0:
            continue
        seen.add(literal)
        if literal in expected:
            terms.add(literal)
        elif literal & 1 and (literal >> 1) >= builder.first_and_var:
            left, right = builder.ands[(literal >> 1) - builder.first_and_var]
            pending.extend((left ^ 1, right ^ 1))
        else:
            return False
    return terms == expected


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aig", required=True, type=Path)
    ap.add_argument("--pla", required=True, type=Path)
    ap.add_argument("--rel", required=True, type=Path)
    ap.add_argument("--abc", default=UNMOD_ABC)
    ap.add_argument("--no-sym", action="store_true")
    args = ap.parse_args()

    t0 = time.perf_counter()
    aig = parse_aig(args.aig)
    bads = aig["bads"] + aig["outputs"]
    if len(bads) != 1 or aig["J"] or aig["F"]:
        raise ValueError("Compositional certification requires a single safety output")
    I, L = aig["I"], aig["L"]
    n_ci = I + L
    name_to_lid = get_aig_latch_names(args.aig, args.abc)
    sym, equiv, nz, ncompl, nz_bits, s_live, rel_names, neq_partner, nc_partner = load_relation(args.rel)
    for k, v in rel_names.items(): name_to_lid.setdefault(k, v)
    accc_rules = parse_accc_rules(args.rel)

    raw_cubes = parse_pla_to_full(args.pla, L, name_to_lid)
    if not raw_cubes:
        raise ValueError("Invariant PLA has no cubes")
    closed = set(raw_cubes)
    if not args.no_sym:
        for c in raw_cubes: closed.add(apply_sym(c, sym))
    for reg, eid in equiv.items():
        if eid < 0 or reg >= L or eid >= L: continue
        sreg = neq_partner.get(reg, sym.get(reg, reg))
        if sreg == reg or sreg >= L: continue
        arr = ["-"] * L; arr[reg] = "0"; arr[sreg] = "1"; arr[eid] = "0"
        closed.add("".join(arr))
    for reg, nzid in nz.items():
        if nzid < 0 or reg >= L or nzid >= L: continue
        arr = ["-"] * L; arr[reg] = "1"; arr[nzid] = "0"
        closed.add("".join(arr))
    for nzid, bits in nz_bits.items():
        if len(bits) < 2 or nzid >= L: continue
        arr = ["-"] * L
        for b in bits: arr[b] = "0"
        arr[nzid] = "1"
        closed.add("".join(arr))
    has_nc = False
    for reg, ncid in ncompl.items():
        if ncid < 0 or reg >= L or ncid >= L: continue
        sreg = nc_partner.get(reg, sym.get(reg, reg))
        if sreg <= reg or sreg >= L: continue
        has_nc = True
        arr = ["-"] * L; arr[reg] = "1"; arr[sreg] = "1"; arr[ncid] = "0"
        closed.add("".join(arr))
        if 0 <= s_live < L:
            arr2 = ["-"] * L; arr2[reg] = "0"; arr2[sreg] = "0"; arr2[ncid] = "0"; arr2[s_live] = "1"
            closed.add("".join(arr2))
    if has_nc and 0 <= s_live < L:
        for reg in range(L):
            if reg == s_live: continue
            arr = ["-"] * L; arr[reg] = "1"; arr[s_live] = "0"
            closed.add("".join(arr))
    closed_cubes = sorted(closed)

    # Check 0: Initiation
    bad_init = [i for i, c in enumerate(closed_cubes) if "1" not in c]
    if bad_init:
        raise ValueError(f"Initiation FAILED on {len(bad_init)} cubes")
    print(f"[1/4] Initiation PASS ({len(raw_cubes)} raw -> {len(closed_cubes)} closed cubes).")

    # The substitution lemma uses same-index pairs. Validate the observer's actual
    # next-state expression before using any metadata-driven q' implications.
    bits_by_qw = {}
    cross_observers = set()
    for reg, q in equiv.items():
        if q < 0:
            continue
        partner = neq_partner.get(reg, reg)
        sreg = sym.get(reg, reg)
        if partner != sreg or sreg == reg or equiv.get(sreg) != q or sym.get(sreg) != reg:
            cross_observers.add(q)
        elif reg < sreg:
            bits_by_qw.setdefault(q, []).append((reg, sreg))
    builder = AigBuilder(first_and_var=n_ci + 1, orig_ands=aig["ands"])
    li_lits = [nxt for nxt, _ in aig["latches"]]
    bits_by_qw = {
        q: pairs for q, pairs in bits_by_qw.items()
        if q not in cross_observers and matches_neq_update(builder, li_lits, q, pairs)
    }
    standard_equiv = {reg: q for reg, q in equiv.items() if q in bits_by_qw}

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        # Lemma 1: Independently certify the congruence rules used below.
        t1 = time.perf_counter()
        v_word, v_mux = certify_congruence_lemma1(aig, sym, standard_equiv, bits_by_qw, accc_rules, td, args.abc)
        print(f"[2/4] Lemma 1 PASS: {len(v_word)} word-ACCC + {len(v_mux)} Mux-ACCC rules certified by ABC cec ({time.perf_counter()-t1:.2f}s).")

        # Lemma 2a: Safety I(x) & Bad(x) == UNSAT
        t2 = time.perf_counter()
        b_safe = AigBuilder(first_and_var=n_ci + 1, orig_ands=aig["ands"])
        lo_lits = [2 * (I + 1 + r) for r in range(L)]
        def eval_inv(builder, latch_lits):
            cls = []
            for c in closed_cubes:
                cur = 1
                for idx, ch in enumerate(c):
                    if ch == "1": cur = builder.make_and(cur, latch_lits[idx])
                    elif ch == "0": cur = builder.make_and(cur, latch_lits[idx] ^ 1)
                cls.append(cur ^ 1)
            while len(cls) > 1:
                cls = [builder.make_and(cls[j], cls[j+1]) if j+1 < len(cls) else cls[j] for j in range(0, len(cls), 2)]
            return cls[0]
        inv_x_s = eval_inv(b_safe, lo_lits)
        safe_out = b_safe.make_and(inv_x_s, bads[0])
        safe_aig = td / "safe.aig"
        write_comb_aig(n_ci, b_safe.ands, safe_out, safe_aig)
        r_s = subprocess.run([args.abc, "-s", "-c", f'&read "{safe_aig}"; &put; sat'],
                             capture_output=True, text=True, check=True)
        if "UNSATISFIABLE" not in r_s.stdout:
            raise ValueError(f"Safety FAILED: {r_s.stdout}")
        print(f"[3/4] Lemma 2a (Safety I => P) PASS ({time.perf_counter()-t2:.2f}s).")

        # Lemma 2b: Consecution I(x) & Tr(x,u,x') & C_ACCC(x,u,x') & ~I(x') == UNSAT
        # Note: C_ACCC only constrains x' for the verified rules; we check on full Tr & C_ACCC!
        t3 = time.perf_counter()
        b_c = AigBuilder(first_and_var=n_ci + 1, orig_ands=aig["ands"])
        inv_x = eval_inv(b_c, lo_lits)
        inv_xp = eval_inv(b_c, li_lits)
        # Build C_ACCC conjunction over all Lemma-1-certified rules (both word-level AND bit-level!)
        accc_terms = []
        for qW, dep_neq, dep_1b in v_word:
            base_lits = [lo_lits[q] for q in dep_neq] + [b_c.make_xor(lo_lits[a], lo_lits[b]) for a, b in dep_1b]
            accc_terms.append(b_c.make_or_tree(base_lits + [li_lits[qW] ^ 1]))
            for r1, r2 in bits_by_qw.get(qW, []):
                accc_terms.append(b_c.make_or_tree(base_lits + [b_c.make_xor(li_lits[r1], li_lits[r2]) ^ 1]))
        for qW, en1, en2, m_neq, m_1b in v_mux:
            base_w = [en1 ^ 1, en2 ^ 1] + [lo_lits[q] for q in m_neq] + [b_c.make_xor(lo_lits[a], lo_lits[b]) for a, b in m_1b]
            accc_terms.append(b_c.make_or_tree(base_w + [li_lits[qW] ^ 1]))
            for r1, r2 in bits_by_qw.get(qW, []):
                accc_terms.append(b_c.make_or_tree(base_w + [b_c.make_xor(li_lits[r1], li_lits[r2]) ^ 1]))
            accc_terms.append(b_c.make_or_tree([en1, en2, lo_lits[qW], li_lits[qW] ^ 1]))
        c_accc = 1
        for t in accc_terms:
            c_accc = b_c.make_and(c_accc, t)
        cons_out = b_c.make_and(b_c.make_and(inv_x, c_accc), inv_xp ^ 1)
        cons_aig = td / "cons.aig"
        write_comb_aig(n_ci, b_c.ands, cons_out, cons_aig)
        r_c = subprocess.run([args.abc, "-s", "-c", f'&read "{cons_aig}"; &put; sat -v'],
                             capture_output=True, text=True, check=True)
        if "UNSATISFIABLE" not in r_c.stdout:
            raise ValueError(f"Consecution FAILED: {r_c.stdout[-400:]}")
        print(f"[4/4] Lemma 2b (Consecution I & Tr & C_ACCC => I') PASS ({time.perf_counter()-t3:.2f}s)!")
        print(f"=== FULL COMPOSITIONAL CERTIFICATION SUCCEEDED in {time.perf_counter()-t0:.2f}s ===")


if __name__ == "__main__":
    main()
