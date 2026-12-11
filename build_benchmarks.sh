#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C PYTHONDONTWRITEBYTECODE=1
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
source "$root/versions.env"
suite=${SYMLIFT_CUSTOM_SUITE:-"$root/../benchmarks/custom_suite"}
if [[ -z ${SYMLIFT_CUSTOM_SUITE:-} && -d $root/benchmarks/custom_suite ]]; then
    suite="$root/benchmarks/custom_suite"
fi

if [[ ${1:-} == --help ]]; then
    echo 'Usage: bash build_benchmarks.sh [DESIGN ...]'
    echo 'With no arguments, build all ten author designs and every custom .sv design sequentially.'
    echo 'Set SYMLIFT_CUSTOM_SUITE to override the custom suite directory.'
    cat "$root/benchmarks.tsv"
    exit 0
fi
cache="$root/aig_cache"
checkout="$root/sources/SecIC3"
yosys_dir="$root/tools/yosys/bin"
[[ $(git -C "$checkout" rev-parse HEAD) == "$SECIC3_COMMIT" ]]
git -C "$checkout" diff --exit-code HEAD --
"$yosys_dir/yosys" -V | grep -F 'Yosys 0.52'
test -x "$yosys_dir/yosys-abc"
test -x "$root/tools/abc_exp"
command -v z3 >/dev/null || { echo 'z3 is required for --discover-signed.' >&2; exit 1; }
export PATH="$yosys_dir:$root/tools:$root/sources/abc_exp:$PATH"

declare -A notes custom_sources
declare -a all_designs
while IFS=$'\t' read -r design note; do
    notes["$design"]=$note
    all_designs+=("$design")
done < "$root/benchmarks.tsv"
if [[ -n ${SYMLIFT_CUSTOM_SUITE:-} && ! -d $suite ]]; then
    echo "Custom suite directory does not exist: $suite" >&2
    exit 2
fi
if [[ -d $suite ]]; then
    suite=$(cd -- "$suite" && pwd -P)
fi
shopt -s nullglob
for source in "$suite"/*.sv; do
    design=${source##*/}
    design=${design%.sv}
    if [[ ! $design =~ ^[a-zA-Z0-9][a-zA-Z0-9_.+-]*$ || ${notes[$design]+known} ]]; then
        echo "Invalid or duplicate custom design name: $design" >&2
        exit 2
    fi
    custom_sources["$design"]=$source
    notes["$design"]='Custom suite'
    all_designs+=("$design")
done
shopt -u nullglob
designs=("$@")
if (( $# == 0 )); then designs=("${all_designs[@]}"); fi
for design in "${designs[@]}"; do
    if [[ ! $design =~ ^[a-zA-Z0-9][a-zA-Z0-9_.+-]*$ || ! ${notes[$design]+known} ]]; then
        echo "Unknown design: $design" >&2
        exit 2
    fi
done

mkdir -p "$cache/.staging"
exec 9>"$cache/.build.lock"
flock -n 9
recipe="$cache/.recipe.sha256"
build_recipe=$(cd "$root" && sha256sum versions.env build_benchmarks.sh \
    tools/yosys/bin/yosys tools/yosys/bin/yosys-abc tools/abc_exp \
    tools/augment_aig_rel.py tools/discover_signed_rel.py "$(command -v z3)")
if [[ -f $recipe ]] && [[ $(cat "$recipe") != "$build_recipe" ]]; then
    echo 'The benchmark recipe or binaries changed. Move the old aig_cache aside before rebuilding.' >&2
    exit 1
fi
printf '%s\n' "$build_recipe" > "$cache/.recipe.new"
mv -f "$cache/.recipe.new" "$recipe"

# Match the local copy of the author repo, including LF-normalized scripts.
workspace="$cache/.workspace"
if [[ ! -d $workspace ]]; then
    snapshot=$(mktemp -d "$cache/.staging/secic3.XXXXXXXX")
    git -C "$checkout" archive "$SECIC3_COMMIT" | tar -xf - -C "$snapshot"
    find "$snapshot/scripts" -maxdepth 1 -type f \( -name '*.ys' -o -name '*.sh' -o -name '*.py' \) \
        -exec sed -i 's/\r$//' {} +
    mkdir -p "$snapshot/aig_cache"
    mv -T "$snapshot" "$workspace"
fi
cd "$workspace"

# The working directory and script options match the local tools/build_aigs.sh flow.
stage_command() {
    local name=$1
    shift
    /usr/bin/time -v -o "$work/$name.time" "$@" > "$work/$name.log" 2>&1 || {
        tail -n 25 "$work/$name.log" >&2
        echo "Failed $name for $design. See $work_abs" >&2
        exit 1
    }
}

write_manifest() {
    local directory=$1 manifest=$2
    (
        cd "$directory"
        find . -type f ! -name manifest.sha256 -printf '%P\0' \
            | sort -z | xargs -0 -r sha256sum
    ) > "$manifest"
}

update_manifest() {
    local d
    {
        for d in "${all_designs[@]}"; do
            if [[ -f $cache/$d/manifest.sha256 ]]; then
                sed "s|  |  $d/|" "$cache/$d/manifest.sha256"
                (cd "$cache" && sha256sum "$d/manifest.sha256")
            fi
        done
    } > "$cache/.manifest.new"
    mv -f "$cache/.manifest.new" "$cache/manifest.sha256"
}

for design in "${designs[@]}"; do
    echo "=== $design === ${notes[$design]}"
    final="$cache/$design"
    if [[ -e $final ]]; then
        (cd "$final" && sha256sum --quiet --strict -c manifest.sha256)
        if [[ ${custom_sources[$design]+custom} ]] && ! cmp -s -- "${custom_sources[$design]}" "$final/source.sv"; then
            echo "The source for $design changed. Move $final aside before rebuilding." >&2
            exit 1
        fi
        update_manifest
        continue
    fi
    work_abs=$(mktemp -d "$cache/.staging/$design.XXXXXXXX")
    work="aig_cache/$design"
    ln -sfnT "$work_abs" "$work"
    source="verilog/$design.sv"
    if [[ ${custom_sources[$design]+custom} ]]; then
        source="$work/source.sv"
        cp -- "${custom_sources[$design]}" "$source"
    fi
    stage_command flatten python3 scripts/transform_verilog.py \
        --input "$source" --output "$work/flatten.sv" --top top --option flatten
    stage_command orig_aig python3 scripts/transform_verilog.py \
        --input "$work/flatten.sv" --output "$work/original.aig" --top top --option verilog_to_aig
    stage_command shortcut python3 scripts/shortcut_signals.py \
        --input "$work/flatten.sv" --output "$work/shortcut.sv" --top top -sk
    stage_command sc_aig python3 scripts/transform_verilog.py \
        --input "$work/shortcut.sv" --output "$work/shortcut.aig" --top top --option verilog_to_aig
    for file in original.aig original.relation shortcut.aig shortcut.relation; do
        if [[ ! -s $work/$file ]]; then
            echo "Author preprocessing did not produce $file. See $work_abs" >&2
            exit 1
        fi
    done
    stage_command augment python3 "$root/tools/augment_aig_rel.py" --discover-signed \
        "$work/original.aig" "$work/original.relation" "$work/rel_aug.aig" "$work/rel_aug.relation"
    for file in rel_aug.aig rel_aug.relation; do test -s "$work/$file"; done
    write_manifest "$work_abs" "$work_abs/manifest.sha256"
    mv -T "$work_abs" "$final"
    ln -sfnT "$final" "$work"
    update_manifest
    echo "Saved $final"
done
