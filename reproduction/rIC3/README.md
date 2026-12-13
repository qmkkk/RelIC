# SecIC3 rIC3 baseline

The baseline starts from [the SecIC3 rIC3 implementation](https://github.com/qinhant/rIC3_exp/tree/49a72b6bddd3fce56c355a0de5d93a5218995f35). Its upstream license is included here.

- `coi-restore.patch` uses restored latch IDs to find the matching relation entries after cone-of-influence reduction.
- `preserve-proved-cube.patch` retains the already proved cube when replacement produces an empty list.
- `Cargo.lock` records the build dependencies of the evaluated baseline.

Use Linux x86-64 with Rustup and the `nightly-2025-06-15` toolchain. The same C/C++ build tools used for the ABC and Yosys build are required, along with CMake. Run `bash reproduction/build_ric3.sh` in a clean clone. The script prints the dependencies' commits and the resulting executable digest.

The rIC3 study records contain solver outcomes. The independent RelIC and ABC checks consume the corresponding exported clauses or original input traces.
