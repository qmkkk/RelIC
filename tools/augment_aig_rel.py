#!/usr/bin/env python3
"""
Pure-AIGER Multi-Relational Observer Augmentation (SymLift-IC3 v3).

Given raw (original.aig, original.relation) with ZERO Verilog rewriting:
  1. Preserves all original PIs, latches (0..L-1), AND gates, and bad-state outputs untouched.
  2. Appends pure observer latches (zero fanout back into original circuit -> exact bijective
     trace equivalence) initialized to 0:
       - s_live:       next = 1                              (0 at t=0, 1 for all t>=1)
       - v_neq(w):     next = OR_{b in w} (b' XOR sym(b)')   (exact 2-way: r1 != r2 at all t>=0)
       - v_nz(w):      next = OR_{b in w} b'                 (exact 2-way: r != 0   at all t>=0)
       - v_ncompl(w):  next = OR_{b in w} (b' XNOR sym(b)')  (exact 2-way for t>=1: r1 != ~r2)
  3. Emits rel_aug.aig and rel_aug.relation (extended 7-column format, backward-compatible with
     SecIC3's first 4 columns: latch sym neq_pred eqinit_pred, plus nz_pred ncompl_pred var sym,
     and header metadata '# s_live <id>').
"""
import argparse
import re
import sys
from pathlib import Path
from typing import Dict, List, Tuple


