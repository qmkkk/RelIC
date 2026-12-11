# RelIC

RelIC (Relational-Congruent IC3) extends ABC-PDR with relational reasoning for checking safety properties of self-composed digital circuits. The repository contains the solver patch, the AIGER observer construction, benchmark runners, and independent invariant and witness checks.

## Build and smoke test

Use Ubuntu 22.04 or 24.04 on x86-64, with Python 3.10 or later. Clone into a directory without spaces. `setup.sh` installs the build dependencies using APT and builds the versions of Yosys and ABC pinned in `versions.env`. Pass `--no-apt` if the dependencies are already installed.

~~~bash
BUILD_JOBS=8 bash setup.sh
bash build_benchmarks.sh gcd_miter
python3 run_matrix.py --benchmarks gcd_miter --configs ABC-PDR,SymLift_Full \
    --jobs 1 --timeout 60 --memory-mib 4096 --out results/smoke
python3 certify_all.py --results results/smoke/results.jsonl --timeout 60
python3 summarize.py --results results/smoke/results.jsonl
~~~

The configuration name `SymLift_Full` is retained for command-line compatibility. It enables the RelIC configuration `-s -O -W -K -A -U`. The benchmark builder uses the upstream SecIC3 artifact and runs the source transformations locally.

Run `bash build_benchmarks.sh` without design names to build all ten upstream designs. The largest designs require substantially more RAM and disk space. Run `python3 run_matrix.py --help` for options to select configurations, set resource limits, and repeat runs. Configure fixed CPU placement for runtime comparisons.

## Verification

The solver result and the independent check are recorded separately. `certify_all.py` checks candidate invariants with reference ABC and replays counterexamples. A failed or timed-out check leaves the solver result unconfirmed. The standalone FP_MUL checker in `tools/certify_fpmul_w520_btor.py` checks an RTL-level obligation. Correspondence with a particular synthesized netlist requires a separate check.

## License

RelIC contributions are released under the MIT license. The ABC portions retain their original notice in [LICENSE-ABC.txt](LICENSE-ABC.txt). See [third-party notices](THIRD_PARTY_NOTICES.md) for the upstream sources used at build time.
