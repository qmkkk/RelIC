# RelIC

RelIC checks whether two executions of a synchronous circuit can differ in observable timing. It extends ABC-PDR with passive observers, paired induction and guarded word relations. The independent checker tests the reconstructed invariant against the augmented circuit after checking its correspondence with the original.

## Current implementation

The main branch encodes each comparison as an exact XOR, keeps unassigned values unknown and rechecks affected queries after frame strengthening and generalization. Explicit signed discovery stops on failed sampling. The non-vacuity checker distinguishes a timeout message from an echoed solver command. These changes were tested separately from the timing comparison.

For this branch, start in the repository root, verify the sources and run the small checks. Then follow the build commands below starting at `BUILD_JOBS`. Use a clean build directory per version.

```bash
sha256sum -c source.sha256
python3 tests/test_accc_soundness.py
python3 tests/test_discovery_errors.py
python3 tests/test_finite_checks.py
```

## Reproduce the timed implementation

The tag `relic-eval-v2` identifies the solver patch, observer generator, model checks and configurations used for the timing comparison. To reproduce it, use a fresh checkout in a Linux directory without spaces. Do not mix model caches between revisions.

```bash
git clone --branch relic-eval-v2 --depth 1 https://github.com/qmkkk/RelIC.git relic-eval
cd relic-eval
sha256sum -c evaluation.sha256
python3 tests/test_accc_soundness.py
BUILD_JOBS=8 bash setup.sh
bash build_benchmarks.sh gcd_miter
python3 tools/verify_model_binding.py --batch aig_cache --report binding.json
python3 run_matrix.py --benchmarks gcd_miter --configs ABC-PDR,SymLift_Full \
    --jobs 1 --timeout 60 --memory-mib 4096 --out results/smoke
python3 certify_all.py --results results/smoke/results.jsonl --timeout 900
python3 summarize.py --results results/smoke/results.jsonl
```

Use Python 3.10 or later and a Linux x86-64 host. The setup script uses APT unless invoked with `--no-apt`. It builds Yosys, reference ABC, the SecIC3 ABC implementation and RelIC from the revisions in [versions.env](versions.env). It also fetches the SecIC3 benchmarks. The Rust baseline runner needs a separately built rIC3 binary. The preset does not install it.

The smoke test uses a short limit. For the evaluation, use 3,600 seconds per solver process with the default seed. Run RelIC and baseline groups separately. Use 4,800 MiB per process for the seven smaller published designs and the controls, and 18,000 MiB for Sodor, Enclave and Rocket. Use at most 12, 8 and 3 concurrent RelIC processes for the small designs, controls and large designs respectively. Preprocessing, independent proof checks and witness replay are timed separately. Local wall times depend on host and load.

## Configuration map

Each row adds the named operation to the preceding row. All six use the same extended input for a given design.

| Stage | Key in configurations | Operation |
|---|---|---|
| A0 | `SymLift_Sym` | Copy symmetry |
| A1 | `SymLift_OSRI` | Paired induction hypothesis |
| A2 | `SymLift_CP` | Lifting |
| A3 | `SymLift_CTL` | Predecessor blocking for failed lifts |
| A4 | `SymLift_ACCC` | Structural congruence for full cones and multiplexer branches |
| A5 | `SymLift_Full` | Joint word induction and bounded predecessor blocking |

[configs.json](configs.json) lists the exact flags. The eight custom two-copy controls are in [benchmarks/custom_suite](benchmarks/custom_suite). Keep the generated map, relation and AIG files together in the directory named for the design.

## Check an exported proof

The reference check and witness replay use `certify_all.py`. For a separate SAT check of a RelIC proof, install [python-sat](https://pypi.org/project/python-sat/) with CaDiCaL 1.9.5 support in an isolated Python environment. The checker uses ABC only to recover the latch names for the PLA columns. It compares the original and augmented models, parses the AIGER graph and checks initiation, safety and consecution. An inconclusive SAT query does not count as a proof.

```bash
python3 -m pip install python-sat==1.9.dev16
pla=$(find results/smoke/runs/gcd_miter/SymLift_Full -name invariant.pla -print -quit)
test -s "$pla" && python3 tools/check_proof.py --model aig_cache/gcd_miter --pla "$pla"
```

The JSON record distinguishes the exported clauses (R), their mirrors (M), observer semantics (E) and full closure (J). Only a completed check with `J_valid` true certifies the reconstructed proof. For a counterexample, replay the projected input trace on the original circuit.

## Scope

The timed A5 configuration solved nine of the ten SecIC3 designs within one hour. Floating-point multiplication timed out. A separate arithmetic argument is outside the timed comparison. The timed search uses a partial comparison encoding and may reuse partial assignments after frame changes. Check its results independently.

The existing `results_archive/` and figure generator describe earlier experiments. Do not use those logs as the timing results for this tag. The source checksums in `evaluation.sha256` cover the solver patch, experiment and verification scripts and configuration. They do not attest to compiler output or identical timings.

## License

RelIC contributions use the [MIT license](LICENSE). ABC code retains its [original notice](LICENSE-ABC.txt). See [third-party notices](THIRD_PARTY_NOTICES.md) for the dependencies.
