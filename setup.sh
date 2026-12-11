#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
cd "$root"
source ./versions.env

if [[ ${1:-} == --help ]]; then
    echo 'Usage: bash setup.sh [--no-apt]   (BUILD_JOBS defaults to min(nproc, 8))'
    exit 0
fi
if (( $# > 1 )) || [[ ${1:-} != '' && $1 != --no-apt ]]; then
    echo 'Usage: bash setup.sh [--no-apt]' >&2
    exit 2
fi
if [[ $root =~ [[:space:]] ]]; then
    echo 'Use a package directory without whitespace for the upstream build scripts.' >&2
    exit 2
fi
cores=$(nproc)
jobs=${BUILD_JOBS:-$((cores < 8 ? cores : 8))}
[[ $jobs =~ ^[1-9][0-9]*$ ]] || { echo 'BUILD_JOBS must be positive.' >&2; exit 2; }
if [[ ${1:-} != --no-apt ]]; then
    apt=(apt-get)
    if (( EUID != 0 )); then apt=(sudo apt-get); fi
    "${apt[@]}" update
    "${apt[@]}" install -y ca-certificates build-essential python3 python3-matplotlib git \
        bison flex libfl-dev libreadline-dev tcl-dev libffi-dev pkg-config zlib1g-dev \
        libbz2-dev gawk time util-linux z3
fi

mkdir -p sources tools
exec 9>sources/.setup.lock
flock -n 9

checkout() {
    local url=$1 path=$2 commit=$3
    if [[ ! -d $path/.git ]]; then
        git -c core.autocrlf=false clone --no-checkout "$url" "$path"
        git -C "$path" config core.autocrlf false
        git -C "$path" checkout --detach "$commit"
    fi
    if [[ $(git -C "$path" rev-parse HEAD) != "$commit" ]]; then
        echo "$path has the wrong revision. Expected $commit." >&2
        exit 1
    fi
}

checkout https://github.com/YosysHQ/yosys.git sources/yosys "$YOSYS_COMMIT"
test "$(git -C sources/yosys rev-parse "$YOSYS_TAG^{commit}")" = "$YOSYS_COMMIT"
git -C sources/yosys submodule update --init --recursive
git -C sources/yosys diff --exit-code HEAD --
make -C sources/yosys -j"$jobs" CONFIG=gcc PREFIX="$root/tools/yosys"
make -C sources/yosys CONFIG=gcc PREFIX="$root/tools/yosys" install
tools/yosys/bin/yosys -V | grep -F 'Yosys 0.52'

checkout https://github.com/berkeley-abc/abc.git sources/ref_abc "$REF_ABC_COMMIT"
git -C sources/ref_abc diff --exit-code HEAD --
make -C sources/ref_abc -j"$jobs" ABC_USE_NO_READLINE=1 abc
install -m 755 sources/ref_abc/abc tools/.ref_abc.new
mv -f tools/.ref_abc.new tools/ref_abc

checkout https://github.com/qinhant/abc_exp.git sources/abc_exp "$ABC_EXP_COMMIT"
python3 - <<'PY'
import re
import subprocess
from pathlib import Path

repo = Path('sources/abc_exp')
name = 'src/proof/pdr/pdrMan.c'
path = repo / name
base = subprocess.check_output(['git', '-C', repo, 'show', f'HEAD:{name}'])
fixed = base
for field in (b'vEquivActMap', b'vEquivActUsed'):
    assignment = rb'(?m)^([ \t]*)(p->' + field + rb' = Vec_IntStart\(Aig_ManRegNum\(pAig\)\);)'
    fixed, count = re.subn(assignment, rb'\1// \2', fixed)
    if count != 1:
        raise SystemExit(f'Expected one dead assignment to {field.decode()}, found {count}')
current = path.read_bytes()
if current != base and current != fixed:
    raise SystemExit(f'Unexpected edits in {path}')
if current != fixed:
    path.write_bytes(fixed)
PY
git -C sources/abc_exp diff --exit-code HEAD -- . ':(exclude)src/proof/pdr/pdrMan.c'
abc_build_flags=("OPTFLAGS=-O3 -Wno-implicit-function-declaration" ABC_USE_NO_READLINE=1 abc)
make -C sources/abc_exp -j"$jobs" "${abc_build_flags[@]}"
checkout "$root/sources/abc_exp" sources/abc_dev "$ABC_EXP_COMMIT"
python3 tools/patch_abc_dev.py --exp "$root/sources/abc_exp" --dev "$root/sources/abc_dev"
make -C sources/abc_dev -j"$jobs" "${abc_build_flags[@]}"
ln -sfn ../sources/abc_exp/abc tools/abc_exp
ln -sfn ../sources/abc_dev/abc tools/abc_dev

checkout https://github.com/qinhant/SecIC3.git sources/SecIC3 "$SECIC3_COMMIT"
git -C sources/SecIC3 diff --exit-code HEAD --
{
    cat versions.env
    git -C sources/yosys submodule status --recursive
    tools/yosys/bin/yosys -V
    gcc --version
    python3 --version
    z3 --version
    uname -a
    sha256sum tools/yosys/bin/yosys tools/yosys/bin/yosys-abc tools/ref_abc \
        tools/abc_exp tools/abc_dev tools/*.py
} > .build-info.new
mv -f .build-info.new build-info.txt
echo 'Setup complete. See build-info.txt for revisions and binary hashes.'
