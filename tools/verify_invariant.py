#!/usr/bin/env python3
"""Independent formal inductive-invariant verifier using unmodified /usr/bin/yosys-abc.

Verifies Initiation, Safety, and Consecution of a dumped PDR invariant (.pla) against the AIGER
model using unmodified /usr/bin/yosys-abc (`inv_check`). Supports both legacy SecIC3 `.relation`
and SymLift-IC3 v3 `rel_aug.relation` (sigma-closure + exact 0-inductive multi-relational
observer semantic clauses for v_neq, v_nz, v_ncompl, and s_live).
"""
import argparse, re, subprocess, tempfile, sys
from pathlib import Path

UNMOD_ABC = "/usr/bin/yosys-abc"


def load_relation(rel_path: Path):
    sym, equiv, nz, ncompl = {}, {}, {}, {}
    neq_partner, nc_partner = {}, {}
    nz_bits = {}
    name_to_lid = {}
    s_live = -1
    is_v3 = False
    is_v4 = False
    for ln in rel_path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = ln.strip()
        if not s:
            continue
        if s.startswith("#"):
            if "symlift_v3" in s or "symlift_v4" in s:
                is_v3 = True
                if "symlift_v4" in s:
                    is_v4 = True
                m = re.search(r"s_live=(-?\d+)", s)
                if m:
                    s_live = int(m.group(1))
            continue
        if s.startswith("latch"):
            continue
        p = s.split()
        if is_v4 and len(p) >= 8:
            lid, sid, eid, _, nzid, ncid, np, ncp = map(int, p[:8])
            sym[lid] = sid; equiv[lid] = eid; nz[lid] = nzid; ncompl[lid] = ncid
            neq_partner[lid] = np if np >= 0 else sid
            nc_partner[lid] = ncp if ncp >= 0 else sid
            if len(p) >= 9:
                name_to_lid[p[8]] = lid
            if nzid >= 0:
                nz_bits.setdefault(nzid, []).append(lid)
        elif is_v3 and len(p) >= 6:
            lid, sid, eid, _, nzid, ncid = map(int, p[:6])
            sym[lid] = sid; equiv[lid] = eid; nz[lid] = nzid; ncompl[lid] = ncid
            neq_partner[lid] = sid; nc_partner[lid] = sid
            if len(p) >= 7:
                name_to_lid[p[6]] = lid
            if nzid >= 0:
                nz_bits.setdefault(nzid, []).append(lid)
        elif len(p) >= 4:
            lid, sid, eid = int(p[0]), int(p[1]), int(p[2])
            sym[lid] = sid; equiv[lid] = eid
            neq_partner[lid] = sid; nc_partner[lid] = sid
            if len(p) >= 5:
                name_to_lid[p[4]] = lid
    return sym, equiv, nz, ncompl, nz_bits, s_live, name_to_lid, neq_partner, nc_partner


def get_aig_latch_names(aig_path: Path, abc=UNMOD_ABC):
    """Use unmodified /usr/bin/yosys-abc write_blif to get exact CI latch name -> latch index map."""
    with tempfile.TemporaryDirectory() as td:
        blif = Path(td) / "net.blif"
        subprocess.run(
            [abc, "-s", "-c", f'read "{aig_path}"; fold; write_blif "{blif}";'],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=True,
        )
        name_to_lid = {}
        lid = 0
        for ln in blif.read_text(encoding="utf-8", errors="replace").splitlines():
            if ln.startswith(".latch"):
                toks = ln.split()
                if len(toks) >= 3:
                    name_to_lid[toks[2]] = lid
                lid += 1
        return name_to_lid


def parse_pla_to_full(pla_path: Path, total_latches: int, name_to_lid: dict | None = None):
    ilb_map = None
    raw_cubes = []
    for ln in pla_path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith(".ilb "):
            toks = s.split()[1:]
            ilb_map = []
            for t in toks:
                if name_to_lid and t in name_to_lid:
                    ilb_map.append(name_to_lid[t])
                elif re.match(r"^(li|lo|l)\d+$", t):
                    ilb_map.append(int(re.search(r"(\d+)$", t).group(1)))
                else:
                    # Handle ABC auto-suffixed names or trailing digits
                    m = re.search(r"(\d+)$", t)
                    if m:
                        ilb_map.append(int(m.group(1)))
                    else:
                        raise ValueError(f"Cannot map .ilb token '{t}' to latch id")
            continue
        if s.startswith("."):
            continue
        raw_cubes.append(s.split()[0])
    full_cubes = []
    for rc in raw_cubes:
        arr = ["-"] * total_latches
        if ilb_map is not None:
            for col, ch in enumerate(rc):
                if ch != "-":
                    arr[ilb_map[col]] = ch
        else:
            for col, ch in enumerate(rc):
                arr[col] = ch
        full_cubes.append("".join(arr))
    return full_cubes


def apply_sym(cube: str, sym: dict):
    arr = ["-"] * len(cube)
    for i, ch in enumerate(cube):
        if ch != "-":
            arr[sym.get(i, i)] = ch
    return "".join(arr)


