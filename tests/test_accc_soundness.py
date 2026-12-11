#!/usr/bin/env python3
"""Regression tests for ACCC rule generation on synthetic AIGER miters."""

from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from augment_aig_rel import AigBuilder, augment_aig, write_leb128


class AcccSoundnessTests(unittest.TestCase):
    def rules_for(self, pis, cone, declarations=(), with_dependencies=True):
        # r1 and r2 have two bits each. a and b are single-bit dependencies.
        names = ["r_1[0]", "r_1[1]", "r_2[0]", "r_2[1]"]
        partners = [2, 3, 0, 1]
        if with_dependencies:
            names.extend(["a_1[0]", "b_1[0]", "a_2[0]", "b_2[0]"])
            partners.extend([6, 7, 4, 5])
        first_and = 1 + len(pis) + len(names)
        builder = AigBuilder(first_and, [])
        inputs = [2 * (i + 1) for i in range(len(pis))]
        deps = [2 * (len(pis) + i + 1) for i in range(4, len(names))]
        left, right = cone(builder, inputs, deps)
        nexts = [left, left, right, right] + [0] * len(deps)
        gates = len(builder.ands)
        data = bytearray(f"aig {first_and + gates - 1} {len(pis)} {len(names)} 1 {gates}\n".encode())
        data.extend("".join(f"{nxt} 0\n" for nxt in nexts).encode())
        data.extend(b"0\n")
        for i, (a, b) in enumerate(builder.ands, first_and):
            write_leb128(2 * i - a, data)
            write_leb128(a - b, data)
        data.extend("".join(f"i{i} {name}\n" for i, name in enumerate(pis)).encode())
        rows = ["latch symmetry predicate eqinit var_name symmetry_name"]
        rows.extend(f"{i} {j} -1 -1 {names[i]} {names[j]}" for i, j in enumerate(partners))
        rows.extend(f"# pi {i} {j}" for i, j in declarations)
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            aig, rel, aug, aug_rel = (work / name for name in ("orig.aig", "orig.relation",
                                                               "aug.aig", "aug.relation"))
            aig.write_bytes(data)
            rel.write_text("\n".join(rows) + "\n", encoding="utf-8")
            stats = augment_aig(aig, rel, aug, aug_rel)
            lines = aug_rel.read_text().splitlines()
            target = next(line.split()[0] for line in lines
                          if "__symlift_neq__r_1[0]" in line)
            rules = [line for line in lines if line.startswith("# accc ")]
            self.assertEqual(stats["n_accc"], len(rules))
            return [line for line in rules if line.split()[2] == target]

    def test_reviewer_swapped_private_inputs(self):
        def cone(aig, inputs, deps):
            p, q = inputs
            return aig.make_and(p, q ^ 1), aig.make_and(q, p ^ 1)

        self.assertEqual(self.rules_for(["p", "q"], cone, [(0, 1)], with_dependencies=False), [])

    def test_same_support_and_vs_or(self):
        def cone(aig, inputs, deps):
            a1, b1, a2, b2 = deps
            return aig.make_and(a1, b1), aig.make_or(a2, b2)

        self.assertEqual(self.rules_for(["public_u"], cone), [])
        self.assertEqual(self.rules_for(["public_u"],
                                        lambda aig, inputs, deps: tuple(
                                            aig.make_and(inputs[0], lit) for lit in cone(aig, inputs, deps))), [])

    def test_same_support_opposite_leaf_polarities(self):
        def cone(aig, inputs, deps):
            a1, b1, a2, b2 = deps
            return aig.make_and(a1, b1 ^ 1), aig.make_and(a2 ^ 1, b2)

        self.assertEqual(self.rules_for([], cone), [])

    @staticmethod
    def commuted_cone(aig, inputs, deps):
        u = inputs[0]
        a1, b1, a2, b2 = deps
        return aig.make_or(aig.make_and(a1, u), b1), aig.make_or(b2, aig.make_and(u, a2))

    def test_matching_cones_with_shared_pi_and_commuted_operands(self):
        self.assertEqual(self.rules_for(["u"], self.commuted_cone, [(0, 0)]),
                         ["# accc 11 2 9 10 0"])
        self.assertEqual(self.rules_for(["shared_u"], self.commuted_cone),
                         ["# accc 11 2 9 10 0"])

    def test_unclassified_pi_blocks_even_identical_support(self):
        self.assertEqual(self.rules_for(["u"], self.commuted_cone), [])

    def test_copy_name_conflicts_with_fixed_declaration(self):
        for names in (["u_1", "u_2"], ["copy1.u", "copy2.u"]):
            with self.subTest(names=names):
                self.assertEqual(self.rules_for(names, self.commuted_cone, [(0, 0)]), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
