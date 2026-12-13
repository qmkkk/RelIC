# RelIC

RelIC checks whether two executions of a synchronous circuit can differ in observable timing. It extends ABC-PDR with passive observers, paired induction and guarded word relations. The independent checker tests the reconstructed invariant against the augmented circuit after checking its correspondence with the original.

## Current implementation

RelIC uses an exact XOR for each explicit comparison, preserves unknown values and repeats a query after relevant frame clauses are installed. The solver, observer generator and verifier used in the matched timing study are pinned at [16a7e759231fc95edb4c65654538d256e058ddee](https://github.com/qmkkk/RelIC/tree/16a7e759231fc95edb4c65654538d256e058ddee). The repository also provides the two compatibility patches for the SecIC3 rIC3 baseline.

On a Linux x86-64 host, check the inputs and build the solvers in a directory without spaces. The setup script uses APT unless invoked with `--no-apt`.

```bash
sha256sum -c source.sha256
python3 tests/test_accc_soundness.py
python3 tests/test_discovery_errors.py
python3 tests/test_finite_checks.py
BUILD_JOBS=8 bash setup.sh
bash build_benchmarks.sh gcd_miter
python3 tools/verify_model_binding.py --batch aig_cache --report binding.json
python3 run_matrix.py --benchmarks gcd_miter --configs Sym+Maximal,SymLift_Full \
    --jobs 1 --timeout 60 --memory-mib 4800 --out results/smoke
python3 certify_all.py --results results/smoke/results.jsonl --timeout 900
```

[The baseline build notes](reproduction/rIC3/README.md) give the Rust toolchain and patches. To run its eight configurations on an example:

```bash
bash reproduction/build_ric3.sh
python3 run_ric3_matrix.py --cache aig_cache --ric3 tools/rIC3_compat \
    --benchmarks gcd_miter --jobs 1 --timeout 60 --memory-mib 4800 --out results/ric3-smoke
```

The two scripts above provide smoke tests. The matched study uses fixed profiles `Sym+Maximal`, `rIC3-Sym+Maximal` and `SymLift_Full` on ten published designs at 3,600 seconds each. A separate sweep uses all profiles at 1,800 seconds each. Address-space limits are 18,000 MiB for Sodor, Enclave and Rocket and 4,800 MiB elsewhere. Use the default seeds, pin each run to one CPU and preserve each original model, selected variant, relation file and solver command. Times depend on the host.

The tag [relic-eval-v2](https://github.com/qmkkk/RelIC/tree/relic-eval-v2) preserves an earlier implementation and scripts. Use a clean build and model cache for each source revision.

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

Timing claims depend on the selected input contract, observation and resource budget. The existing `results_archive/` documents earlier evaluations. The independent checker validates each safety candidate against its bound graph.

## License

RelIC contributions use the [MIT license](LICENSE). ABC code retains its [original notice](LICENSE-ABC.txt). See [third-party notices](THIRD_PARTY_NOTICES.md) for the dependencies.
