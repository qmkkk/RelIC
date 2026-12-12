"""Small exhaustive checks of two conditional proof arguments and the one-bit fix."""

from pathlib import Path
from itertools import product
import json, re

root = Path(__file__).resolve().parents[1]


def formula(mask, state):
    # 0=neither q nor g, 1=q only, 2=q and g. Thus g implies q.
    return all(v >= (1 if mask >> i & 1 else 2) for i, v in enumerate(state))


def swap(s):
    return (s[1], s[0], s[2])


def holds(s, t, mask):
    return not formula(mask, s) and not formula(mask, swap(s)) and formula(mask, t)


def maskcheck():
    tests = witness = excluded = 0
    outside = None
    for s in product(range(3), repeat=3):
        for t in product(range(3), repeat=3):
            for mask in range(8):
                tests += 1
                if not holds(s, t, mask):
                    continue
                witness += 1
                d = sum(1 << i for i, v in enumerate(t) if v == 1 and (mask >> i) & 1)
                for trial in range(8):
                    if (trial & mask) == trial and (trial & d) == d:
                        assert holds(s, t, trial)
                        excluded += 1
                    if (
                        (trial & mask) != trial
                        and d
                        and (trial & d) == d
                        and not holds(s, t, trial)
                    ):
                        outside = [s, t, mask, d, trial]
    assert outside
    return dict(
        masks_checked=tests,
        witnesses=witness,
        interval_memberships=excluded,
        outside_failure=outside,
    )


def gfp():
    # Three self-mirrored mismatch predicates. 512 choices of directed
    # dependencies. Guard churn includes transitions into, and out of, the guard.
    # A symmetric input may inject a mismatch on entry.
    n = stops = 0
    for dep in product(range(8), repeat=3):
        for inject in (0, 1, 2, 4, 7):
            transitions = []
            for x, cur, next_ in product(range(8), range(2), range(2)):
                y = sum(1 << i for i, bits in enumerate(dep) if bits & x)
                if not cur:
                    y = inject
                transitions.append((x if cur else 0, y if next_ else 0))

            # The exchange acts trivially on each mismatch flag.
            def failures(w):
                return [y & w for x, y in transitions if not (x & w) and (y & w)]

            good = [w for w in range(8) if not failures(w)]
            for order in (0, -1):
                w = 7
                while failures(w):
                    v = failures(w)[order]
                    assert v and not any(v & g for g in good)
                    w &= ~v
                    stops += 1
                assert w in good and all(g & w == g for g in good)
            n += 1
    return dict(rule_guard_instances=n, orders=2, eliminations=stops)


def bit():
    s = (root / "tools/patch_abc_dev.py").read_text(encoding="utf8")
    # Parse actual polarities in all four emitted clause blocks.
    pat = r"tBuf\[0\] = Abc_Var2Lit\(vA, ([01])\); tBuf\[1\] = Abc_Var2Lit\(vB, ([01])\); tBuf\[2\] = (dLit|Abc_LitNot\(dLit\));\s*sat_solver_addclause\(pSat, tBuf, tBuf \+ 3\);"
    rows = re.findall(pat, s)
    assert len(rows) == 16
    checked = 0
    for offset in range(0, 16, 4):
        for a, b in product(range(2), repeat=2):
            possible = []
            for d in [0, 1]:
                if all(
                    (a ^ int(l)) or (b ^ int(r)) or (d ^ (p != "dLit"))
                    for l, r, p in rows[offset : offset + 4]
                ):
                    possible.append(d)
                checked += 1
            assert possible == [a ^ b]
    return dict(sites=4, assignments=checked)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    r = dict(interval=maskcheck(), family=gfp(), xor=bit())
    print(r)
