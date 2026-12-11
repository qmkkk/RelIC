# RelIC: Relational IC3 with Independent Checks for Hardware Timing Noninterference

Official open-source artifact for:
> **RelIC: Relational IC3 with Independent Checks for Hardware Timing Noninterference**  
> Tianyu He, Yunhao Ma, and Xizhi Sun*

RelIC (Relational-Congruent IC3) extends Berkeley ABC-PDR with passive zero-fanout relational observers, cofactor-split Mux-ACCC transition congruence, orbit-strengthened relative induction with witness-pruned monotone lattice lifting, and guarded word-level greatest fixed-point (Word-GFP) loop cuts for verifying cycle-accurate hardware timing noninterference on two-copy AIGER miters.

## Repository Layout

- `setup.sh`, `versions.env`, `build_benchmarks.sh`: Build pinned Yosys 0.52, unmodified reference ABC (`ref_abc`), SecIC3 baselines (`abc_exp`, `rIC3_exp`), RelIC (`abc_dev`), and upstream DATE 2026 benchmarks.
- `tools/augment_aig_rel.py`, `tools/discover_signed_rel.py`: Pure-AIGER trace-guided relational observer synthesis (zero RTL rewrites; zero-fanout isolation).
- `tools/patch_abc_dev.py`: Source patch implementing RelIC (`-s -O -W -K -A -U`) on ABC-PDR.
- `tools/verify_invariant.py`, `tools/certify_compositional.py`, `tools/certify_fpmul_w520_btor.py`, `certify_all.py`: Independent reference-ABC (`inv_check` / `read_cex`) invariant verification, witness replay, and standalone RTL-level word-congruence check for `FP_MUL w520`.
- `benchmarks/custom_suite/`: Eight custom SystemVerilog two-copy security miters (four constant-time safe designs: `ct_sqrt_iter`, `ct_mac_pipe`, `ct_gf_round`, `dualrail_spad`; four deliberately leaky negative controls: `leaky_mac`, `leaky_sqrt`, `leaky_spad`, `leaky_gcd`).
- `run_matrix.py`, `run_ric3_matrix.py`, `summarize.py`, `configs.json`, `benchmarks.tsv`: Same-host reproducible matrix runners and summary scripts.
- `results_archive/`: Archived 3600 s same-host evaluation logs, reference-ABC certification receipts, 102 per-frame PDR trajectories (`frame_traces.json`), exact 10/10 AIGER headers (`aiger_sizes.json`), and leave-one-out / Rocket follow-up certification logs.
- `tools/relic_schematic.py`, `tools/generate_relic_figures.py`: Publication figure generation scripts (PDF/PNG/SVG with automated overlap/clipping audit).

## Build and Smoke Test

Use Ubuntu 22.04 or 24.04 on x86-64 with Python 3.10+. Clone into a path without spaces. `setup.sh` installs build dependencies via APT and builds the pinned Yosys and ABC revisions in `versions.env` (pass `--no-apt` if dependencies are already installed).

```bash
BUILD_JOBS=8 bash setup.sh
bash build_benchmarks.sh gcd_miter
python3 run_matrix.py --benchmarks gcd_miter --configs ABC-PDR,SymLift_Full \
    --jobs 1 --timeout 60 --memory-mib 4096 --out results/smoke
python3 certify_all.py --results results/smoke/results.jsonl --timeout 60
python3 summarize.py --results results/smoke/results.jsonl
```

The configuration key `SymLift_Full` is retained for command-line compatibility and invokes the full RelIC configuration (`-s -O -W -K -A -U`).

## Independent Verification & Boundaries

Solver outcomes and independent checks are always recorded separately:
- `certify_all.py` / `tools/verify_invariant.py` validates candidate invariants with unmodified reference ABC (`inv_check`) on the folded augmented model and replays counterexamples via `read_cex`.
- Across our archived 3600 s evaluation, reference ABC directly accepts **13/14** safe candidates (9/10 DATE 2026 author benchmarks including the 9,701-latch Rocket miter, plus 4/4 custom safe benchmarks), and **36/36** negative-control witnesses replay at their designated output and cycle on their recorded solver inputs.
- For `FP_MUL`, `tools/certify_fpmul_w520_btor.py` verifies RTL-level product congruence for `w520`; mapped-netlist cofactor equivalence on the synthesized AIGER remains an explicit open boundary.


## Soundness Regression Suite & Executable Verifiers

To guard against spurious congruence rules and confirm end-to-end model correspondence:

```bash
# 1. Run ACCC & Mux-ACCC soundness regression suite (6 static + 5 dynamic checks,
#    including the 2-bit swapped-PI counterexample r1'=(p & ~q), r2'=(q & ~p))
python3 tests/test_accc_soundness.py

# 2. Verify bit-for-bit original <-> augmented AIGER binding (zero observer fanout,
#    identical original cones/PIs/POs/constraints, and all-zero initialization)
python3 tools/verify_model_binding.py --help

# 3. Verify non-vacuity on safe AIGER miters via bounded model checking (unequal secrets
#    with active copies satisfying folded assumptions)
python3 tools/check_nonvacuity.py --help
```

Archived workstation verification reports (`16/16` model-binding PASS, `12/12` non-vacuity PASS, `48` unconfounded `A3`--`A5` trials with `30/30` `inv_check` PASS and `12/12` original-miter `read_cex` PASS) are in `results_archive/local_soundness_reverify/`.

## License

RelIC contributions are released under the MIT license ([LICENSE](LICENSE)). The ABC portions retain their original license notice in [LICENSE-ABC.txt](LICENSE-ABC.txt). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for upstream sources.
