"""Paths, hashes and result files shared by the matrix tools."""

import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOLVED = {"SAT", "UNSAT"}


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as src:
        for block in iter(lambda: src.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def result_rows(path, repair=False):
    """Only the writer, under the matrix lock, may repair a torn final line."""
    rows = {}
    with path.open("r+b" if repair else "rb") as stream:
        while line := stream.readline():
            complete = line.endswith(b"\n")
            try:
                row = json.loads(line)
                run_id = row["run_id"]
            except (ValueError, KeyError, TypeError) as error:
                if not complete and repair:
                    stream.truncate(stream.tell() - len(line))
                    break
                raise ValueError(f"Invalid JSONL row in {path} at byte {stream.tell() - len(line)}") from error
            if run_id in rows:
                raise ValueError(f"Duplicate run_id in {path}: {run_id}")
            rows[run_id] = row
            if not complete and repair:
                stream.write(b"\n")
                break
        if repair:
            stream.flush()
            os.fsync(stream.fileno())
    return rows
