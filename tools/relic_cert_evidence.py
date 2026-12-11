"""Read the supplemental direct Rocket certificate beside the main run matrix."""

import ast
from pathlib import PurePosixPath
import re


ROCKET_CERT_LOG = "planA_extra_certs_and_loo_v2/rocket_real_cert.log"


def read_rocket_certificate(path, run):
    log = path.read_text(encoding="utf-8")
    command = re.search(r'(?m)^\s*Command being timed: "([^"\n]+)"$', log)
    result = re.search(r"(?m)^\{'valid':.*\}$", log)
    wall = re.search(r"(?m)^\s*Elapsed \(wall clock\).*:\s+(\d+):(\d+\.\d+)$", log)
    rss = re.search(r"(?m)^\s*Maximum resident set size \(kbytes\):\s+(\d+)$", log)
    if not (command and result and wall and rss
            and re.search(r"(?m)^\s*Exit status: 0$", log)
            and re.search(r"(?m)^REAL_ROCKET_CERT=PASS$", log)):
        raise ValueError(f"Incomplete direct certificate log: {path}")

    paths = {
        "--aig": PurePosixPath(run["aig"]).relative_to("../.."),
        "--rel": PurePosixPath(run["relation"]).relative_to("../.."),
        "--pla": PurePosixPath("results/planA_author_large_3600s") / run["invariant"],
        "--abc": "tools/ref_abc",
    }
    args = command[1].split()
    if (run["status"] != "UNSAT" or "tools/verify_invariant.py" not in args
            or not {"--sym", "--sem"} <= set(args)
            or any(f"{flag} {value}" not in command[1] for flag, value in paths.items())):
        raise ValueError(f"Direct certificate does not match the archived Rocket run: {path}")

    details = ast.literal_eval(result[0])
    check = re.search(r"Invariant verification succeeded\.\s+Time =\s+(\d+\.\d+) sec",
                      details["raw_output"])
    if details["valid"] is not True or "inv_put; inv_check;" not in details["raw_output"] or not check:
        raise ValueError(f"Missing successful reference invariant check: {path}")
    return details, float(check[1]), 60 * int(wall[1]) + float(wall[2]), int(rss[1])