def get_aig_stats(aig_path: Path, abc=UNMOD_ABC):
    p = subprocess.run([abc, "-s", "-c", f'read "{aig_path}"; fold; print_stats;'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    m_po = re.search(r"i/o\s*=\s*\d+/\s*(\d+)", p.stdout)
    m_lat = re.search(r"lat\s*=\s*(\d+)", p.stdout)
    return int(m_po.group(1)) if m_po else 1, int(m_lat.group(1)) if m_lat else 0


def verify_invariant(aig_path: Path, pla_path: Path, rel_path: Path | None = None, add_sym: bool = False, add_sem: bool = False, abc=UNMOD_ABC):
    n_po, n_lat = get_aig_stats(aig_path, abc)
    name_to_lid = get_aig_latch_names(aig_path, abc)
    if rel_path is not None:
        sym, equiv, nz, ncompl, nz_bits, s_live, rel_names, neq_partner, nc_partner = load_relation(rel_path)
        for k, v in rel_names.items():
            name_to_lid.setdefault(k, v)
    raw_cubes = parse_pla_to_full(pla_path, n_lat, name_to_lid)
    if not raw_cubes:
        return {"valid": False, "reason": "EMPTY_PLA"}

    closed = set(raw_cubes)
    if rel_path is not None:
        if add_sym:
            for c in list(closed):
                closed.add(apply_sym(c, sym))
        if add_sem:
            # 1. NEQ: (!v_neq -> b == neq_partner(b))
            for reg, eid in equiv.items():
                if eid < 0 or reg >= n_lat or eid >= n_lat:
                    continue
                sreg = neq_partner.get(reg, sym.get(reg, reg))
                if sreg == reg or sreg >= n_lat:
                    continue
                arr = ["-"] * n_lat
                arr[reg] = "0"
                arr[sreg] = "1"
                arr[eid] = "0"
                closed.add("".join(arr))
            # 2. NZ forward & reverse
            for reg, nzid in nz.items():
                if nzid < 0 or reg >= n_lat or nzid >= n_lat:
                    continue
                arr = ["-"] * n_lat
                arr[reg] = "1"
                arr[nzid] = "0"
                closed.add("".join(arr))
            for nzid, bits in nz_bits.items():
                if len(bits) < 2 or nzid >= n_lat:
                    continue
                arr = ["-"] * n_lat
                for b in bits:
                    arr[b] = "0"
                arr[nzid] = "1"
                closed.add("".join(arr))
            # 3. NCOMPL (1,1) + (0,0) guarded by s_live + s_live liveness
            has_nc = False
            for reg, ncid in ncompl.items():
                if ncid < 0 or reg >= n_lat or ncid >= n_lat:
                    continue
                sreg = nc_partner.get(reg, sym.get(reg, reg))
                if sreg <= reg or sreg >= n_lat:
                    continue
                has_nc = True
                arr = ["-"] * n_lat
                arr[reg] = "1"
                arr[sreg] = "1"
                arr[ncid] = "0"
                closed.add("".join(arr))
                if 0 <= s_live < n_lat:
                    arr2 = ["-"] * n_lat
                    arr2[reg] = "0"
                    arr2[sreg] = "0"
                    arr2[ncid] = "0"
                    arr2[s_live] = "1"
                    closed.add("".join(arr2))
            if has_nc and 0 <= s_live < n_lat:
                for reg in range(n_lat):
                    if reg == s_live:
                        continue
                    arr = ["-"] * n_lat
                    arr[reg] = "1"
                    arr[s_live] = "0"
                    closed.add("".join(arr))

    closed_cubes = sorted(closed)
    bad_init = [i for i, c in enumerate(closed_cubes) if "1" not in c]
    if bad_init:
        return {"valid": False, "reason": f"INIT_FAIL({len(bad_init)})", "raw_cubes": len(raw_cubes), "closed_cubes": len(closed_cubes)}

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        closed_pla = td / "closed.pla"
        with open(closed_pla, "w") as f:
            f.write(f".i {n_lat}\n.o 1\n")
            for c in closed_cubes:
                f.write(f"{c} 1\n")
            f.write(".e\n")

        check_aig = td / "check.aig"
        zero_cmd = "zeropo -N 1 -s;" if n_po > 1 else ""
        cmd = f'read "{aig_path}"; fold; {zero_cmd} write_aiger "{check_aig}"; &read "{check_aig}"; read "{closed_pla}"; inv_put; inv_check;'
        p = subprocess.run([abc, "-s", "-c", cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        ok = "Invariant verification succeeded" in p.stdout
        return {
            "valid": ok,
            "n_lat": n_lat,
            "n_po": n_po,
            "raw_cubes": len(raw_cubes),
            "closed_cubes": len(closed_cubes),
            "raw_output": p.stdout.strip()[-300:],
        }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--aig", required=True)
    ap.add_argument("--pla", required=True)
    ap.add_argument("--rel", default=None)
    ap.add_argument("--abc", default=UNMOD_ABC)
    ap.add_argument("--sym", action="store_true")
    ap.add_argument("--sem", action="store_true")
    args = ap.parse_args()
    res = verify_invariant(Path(args.aig), Path(args.pla), Path(args.rel) if args.rel else None, args.sym, args.sem, args.abc)
    print(res)
    sys.exit(0 if res["valid"] else 1)