def read_leb128(buf: bytes, pos: int) -> Tuple[int, int]:
    val = 0
    shift = 0
    while True:
        b = buf[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        if (b & 0x80) == 0:
            return val, pos
        shift += 7


def write_leb128(val: int, out: bytearray) -> None:
    while val >= 0x80:
        out.append((val & 0x7F) | 0x80)
        val >>= 7
    out.append(val)


def parse_aig(path: Path):
    data = path.read_bytes()
    pos = 0

    def next_line() -> bytes:
        nonlocal pos
        nl = data.index(b"\n", pos)
        line = data[pos:nl]
        pos = nl + 1
        return line

    hdr_tokens = next_line().decode("ascii").split()
    assert hdr_tokens[0] == "aig", f"Not binary AIGER: {hdr_tokens[0]}"
    nums = [int(x) for x in hdr_tokens[1:]]
    while len(nums) < 9:
        nums.append(0)
    M, I, L, O, A, B, C, J, F = nums[:9]
    assert M == I + L + A, f"Expected M=I+L+A, got {M} != {I}+{L}+{A}"

    latches: List[Tuple[int, str]] = []
    for _ in range(L):
        parts = next_line().decode("ascii").split()
        nxt = int(parts[0])
        init = parts[1] if len(parts) > 1 else "0"
        if init != "0":
            raise ValueError(f"Non-zero latch init '{init}' not supported yet")
        latches.append((nxt, init))

    outputs = [int(next_line().decode("ascii").strip()) for _ in range(O)]
    bads = [int(next_line().decode("ascii").strip()) for _ in range(B)]
    constraints = [int(next_line().decode("ascii").strip()) for _ in range(C)]

    justices = []
    if J > 0:
        j_sizes = [int(next_line().decode("ascii").strip()) for _ in range(J)]
        for sz in j_sizes:
            justices.append([int(next_line().decode("ascii").strip()) for _ in range(sz)])

    fairnesses = [int(next_line().decode("ascii").strip()) for _ in range(F)]

    ands: List[Tuple[int, int]] = []
    for idx in range(A):
        lhs = 2 * (I + L + 1 + idx)
        d0, pos = read_leb128(data, pos)
        d1, pos = read_leb128(data, pos)
        rhs0 = lhs - d0
        rhs1 = rhs0 - d1
        ands.append((rhs0, rhs1))

    # Remaining bytes are optional symbol table + comment section
    tail = data[pos:]
    sym_lines: List[str] = []
    comment_bytes = b""
    if tail:
        lines = tail.split(b"\n")
        for li, raw in enumerate(lines):
            if raw == b"c":
                comment_bytes = b"\n".join(lines[li:])
                break
            if raw:
                sym_lines.append(raw.decode("ascii", errors="replace"))

    return {
        "M": M, "I": I, "L": L, "O": O, "A": A,
        "B": B, "C": C, "J": J, "F": F,
        "latches": latches,
        "outputs": outputs,
        "bads": bads,
        "constraints": constraints,
        "justices": justices,
        "fairnesses": fairnesses,
        "ands": ands,
        "sym_lines": sym_lines,
        "comment_bytes": comment_bytes,
    }


class AigBuilder:
    def __init__(self, first_and_var: int, orig_ands: List[Tuple[int, int]]):
        self.first_and_var = first_and_var
        self.ands: List[Tuple[int, int]] = list(orig_ands)
        self.strash: Dict[Tuple[int, int], int] = {}
        for idx, (r0, r1) in enumerate(self.ands):
            lhs = 2 * (first_and_var + idx)
            key = (r0, r1) if r0 >= r1 else (r1, r0)
            self.strash[key] = lhs

    def make_and(self, a: int, b: int) -> int:
        if a == 0 or b == 0:
            return 0
        if a == 1:
            return b
        if b == 1:
            return a
        if a == b:
            return a
        if (a ^ b) == 1:
            return 0
        if a < b:
            a, b = b, a
        key = (a, b)
        hit = self.strash.get(key)
        if hit is not None:
            return hit
        lhs = 2 * (self.first_and_var + len(self.ands))
        self.ands.append((a, b))
        self.strash[key] = lhs
        return lhs

    def make_or(self, a: int, b: int) -> int:
        return self.make_and(a ^ 1, b ^ 1) ^ 1

    def make_xor(self, a: int, b: int) -> int:
        # a XOR b = (a & ~b) | (~a & b)
        t1 = self.make_and(a, b ^ 1)
        t2 = self.make_and(a ^ 1, b)
        return self.make_or(t1, t2)

    def make_xnor(self, a: int, b: int) -> int:
        return self.make_xor(a, b) ^ 1

    def make_or_tree(self, lits: List[int]) -> int:
        if not lits:
            return 0
        cur = list(lits)
        while len(cur) > 1:
            nxt = []
            for i in range(0, len(cur), 2):
                if i + 1 < len(cur):
                    nxt.append(self.make_or(cur[i], cur[i + 1]))
                else:
                    nxt.append(cur[i])
            cur = nxt
        return cur[0]


_BIT_SUFFIX_RE = re.compile(r"^(.*)\[(\d+)\]$")


def split_word_bit(name: str) -> Tuple[str, int]:
    m = _BIT_SUFFIX_RE.match(name)
    if m:
        return m.group(1), int(m.group(2))
    return name, -1


def parse_relation(path: Path, n_latches: int):
    rows = []
    for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = ln.strip()
        if not s or s.startswith("latch") or s.startswith("#"):
            continue
        toks = s.split()
        if len(toks) < 6:
            continue
        flop = int(toks[0])
        sym = int(toks[1])
        pred = int(toks[2])
        eqinit = int(toks[3])
        vname = toks[4]
        sname = toks[5]
        rows.append((flop, sym, pred, eqinit, vname, sname))
    assert len(rows) == n_latches, f"Relation rows {len(rows)} != L {n_latches}"
    rows.sort(key=lambda r: r[0])
    return rows


def pi_symmetry(aig, relation: Path) -> dict[int, int]:
    """Read zero-based '# pi INDEX PARTNER' declarations and named PI pairs.

    A self-pair is an explicit declaration that the input is wired to both
    copies. The public_/shared_ symbol namespaces have the same meaning.
    Untagged, unpaired, or conflicting symbols convey no fixedness.
    """
    count = aig["I"]
    candidates = [set() for _ in range(count)]
    private = set()
    names = {}
    for line in aig["sym_lines"]:
        match = re.fullmatch(r"i(\d+)\s+(\S+)", line)
        if match and (index := int(match[1])) < count:
            names.setdefault(match[2], set()).add(index)

    for name, indices in names.items():
        base, bit = split_word_bit(name)
        side = re.search(r"(?:^|[._/])copy([12])(?:[._/]|$)|_([12])$", base, re.I)
        if side:
            start, end = side.span(1 if side[1] else 2)
            mirror = base[:start] + str(3 - int(base[start:end])) + base[end:]
            if bit >= 0:
                mirror += f"[{bit}]"
            for index in indices:
                private.add(index)
                candidates[index].update(names.get(mirror, ()))
        elif len(indices) == 1 and re.match(r"^(?:public|shared)(?:[._/]|$)", base, re.I):
            index, = indices
            candidates[index].add(index)

    for line in relation.read_text(encoding="utf-8").splitlines():
        fields = line.split()
        if fields[:2] != ["#", "pi"]:
            continue
        if len(fields) != 4:
            raise ValueError(f"Malformed PI declaration: {line}")
        index, partner = map(int, fields[2:])
        if not (0 <= index < count and 0 <= partner < count):
            raise ValueError(f"Out-of-range PI declaration: {line}")
        candidates[index].add(partner)
        candidates[partner].add(index)

    unique = {index: next(iter(partners)) for index, partners in enumerate(candidates)
              if len(partners) == 1}
    return {index: partner for index, partner in unique.items()
            if unique.get(partner) == index and (index != partner or index not in private)}


# The server's write_aiger -map flow omits PI symbols and # pi annotations.
# These are the paired ports and the complete shared-port lists of its tops.
# Never infer fixedness from the absence of a partner or a naming convention.
_FP = ("input_b_1", "input_b_2", "clock reset input_a input_a_stb input_b_stb output_z_ack")
_MAC = ("input_b_1", "input_b_2", "clock reset start input_a")
_SQRT = ("x_1", "x_2", "clock reset start input_en")
_SPAD = ("addr_1", "addr_2", "clock reset write_en write_dirty write_valid write_offset read_tag write_tag")
_GCD = ("B_in_1", "B_in_2", "clock reset gcd_start A_in")
CAMPAIGN_INPUTS = {
    "multiplier_miter": ("in_b_1", "in_b_2", "in_a in_clk in_in_valid"),
    "rsa_modexp_miter": ("exponent1", "exponent2", "base clk modulo reset"),
    "gcd_miter": _GCD,
    "single_adder_ws_miter": _FP,
    "single_multiplier_ws_miter": _FP,
    "single_divider_ws_miter": _FP,
    "ct_mac_pipe_miter": _MAC,
    "ct_sqrt_iter_miter": _SQRT,
    "dualrail_spad_miter": _SPAD,
    "ct_gf_round_miter": ("key_1", "key_2", "clock reset start mode data"),
    "leaky_mac_miter": _MAC,
    "leaky_sqrt_miter": _SQRT,
    "leaky_spad_miter": _SPAD,
    "leaky_gcd_miter": _GCD,
    "cache_miter": ("i_p_addr_1", "i_p_addr_2", "clock reset i_m_readdata i_m_readdata_valid "
                    "i_m_waitrequest i_p_byte_en i_p_read i_p_write i_p_writedata"),
    "sodor5_miter_clean": ("secret_1", "secret_2", "clock reset dmem_req_resp_data dmem_resp_valid "
                           "imem_req_resp_data imem_resp_valid"),
    "SE_leakymul_miter": ("in_io_in_op2_1", "in_io_in_op2_2", "in_clk in_reset in_io_in_op1 "
                          "in_io_in_cond in_io_in_inst in_io_in_valid in_io_out_ready"),
    "rocket_clean": ("secret_1", "secret_2", "clock reset io_imem_resp_valid io_imem_resp_bits_btb_taken "
                     "io_imem_resp_bits_btb_bridx io_imem_resp_bits_btb_entry io_imem_resp_bits_btb_bht_history "
                     "io_imem_resp_bits_pc io_imem_resp_bits_data io_imem_resp_bits_xcpt_pf_inst "
                     "io_imem_resp_bits_xcpt_ae_inst io_imem_resp_bits_replay io_dmem_req_ready io_dmem_s2_nack "
                     "io_dmem_resp_valid io_dmem_resp_bits_tag io_dmem_resp_bits_size io_dmem_resp_bits_data "
                     "io_dmem_resp_bits_replay io_dmem_resp_bits_has_data io_dmem_resp_bits_data_word_bypass "
                     "io_dmem_replay_next io_dmem_s2_xcpt_ma_ld io_dmem_s2_xcpt_ma_st io_dmem_s2_xcpt_pf_ld "
                     "io_dmem_s2_xcpt_pf_st io_dmem_s2_xcpt_ae_ld io_dmem_s2_xcpt_ae_st io_dmem_ordered "
                     "io_dmem_perf_release io_dmem_perf_grant io_fpu_fcsr_flags_valid io_fpu_fcsr_flags_bits "
                     "io_fpu_store_data io_fpu_toint_data io_fpu_fcsr_rdy io_fpu_nack_mem io_fpu_illegal_rm "
                     "io_fpu_dec_wen io_fpu_dec_ren1 io_fpu_dec_ren2 io_fpu_dec_ren3 io_fpu_sboard_set "
                     "io_fpu_sboard_clr io_fpu_sboard_clra"),
}


def campaign_pi_symmetry(aig_in, count):
    layout = CAMPAIGN_INPUTS.get(aig_in.parent.name)
    path = aig_in.with_suffix(".map")
    if not layout or aig_in.name != "original.aig" or not path.is_file():
        return {}
    left, right, shared = layout
    ports = {}
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.startswith("input "):
                _, index, bit, name = line.split()
                if int(bit) in ports.setdefault(name, {}):
                    raise ValueError(f"Duplicate input bit in {path}: {line}")
                ports[name][int(bit)] = int(index)
    if (set(ports) != {left, right, *shared.split()} or ports[left].keys() != ports[right].keys()
            or sorted(i for word in ports.values() for i in word.values()) != list(range(count))):
        raise ValueError(f"Unexpected campaign PI layout in {path}")
    result = {i: i for name in shared.split() for i in ports[name].values()}
    for bit, i in ports[left].items():
        j = ports[right][bit]
        result[i], result[j] = j, i
    return result


def canonical_transition_cones(aig, sym_map, fixed_pis):
    """Intern both AIGs in one exact structural key space, under identity and sigma."""
    n_inputs, n_latches = aig["I"], aig["L"]
    first_and = n_inputs + n_latches + 1
    identity = list(range(first_and))
    mirrored = [0] + [pi + 1 if pi in fixed_pis else None for pi in range(n_inputs)]
    mirrored.extend(n_inputs + 1 + partner
                    if 0 <= partner < n_latches and sym_map[partner] == latch else None
                    for latch, partner in enumerate(sym_map))
    and_keys = {}

    def translate(literal, nodes):
        node = nodes[literal >> 1]
        return None if node is None else (node << 1) | (literal & 1)

    def intern(left, right, nodes):
        a, b = translate(left, nodes), translate(right, nodes)
        if a is None or b is None:
            return None
        return and_keys.setdefault((min(a, b), max(a, b)), first_and + len(and_keys))

    for left, right in aig["ands"]:
        identity.append(intern(left, right, identity))
        mirrored.append(intern(left, right, mirrored))
    return [(translate(nxt, identity), translate(nxt, mirrored)) for nxt, _ in aig["latches"]]


def augment_aig(
    aig_in: Path,
    rel_in: Path,
    aig_out: Path,
    rel_out: Path,
    enable_neq: bool = True,
    enable_nz: bool = True,
    enable_ncompl: bool = True,
    discover_signed: bool = False,
    min_width: int = 2,
    max_width: int = 256,
):
    aig = parse_aig(aig_in)
    I, L, A = aig["I"], aig["L"], aig["A"]
    rows = parse_relation(rel_in, L)
    sigma = [r[1] for r in rows]
    if any(r[0] != i or not 0 <= j < L or sigma[j] != i
           for i, (r, j) in enumerate(zip(rows, sigma))):
        raise ValueError("Expected a total involution on original latch IDs")
    sym_pi = pi_symmetry(aig, rel_in)
    fixed_pis = {pi for pi, partner in sym_pi.items() if pi == partner}
    # Supply the observer check with the campaign permutation without
    # expanding ACCC's fixed-PI proof hypotheses or masking conflicts.
    if not sym_pi and not aig["sym_lines"] and not any(
            line.split()[:2] == ["#", "pi"] for line in rel_in.read_text(encoding="utf-8").splitlines()):
        sym_pi = campaign_pi_symmetry(aig_in, I)

    # Group latches into RTL words by base name (stripping trailing [bit])
    words: Dict[str, List[Tuple[int, int, int, str, str]]] = {}
    for flop, sym, _, _, vname, sname in rows:
        base, bit = split_word_bit(vname)
        words.setdefault(base, []).append((bit, flop, sym, vname, sname))

    # Identify symmetric word pairs and multi-bit words
    sym_word_pairs: List[Tuple[str, str, List[Tuple[int, int]]]] = []
    nz_words: List[Tuple[str, str, List[int]]] = []  # (base, sym_base, [flops])
    seen_sym_pair = set()
    word_flops: Dict[str, List[int]] = {}
    word_sym_base: Dict[str, str] = {}

    for base in sorted(words.keys()):
        items = words[base]
        w = len(items)
        if w < 1 or w > max_width:
            continue
        if w >= 2 and any(bit < 0 for bit, _, _, _, _ in items):
            continue
        items.sort(key=lambda x: x[0])
        flops = [x[1] for x in items]
        syms = [x[2] for x in items]
        # A word name is only a label. Its entire member set must map onto
        # the destination word, even for unary NZ and partial discoveries.
        sbase, _ = split_word_bit(rows[syms[0]][4])
        if set(syms) != {item[1] for item in words[sbase]}:
            continue
        word_flops[base] = flops
        word_sym_base[base] = sbase

        all_diff = all(f != s for f, s in zip(flops, syms))
        all_same = all(f == s for f, s in zip(flops, syms))
        if all_diff:
            if sbase in words and len(words[sbase]) == w:
                pair_key = tuple(sorted((base, sbase)))
                if pair_key not in seen_sym_pair:
                    seen_sym_pair.add(pair_key)
                    sym_word_pairs.append((base, sbase, list(zip(flops, syms))))
                if enable_nz and w >= min_width:
                    nz_words.append((base, sbase, flops))
        elif all_same:
            if enable_nz and w >= min_width:
                nz_words.append((base, base, flops))

    # Optional Theorem 5: Domain-Agnostic Valid-Trace Signed & Cross-Word Discovery
    # Discovers cross-index pairings (e.g. mem[0] <-> mem[1]) and mixed-field splits (EQ + COMPL)
    discoveries = {"neq": [], "ncompl": []}
    overridden_bases = set()

    if discover_signed and L <= 2000:
        try:
            from discover_signed_rel import discover_signed_relations
            disc = discover_signed_relations(aig_in, rel_in)
        except Exception as exc:
            raise RuntimeError(
                f"Signed observer discovery failed for {aig_in}. Check discover_signed_rel.py "
                "and Z3 on PATH. Retry without --discover-signed only for an explicit ablation."
            ) from exc
        # Keep only non-trivial cross-word OR mixed-field discoveries (standard same-word full EQ/COMPL
        # is already covered by default observers!)
        for b1, b2, eq_bits, nc_bits in disc:
            if b1 not in word_flops or b2 not in word_flops:
                continue
            sb1 = word_sym_base.get(b1, b1)
            sb2 = word_sym_base.get(b2, b2)
            is_cross = (b2 != sb1)
            is_mixed = (len(eq_bits) >= 2 and len(nc_bits) >= 2)
            is_pure_compl = (len(eq_bits) == 0 and len(nc_bits) >= 2)
            if not (is_cross or is_mixed or is_pure_compl):
                continue
            # Ensure symmetric mirror words exist so sigma-symmetry of M+ is 100% preserved!
            if sb1 not in word_flops or sb2 not in word_flops:
                continue
            overridden_bases.update([b1, sb1, b2, sb2])
            f1s, f2s = word_flops[b1], word_flops[b2]
            for kind, tag, bits in (("neq", "xneq", eq_bits), ("ncompl", "xnc", nc_bits)):
                if len(bits) < 2:
                    continue
                pairs = [(f1s[i], f2s[i]) for i in bits]
                name = f"__symlift_{tag}__{b1}__{b2}[0]"
                other = f"__symlift_{tag}__{sb2}__{sb1}[0]"
                discoveries[kind].append((name, other, pairs))

    # Plan observer latches (indices L .. L + K - 1)
    obs_specs = []  # list of dicts: {kind, name, sym_name, bits, ...}
    live_idx = -1
    if enable_ncompl and (sym_word_pairs or discoveries["ncompl"]):
        live_idx = L + len(obs_specs)
        obs_specs.append({
            "kind": "live",
            "latch": live_idx,
            "name": "__symlift_live[0]",
            "sym_name": "__symlift_live[0]",
            "sym": live_idx,
        })

    neq_map = [-1] * L
    neq_partner = [r[1] for r in rows]
    nz_map = [-1] * L
    ncompl_map = [-1] * L
    ncompl_partner = [r[1] for r in rows]

    def pair_set(pairs):
        # XOR and XNOR are symmetric, and their OR reduction is order independent.
        return frozenset((min(a, b), max(a, b)) for a, b in pairs)

    def mirror_pairs(pairs):
        return [(sigma[a], sigma[b]) for a, b in pairs]

    def allocate_discoveries(kind, mapping, partners):
        names = set()
        for name, other, pairs in discoveries[kind]:
            # Keep the reduction order. Only the IDs, never the word positions,
            # determine the second member of the orbit.
            mirror = mirror_pairs(pairs)
            same = pair_set(pairs) == pair_set(mirror)
            orbit = [(name, pairs)] if same else [(name, pairs), (other, mirror)]
            members = [i for _, group in orbit for pair in group for i in pair]
            # The relation has one partner slot per bit and operator.
            # Skip the entire orbit if either direction cannot be represented.
            if (len(set(members)) != len(members) or any(mapping[i] >= 0 for i in members)
                    or (not same and name == other) or {name, other} & names):
                continue
            for label, group in orbit:
                names.add(label)
                q = L + len(obs_specs)
                target = q if same else q + (1 if label == name else -1)
                obs_specs.append(dict(kind=kind, latch=q, name=label, sym=target,
                                      sym_name=label if same else other if label == name else name,
                                      pairs=group, is_standard=False))
                for a, b in group:
                    mapping[a] = mapping[b] = q
                    partners[a], partners[b] = b, a

    # 1a. Standard same-word NEQ observers (skipping words overridden by cross/mixed discovery)
    if enable_neq:
        for b1, b2, pairs in sym_word_pairs:
            if b1 in overridden_bases:
                continue
            q = L + len(obs_specs)
            obs_specs.append({
                "kind": "neq",
                "latch": q,
                "name": f"__symlift_neq__{b1}[0]",
                "sym_name": f"__symlift_neq__{b1}[0]",
                "sym": q,
                "pairs": pairs,
                "is_standard": True,
            })
            for f1, f2 in pairs:
                neq_map[f1] = q; neq_partner[f1] = f2
                neq_map[f2] = q; neq_partner[f2] = f1

        allocate_discoveries("neq", neq_map, neq_partner)

    # 2a. Standard same-word NCOMPL observers (width >= 2 only, skipping overridden bases)
    if enable_ncompl:
        for b1, b2, pairs in sym_word_pairs:
            if b1 in overridden_bases or len(pairs) < 2:
                continue
            q = L + len(obs_specs)
            obs_specs.append({
                "kind": "ncompl",
                "latch": q,
                "name": f"__symlift_ncompl__{b1}[0]",
                "sym_name": f"__symlift_ncompl__{b1}[0]",
                "sym": q,
                "pairs": pairs,
                "is_standard": True,
            })
            for f1, f2 in pairs:
                ncompl_map[f1] = q; ncompl_partner[f1] = f2
                ncompl_map[f2] = q; ncompl_partner[f2] = f1

        allocate_discoveries("ncompl", ncompl_map, ncompl_partner)

    # 3. NZ observers (preserve symmetry: sym(v_nz(w)) = v_nz(sym(w)))
    nz_by_members = {}
    if enable_nz:
        for base, sbase, flops in nz_words:
            q = L + len(obs_specs)
            nz_by_members[frozenset(flops)] = q
            obs_specs.append({
                "kind": "nz",
                "latch": q,
                "name": f"__symlift_nz__{base}[0]",
                "sym_name": f"__symlift_nz__{sbase}[0]",
                "sym": q,  # patched below once all nz_words are registered
                "flops": flops,
            })
            for f in flops:
                nz_map[f] = q
        for spec in obs_specs:
            if spec["kind"] == "nz":
                image = [sigma[f] for f in spec["flops"]]
                spec["sym"] = nz_by_members[frozenset(image)]
                if spec["latch"] < spec["sym"]:
                    obs_specs[spec["sym"] - L]["flops"] = image

    # Validate the complete plan, including standard and self-mirrored observers,
    # before emitting either the graph or its partner columns.
    for spec in obs_specs:
        mate = obs_specs[spec["sym"] - L]
        if mate["sym"] != spec["latch"] or mate["kind"] != spec["kind"]:
            raise ValueError(f"Invalid observer involution for {spec['name']}")
        if spec["kind"] in ("neq", "ncompl"):
            if pair_set(mirror_pairs(spec["pairs"])) != pair_set(mate["pairs"]):
                raise ValueError(f"Incorrect observer member pairs for {spec['name']}")

    K = len(obs_specs)
    old_and_start_lit = 2 * (I + L + 1)

    def shift_lit(lit: int) -> int:
        if lit >= old_and_start_lit:
            return lit + 2 * K
        return lit

    # Shift all original structures
    shifted_latches = [(shift_lit(nxt), init) for nxt, init in aig["latches"]]
    shifted_outputs = [shift_lit(x) for x in aig["outputs"]]
    shifted_bads = [shift_lit(x) for x in aig["bads"]]
    shifted_constraints = [shift_lit(x) for x in aig["constraints"]]
    shifted_justices = [[shift_lit(x) for x in grp] for grp in aig["justices"]]
    shifted_fairnesses = [shift_lit(x) for x in aig["fairnesses"]]
    shifted_ands = []
    for r0, r1 in aig["ands"]:
        sr0, sr1 = shift_lit(r0), shift_lit(r1)
        if sr0 < sr1:
            sr0, sr1 = sr1, sr0
        shifted_ands.append((sr0, sr1))

    # Build combinational next-state logic for each observer latch
    builder = AigBuilder(first_and_var=I + L + K + 1, orig_ands=shifted_ands)
    obs_latches: List[Tuple[int, str]] = []
    for spec in obs_specs:
        kind = spec["kind"]
        if kind == "live":
            nxt_lit = 1  # const 1
        elif kind == "neq":
            xors = [builder.make_xor(shifted_latches[f1][0], shifted_latches[f2][0]) for f1, f2 in spec["pairs"]]
            nxt_lit = builder.make_or_tree(xors)
        elif kind == "ncompl":
            xnors = [builder.make_xnor(shifted_latches[f1][0], shifted_latches[f2][0]) for f1, f2 in spec["pairs"]]
            nxt_lit = builder.make_or_tree(xnors)
        elif kind == "nz":
            nxt_lits = [shifted_latches[f][0] for f in spec["flops"]]
            nxt_lit = builder.make_or_tree(nxt_lits)
        else:
            raise AssertionError(kind)
        obs_latches.append((nxt_lit, "0"))

    new_L = L + K
    new_A = len(builder.ands)
    new_M = I + new_L + new_A

    # Serialize binary AIGER 1.9
    out = bytearray()
    hdr_parts = ["aig", str(new_M), str(I), str(new_L), str(aig["O"]), str(new_A)]
    if any((aig["B"], aig["C"], aig["J"], aig["F"])):
        hdr_parts.append(str(aig["B"]))
    if any((aig["C"], aig["J"], aig["F"])):
        hdr_parts.append(str(aig["C"]))
    if any((aig["J"], aig["F"])):
        hdr_parts.append(str(aig["J"]))
    if aig["F"]:
        hdr_parts.append(str(aig["F"]))
    out.extend((" ".join(hdr_parts) + "\n").encode("ascii"))

    for nxt, reset in shifted_latches + obs_latches:
        out.extend(f"{nxt} {reset}\n".encode("ascii"))
    for x in shifted_outputs:
        out.extend(f"{x}\n".encode("ascii"))
    for x in shifted_bads:
        out.extend(f"{x}\n".encode("ascii"))
    for x in shifted_constraints:
        out.extend(f"{x}\n".encode("ascii"))
    for grp in shifted_justices:
        out.extend(f"{len(grp)}\n".encode("ascii"))
    for grp in shifted_justices:
        for x in grp:
            out.extend(f"{x}\n".encode("ascii"))
    for x in shifted_fairnesses:
        out.extend(f"{x}\n".encode("ascii"))

    for idx, (r0, r1) in enumerate(builder.ands):
        lhs = 2 * (I + new_L + 1 + idx)
        assert lhs > r0 >= r1, f"Topological violation at gate {idx}: lhs={lhs}, r0={r0}, r1={r1}"
        write_leb128(lhs - r0, out)
        write_leb128(r0 - r1, out)

    for sl in aig["sym_lines"]:
        out.extend((sl + "\n").encode("ascii"))
    for spec in obs_specs:
        out.extend(f"l{spec['latch']} {spec['name']}\n".encode("ascii"))
    if aig["comment_bytes"]:
        out.extend(aig["comment_bytes"])
        if not aig["comment_bytes"].endswith(b"\n"):
            out.extend(b"\n")

    aig_out.parent.mkdir(parents=True, exist_ok=True)
    aig_out.write_bytes(bytes(out))

    sym_map = [r[1] for r in rows]
    cones = canonical_transition_cones(aig, sym_map, fixed_pis) if enable_neq else []

    def cone_latches(pairs):
        vis = set()
        stack = [aig["latches"][first][0] >> 1 for first, _ in pairs]
        lats = set()
        while stack:
            v = stack.pop()
            if v <= I or v in vis:
                continue
            vis.add(v)
            if v <= I + L:
                lats.add(v - I - 1)
            else:
                r0, r1 = aig["ands"][v - I - L - 1]
                stack.append(r0 >> 1)
                stack.append(r1 >> 1)
        return lats

    accc_rules = []
    if enable_neq:
        for spec in obs_specs:
            if spec["kind"] != "neq" or not spec.get("is_standard", True):
                continue
            q_w = spec["latch"]
            pairs = spec["pairs"]
            # A missing mirror means some leaf is an unproven PI or latch.
            # Both directions enforce the same-index involution at every bit.
            if any(sym_map[f1] != f2 or sym_map[f2] != f1
                   or cones[f1][1] != cones[f2][0] or cones[f2][1] != cones[f1][0]
                   for f1, f2 in pairs):
                continue
            dep_neq = set()
            dep_1b = set()
            for l in cone_latches(pairs):
                sl = sym_map[l]
                if sl == l:
                    continue
                # CRITICAL SOUNDNESS: only use neq_map[l] if its partner IS sym_map[l] (same-index!)
                if neq_map[l] >= 0 and neq_partner[l] == sl:
                    dep_neq.add(neq_map[l])
                else:
                    dep_1b.add((min(l, sl), max(l, sl)))
            if len(dep_neq) + len(dep_1b) <= 32:
                accc_rules.append((q_w, sorted(dep_neq), sorted(dep_1b)))

    # Write extended rel_aug.relation (symlift_v4 format with explicit neq_partner & ncompl_partner!)
    has_cross = any(not s.get("is_standard", True) for s in obs_specs if s["kind"] in ("neq", "ncompl"))
    version = 4 if has_cross else 3
    rel_lines = [f"# symlift_v{version} s_live={live_idx} orig_latches={L} "
                 f"n_accc={len(accc_rules)} accc_structural=1"]
    rel_lines.extend(f"# sym_pi {pi} {partner}" for pi, partner in sorted(sym_pi.items()))
    for q_w, dep_neq, dep_1b in accc_rules:
        parts = [q_w, len(dep_neq), *dep_neq, len(dep_1b), *(x for pair in dep_1b for x in pair)]
        rel_lines.append("# accc " + " ".join(map(str, parts)))
    if has_cross:
        rel_lines.append("latch symmetry predicate eqinit nz_pred ncompl_pred neq_partner ncompl_partner var_name symmetry_name")
        for flop, sym, _, eqinit, vname, sname in rows:
            rel_lines.append(
                f"{flop} {sym} {neq_map[flop]} {eqinit} {nz_map[flop]} {ncompl_map[flop]} {neq_partner[flop]} {ncompl_partner[flop]} {vname} {sname}"
            )
        for spec in obs_specs:
            q = spec["latch"]
            rel_lines.append(
                f"{q} {spec['sym']} -1 -1 -1 -1 {spec['sym']} {spec['sym']} {spec['name']} {spec['sym_name']}"
            )
    else:
        rel_lines.append("latch symmetry predicate eqinit nz_pred ncompl_pred var_name symmetry_name")
        for flop, sym, _, eqinit, vname, sname in rows:
            rel_lines.append(
                f"{flop} {sym} {neq_map[flop]} {eqinit} {nz_map[flop]} {ncompl_map[flop]} {vname} {sname}"
            )
        for spec in obs_specs:
            q = spec["latch"]
            rel_lines.append(
                f"{q} {spec['sym']} -1 -1 -1 -1 {spec['name']} {spec['sym_name']}"
            )
    rel_out.write_text("\n".join(rel_lines) + "\n", encoding="utf-8")

    n_neq = sum(1 for s in obs_specs if s["kind"] == "neq")
    n_nz = sum(1 for s in obs_specs if s["kind"] == "nz")
    n_nc = sum(1 for s in obs_specs if s["kind"] == "ncompl")
    return {
        "orig_L": L, "new_L": new_L, "orig_A": A, "new_A": new_A,
        "n_neq": n_neq, "n_nz": n_nz, "n_ncompl": n_nc, "n_accc": len(accc_rules), "s_live": live_idx,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("aig_in", type=Path)
    ap.add_argument("rel_in", type=Path)
    ap.add_argument("aig_out", type=Path)
    ap.add_argument("rel_out", type=Path)
    ap.add_argument("--no-neq", action="store_true")
    ap.add_argument("--no-nz", action="store_true")
    ap.add_argument("--no-ncompl", action="store_true")
    ap.add_argument("--discover-signed", action="store_true")
    args = ap.parse_args()
    stats = augment_aig(
        args.aig_in, args.rel_in, args.aig_out, args.rel_out,
        enable_neq=not args.no_neq,
        enable_nz=not args.no_nz,
        enable_ncompl=not args.no_ncompl,
        discover_signed=args.discover_signed,
    )
    print(f"OK {args.aig_out.name}: {stats}")


if __name__ == "__main__":
    main()
