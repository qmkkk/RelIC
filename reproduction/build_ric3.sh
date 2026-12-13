#!/usr/bin/env bash
# Build the baseline used in the matched comparison.
set -euo pipefail
repo=$(cd -- "$(dirname -- "$0")/.." && pwd -P)
cd "$repo"
commit=49a72b6bddd3fce56c355a0de5d93a5218995f35
build="$repo/sources/rIC3_compat"
patches="$repo/reproduction/rIC3"
mkdir -p "$repo/sources"
if [[ -e "$build" ]]; then
    echo "Build directory already exists. Use a fresh checkout to rebuild." >&2
    exit 2
fi
git init --quiet "$build"
git -C "$build" fetch --depth 1 https://github.com/qinhant/rIC3_exp.git "$commit"
git -C "$build" checkout --quiet --detach FETCH_HEAD
test "$(git -C "$build" rev-parse HEAD)" = "$commit"
git -C "$build" submodule update --init --recursive
git -C "$build" apply "$patches/coi-restore.patch" "$patches/preserve-proved-cube.patch"
cp "$patches/Cargo.lock" "$build/Cargo.lock"
(
    cd "$build"
    cargo +nightly-2025-06-15 build --release --locked
)
ln -sfn ../sources/rIC3_compat/target/release/rIC3 "$repo/tools/rIC3_compat"
git -C "$build" submodule status --recursive
sha256sum "$repo/tools/rIC3_compat"
