#!/usr/bin/env python3
"""Run all 8 author SecIC3 rIC3 modes on the same host & netlists with CPU pinning and resumable JSONL."""
import argparse, json, os, re, shlex, subprocess, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from queue import SimpleQueue

RIC3_CONFIGS = [
    ("rIC3-Orig",        "original", []),
    ("rIC3-Sym",         "original", ["--symmetry"]),
    ("rIC3-AoN",         "shortcut", ["--equiv-predicate"]),
    ("rIC3-Maximal",     "shortcut", ["--equiv-predicate", "--iterative-predicate-replacement"]),
    ("rIC3-Maximum",     "shortcut", ["--equiv-predicate", "--exhaustive-predicate-replacement"]),
    ("rIC3-Sym+AoN",     "shortcut", ["--symmetry", "--equiv-predicate"]),
    ("rIC3-Sym+Maximal", "shortcut", ["--symmetry", "--equiv-predicate", "--iterative-predicate-replacement"]),
    ("rIC3-Sym+Maximum", "shortcut", ["--symmetry", "--equiv-predicate", "--exhaustive-predicate-replacement"]),
]


def parse_ric3_log(text, returncode, wall_s, timeout_s):
    status = "UNKNOWN"
    low = text.lower()
    if "result: false" in low or "unsafe" in low or re.search(r"\bsat\b", low):
        # Check exact rIC3 output patterns: "RESULT: UNSAT" / "RESULT: SAT" / "safe" / "unsafe"
        pass
    if re.search(r"result:\s*unsat|property\s+holds|\bsafe\b", low) and "unsafe" not in low:
        status = "UNSAT"
    elif re.search(r"result:\s*sat|\bunsafe\b|counterexample", low):
        status = "SAT"
    if "timeout: sending signal" in low or returncode in (124, 137) or (status == "UNKNOWN" and wall_s >= timeout_s - 1):
        status = "TIMEOUT"
    elif any(k in low for k in ("out of memory", "memory allocation", "cannot allocate", "bad_alloc")):
        status = "MEMOUT"
    elif status == "UNKNOWN" and returncode != 0:
        status = "ERROR"
    return status


def run_one(job, out_dir, cpu):
    work = out_dir / "runs" / job["run_id"]
    work.mkdir(parents=True, exist_ok=True)
    log_path = work / "solver.log"
    time_path = work / "time.txt"
    inner = [
        str(job["binary"]), "--engine", "ic3",
        "--model-map", str(job["map"]),
        "--relation-file", str(job["relation"]),
        *job["flags"],
        str(job["aig"]),
    ]
    mem_kib = int(job["memory_mib"]) * 1024
    shell_cmd = f"ulimit -v {mem_kib}; exec " + shlex.join(inner)
    cmd = [
        "taskset", "-c", str(cpu),
        "/usr/bin/time", "-v", "-o", str(time_path),
        "timeout", "--signal=TERM", "--kill-after=10", str(job["timeout_s"]),
        "bash", "-lc", shell_cmd,
    ]
    env = {**os.environ, "LC_ALL": "C", "RUST_LOG": "info"}
    t0 = time.monotonic()
    with log_path.open("w", encoding="utf-8", errors="replace") as lf:
        p = subprocess.run(cmd, cwd=work, stdout=lf, stderr=subprocess.STDOUT, env=env)
    wall = time.monotonic() - t0
    txt = log_path.read_text(encoding="utf-8", errors="replace")
    status = parse_ric3_log(txt, p.returncode, wall, job["timeout_s"])
    rss_m = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)",
                      time_path.read_text(errors="replace") if time_path.exists() else "")
    return {
        "run_id": job["run_id"],
        "benchmark": job["benchmark"],
        "config": job["config"],
        "group": "author_ric3",
        "input": job["input"],
        "flags": job["flags"],
        "timeout_s": job["timeout_s"],
        "memory_mib": job["memory_mib"],
        "status": status,
        "wall_s": round(wall, 4),
        "cpu": cpu,
        "peak_rss_kib": int(rss_m.group(1)) if rss_m else None,
        "returncode": p.returncode,
        "log": str(log_path.relative_to(out_dir)),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", type=Path, required=True)
    ap.add_argument("--ric3", type=Path, required=True)
    ap.add_argument("--benchmarks", required=True)
    ap.add_argument("--jobs", type=int, default=12)
    ap.add_argument("--timeout", type=int, default=3600)
    ap.add_argument("--memory-mib", type=int, default=4800)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    journal = out / "results.jsonl"
    done = {}
    if journal.exists():
        for line in journal.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                done[row["run_id"]] = row

    jobs = []
    for bench in args.benchmarks.split(","):
        for cname, inp, flags in RIC3_CONFIGS:
            rid = f"{bench}/{cname}/default-1"
            if rid in done:
                continue
            bdir = args.cache / bench
            aig = bdir / f"{inp}.aig"
            rel = bdir / f"{inp}.relation"
            mp = bdir / f"{inp}.map"
            if not (aig.is_file() and rel.is_file() and mp.is_file()):
                print(f"SKIP missing files for {rid}", flush=True)
                continue
            jobs.append(dict(
                run_id=rid, benchmark=bench, config=cname, input=inp, flags=flags,
                binary=args.ric3.resolve(), aig=aig.resolve(), relation=rel.resolve(), map=mp.resolve(),
                timeout_s=args.timeout, memory_mib=args.memory_mib,
            ))

    print(f"rIC3 matrix: {len(jobs)} pending, {len(done)} finished, {args.jobs} workers", flush=True)
    if not jobs:
        return
    cpus = sorted(os.sched_getaffinity(0))[:args.jobs]
    pool_q = SimpleQueue()
    for c in cpus:
        pool_q.put(c)

    def worker(j):
        c = pool_q.get()
        try:
            return run_one(j, out, c)
        finally:
            pool_q.put(c)

    with journal.open("a", encoding="utf-8") as jf, ThreadPoolExecutor(len(cpus)) as ex:
        futs = [ex.submit(worker, j) for j in jobs]
        for f in as_completed(futs):
            row = f.result()
            jf.write(json.dumps(row) + "\n")
            jf.flush()
            os.fsync(jf.fileno())
            print(f"{row['run_id']} {row['status']} {row['wall_s']:.2f}s CPU {row['cpu']}", flush=True)


if __name__ == "__main__":
    main()
