#!/usr/bin/env python3
"""Run the SecIC3 and SymLift matrix using the CPUs available to this process."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import product
import json
import os
from pathlib import Path
from queue import SimpleQueue
import re
import shlex
import signal
import subprocess
import tempfile
import threading
import time

from matrix_data import ROOT, result_rows, sha256

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]*\Z")
PDR_SAT = re.compile(r"\bOutput\s+(\d+)\b[^\n]*?\bwas asserted in frame\s+(\d+)", re.I)
PDR_TIME = re.compile(r"\bTime\s*=\s*([0-9.]+)\s*sec", re.I)
LIMIT = re.compile(r"(?:out of memory|cannot allocate memory|std::bad_alloc|memory exhausted|allocation failed)\b", re.I)
PDR_TIMEOUT = re.compile(r"(?:reached (?:the )?timeout|time limit (?:was )?(?:reached|exceeded))", re.I)
RESERVED = {"-T", "-I", "-R", "-v", "-d", "-h"}


def unique_selection(values, allowed, label):
    chosen = list(allowed) if values is None else values.split(",")
    if len(set(chosen)) != len(chosen) or any(item not in allowed for item in chosen):
        raise ValueError(f"Invalid {label} selection {chosen!r}. Choose from {', '.join(allowed)}")
    return chosen


def read_configs(path):
    configs = {}
    for cfg in json.loads(path.read_text(encoding="utf-8"))["configs"]:
        name = cfg["name"]
        if not NAME.fullmatch(name) or name in configs:
            raise ValueError(f"Invalid or duplicate config name: {name}")
        if cfg["group"] not in {"author", "ours"} or cfg["input"] not in {"original", "shortcut", "rel_aug"}:
            raise ValueError(f"Unknown group or input variant in {name}")
        for key in ("flags", "seed_flags"):
            flags = cfg.get(key, [])
            if not isinstance(flags, list):
                raise ValueError(f"{key} must be a list of arguments in {name}")
            for arg in flags:
                if key == "seed_flags" and arg == "{seed}":
                    continue
                if not isinstance(arg, str) or not re.fullmatch(r"-[A-Za-z]|[+-]?\d+(?:\.\d+)?", arg) or arg in RESERVED:
                    raise ValueError(f"Unsupported {key} entry {arg!r} in {name}")
        if cfg.get("seed_flags") and "{seed}" not in cfg["seed_flags"]:
            raise ValueError(f"seed_flags must contain a {{seed}} argument in {name}")
        configs[name] = cfg
    if not configs:
        raise ValueError(f"No configurations in {path}")
    return configs


def parse_log(path, returncode):
    status, frames, bad_output, bad_frame, solver_time = "UNKNOWN", None, None, None, None
    stats, symlift = "", ""
    timed_out, out_of_memory, command_error = False, False, False
    with path.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            if line.startswith("ABC command line:"):
                continue
            if m := re.match(r"\s*(\d+)\s*:\s*\d+", line):
                frames = int(m[1])
            if m := re.match(r"\s*Reached timeout .*? in frame (\d+)", line):
                frames = int(m[1])
            if m := PDR_SAT.search(line):
                status, bad_output, bad_frame = "SAT", int(m[1]), int(m[2])
                if m_time := PDR_TIME.search(line):
                    solver_time = float(m_time[1])
            if re.match(r"\s*Property (?:proved|undecided)\b", line, re.I):
                if "proved" in line.lower():
                    status = "UNSAT"
                if m := PDR_TIME.search(line):
                    solver_time = float(m[1])
            if line.lstrip().startswith("Block ="):
                stats = line.strip()
            if "SymLift:" in line:
                symlift = line.strip()
            timed_out |= line.startswith("timeout: sending signal KILL") or bool(PDR_TIMEOUT.search(line))
            out_of_memory |= bool(LIMIT.search(line))
            command_error |= bool(re.match(r"\s*(?:error\b|usage: pdr\b|unknown command\b|cannot (?:open|read)\b)", line, re.I))
    if timed_out:
        status = "TIMEOUT"
    elif out_of_memory:
        status = "MEMOUT"
    elif returncode or command_error:
        status = "ERROR"
    if frames is None and bad_frame is not None:
        frames = bad_frame
    return dict(status=status, frames=frames, bad_output=bad_output, bad_frame=bad_frame,
                solver_time_s=solver_time, stats_line=stats, symlift_stats_line=symlift)


def execute(job, directory, cpu_pool, stop):
    if stop.is_set():
        return None
    cpu = cpu_pool.get()
    try:
        return run_one(job, directory, cpu, stop)
    finally:
        cpu_pool.put(cpu)


def run_one(job, directory, cpu, stop):
    attempts = directory / "runs" / job["run_id"]
    attempts.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="attempt-", dir=attempts))
    # ABC receives fixed local names, independent of whitespace in user paths.
    for local, key in (("input.aig", "aig"), ("input.relation", "relation")):
        (work / local).symlink_to(os.path.relpath(directory / job[key], work))
    timeout = str(job["timeout_s"])
    flags = " ".join(job["flags"])
    abc_cmd = (f"read input.aig; fold; pdr -v -d -T {timeout} -I invariant.pla -R input.relation"
               f" {flags}; write_cex -a -t witness.cex;")
    command = ["/usr/bin/time", "-v", "-o", "time.txt", "timeout", "--foreground", "--verbose",
               "--signal=KILL", timeout, "bash", "-c", 'ulimit -v "$1" || exit 125; shift; exec "$@"',
               "run-matrix", str(job["memory_mib"] * 1024), "taskset", "-c", str(cpu),
               str((directory / job["binary"]).absolute()), "-s", "-c", abc_cmd]
    start = time.monotonic()
    with (work / "solver.log").open("wb") as log:
        with subprocess.Popen(command, cwd=work, stdout=log, stderr=subprocess.STDOUT,
                              env={**os.environ, "LC_ALL": "C"}, start_new_session=True) as child:
            while True:
                try:
                    returncode = child.wait(timeout=0.25)
                    break
                except subprocess.TimeoutExpired:
                    if stop.is_set():
                        try:
                            os.killpg(child.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                        return None
    wall = time.monotonic() - start
    result = parse_log(work / "solver.log", returncode)
    time_log = work / "time.txt"
    rss = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)",
                    time_log.read_text() if time_log.exists() else "")
    artifacts = {}
    for key, name in (("invariant", "invariant.pla"), ("cex", "witness.cex")):
        file = work / name
        if file.exists() and file.stat().st_size:
            artifacts[key] = file.relative_to(directory).as_posix()
            artifacts[f"{key}_sha256"] = sha256(file)
    return {**job, **result, **artifacts, "wall_s": wall, "time_s": wall, "cpu": cpu,
            "peak_rss_kib": int(rss[1]) if rss else None, "returncode": returncode,
            "command": command, "command_line": shlex.join(command),
            "cwd": work.relative_to(directory).as_posix(),
            "log": (work / "solver.log").relative_to(directory).as_posix(),
            "time_log": time_log.relative_to(directory).as_posix()}


def make_plan(args, output):
    catalog = dict(line.split("\t", 1) for line in (ROOT / "benchmarks.tsv").read_text(encoding="utf-8").splitlines())
    for source in sorted(args.cache.glob("*/source.sv")):
        design = source.parent.name
        if NAME.fullmatch(design) and source.with_name("manifest.sha256").is_file():
            catalog.setdefault(design, "Custom suite")
    benches = unique_selection(args.benchmarks, catalog, "benchmark")
    configs = read_configs(args.config_file)
    names = unique_selection(args.configs, configs, "config")
    seeds = [None] if args.seeds is None else [int(seed) for seed in args.seeds.split(",")]
    if len(seeds) != len(set(seeds)) or any(seed is not None and seed < 0 for seed in seeds):
        raise ValueError("Seeds must be distinct nonnegative integers")
    if args.seeds is not None and (unseeded := [name for name in names if not configs[name].get("seed_flags")]):
        raise ValueError(f"Explicit seeds require seed_flags for every selected config: {', '.join(unseeded)}")

    hashes = {}
    jobs = []
    binaries = {"author": args.abc_exp, "ours": args.abc_dev}
    for bench, name, seed, repeat in product(benches, names, seeds, range(1, args.repeats + 1)):
        cfg = configs[name]
        aig = args.cache / bench / f"{cfg['input']}.aig"
        relation = aig.with_suffix(".relation")
        binary = binaries[cfg["group"]]
        for path in (aig, relation, binary):
            if path not in hashes:
                hashes[path] = sha256(path)
        if not os.access(binary, os.X_OK):
            raise ValueError(f"Solver is not executable: {binary}")
        flags = list(cfg["flags"])
        if seed is not None:
            flags.extend(str(seed) if token == "{seed}" else token for token in cfg["seed_flags"])
        seed_label = "default" if seed is None else str(seed)
        jobs.append(dict(run_id=f"{bench}/{name}/{seed_label}-{repeat}", benchmark=bench, config=name,
                         group=cfg["group"], author_id=cfg.get("author_id"), input=cfg["input"],
                         flags=flags, seed=seed, repeat=repeat, timeout_s=args.timeout, memory_mib=args.memory_mib,
                         aig=os.path.relpath(aig, output), relation=os.path.relpath(relation, output),
                         binary=os.path.relpath(binary, output), binary_sha256=hashes[binary],
                         aig_sha256=hashes[aig], relation_sha256=hashes[relation]))
    return {"schema": 1, "jobs": jobs}


def run_matrix(args):
    import fcntl

    available = sorted(os.sched_getaffinity(0))
    cpus = list(map(int, unique_selection(args.cpus, list(map(str, available)), "CPU")))
    if args.jobs is not None and args.jobs > len(cpus):
        raise ValueError(f"Requested {args.jobs} jobs for {len(cpus)} available CPUs")
    workers = args.jobs or len(cpus)
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    with (out / ".matrix.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        plan = make_plan(args, out)
        plan_path = out / "matrix.json"
        if plan_path.exists():
            if json.loads(plan_path.read_text(encoding="utf-8")) != plan:
                raise ValueError("This directory has a different matrix or input hashes. Choose a new --out.")
        else:
            draft = out / ".matrix.json.new"
            draft.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
            draft.replace(plan_path)
        journal = out / "results.jsonl"
        journal.touch(exist_ok=True)
        completed = result_rows(journal, repair=True)
        ids = {job["run_id"] for job in plan["jobs"]}
        if completed.keys() - ids:
            raise ValueError("JSONL contains runs outside the saved matrix")
        pending = [job for job in plan["jobs"] if job["run_id"] not in completed]
        workers = min(workers, len(pending))
        print(f"{len(pending)} pending, {len(completed)} finished, {workers} active CPU slots", flush=True)
        if not pending:
            return
        cpu_pool = SimpleQueue()
        for cpu in cpus[:workers]:
            cpu_pool.put(cpu)
        stop = threading.Event()
        with journal.open("a", encoding="utf-8", newline="\n") as dst, ThreadPoolExecutor(workers) as pool:
            futures = [pool.submit(execute, job, out, cpu_pool, stop) for job in pending]
            try:
                for future in as_completed(futures):
                    row = future.result()
                    dst.write(json.dumps(row) + "\n")
                    dst.flush()
                    os.fsync(dst.fileno())
                    print(f"{row['run_id']} {row['status']} {row['wall_s']:.3f}s CPU {row['cpu']}", flush=True)
            except BaseException:
                stop.set()
                raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config-file", type=Path, default=ROOT / "configs.json")
    parser.add_argument("--cache", type=Path, default=ROOT / "aig_cache")
    parser.add_argument("--out", type=Path, default=ROOT / "results")
    parser.add_argument("--abc-exp", type=Path, default=ROOT / "tools/abc_exp")
    parser.add_argument("--abc-dev", type=Path, default=ROOT / "tools/abc_dev")
    parser.add_argument("--benchmarks", help="comma-separated design names, default all")
    parser.add_argument("--configs", help="comma-separated configuration names, default all")
    parser.add_argument("--seeds", help="comma-separated integers for configurations with seed_flags")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--timeout", type=int, default=3600, help="wall and ABC limits in seconds")
    parser.add_argument("--memory-mib", type=int, default=16384, help="virtual memory limit per process")
    parser.add_argument("--jobs", type=int, help="worker count, default all selected CPUs")
    parser.add_argument("--cpus", help="comma-separated allowed logical CPU IDs, default process affinity")
    args = parser.parse_args()
    if min(args.repeats, args.timeout, args.memory_mib, args.jobs if args.jobs is not None else 1) < 1:
        parser.error("repeats, timeout, memory-mib and jobs must be positive")
    try:
        signal.signal(signal.SIGTERM, handle_termination)
        run_matrix(args)
    except (KeyError, ValueError, OSError) as error:
        parser.exit(2, f"{error}\n")
    except KeyboardInterrupt:
        parser.exit(130, "Interrupted. Re-run the same command to resume.\n")


def handle_termination(_signal, _frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    main()
