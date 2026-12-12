#!/usr/bin/env python3
"""Regression tests for ACCC rule generation on synthetic AIGER miters."""

from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from augment_aig_rel import AigBuilder, augment_aig, write_leb128
from verify_model_binding import parse_aiger, verify_binding


def reset_step(model, inputs):
    values = {0: 0, **dict(zip(model.inputs, inputs))}
    values.update((lhs, init) for lhs, _, init in model.latches)

    def value(lit):
        return values[lit & ~1] ^ (lit & 1)

    for lhs, (a, b) in model.ands.items():
        values[lhs] = value(a) & value(b)
    return [value(nxt) for _, nxt, _ in model.latches]


class AcccSoundnessTests(unittest.TestCase):
    def test_m2_reversed_word_observer_commutation(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            orig, rel = work / "original.aig", work / "original.relation"
            aug, relation = work / "rel_aug.aig", work / "rel_aug.relation"
            orig.write_bytes(b"aig 10 2 8 0 0 1\n2\n4\n4\n2\n2\n4\n2\n4\n0\n")
            rel.write_text("""latch symmetry predicate eqinit var_name symmetry_name
0 3 -1 -1 copy1.a[0] copy2.a[1]
1 2 -1 -1 copy1.a[1] copy2.a[0]
2 1 -1 -1 copy2.a[0] copy1.a[1]
3 0 -1 -1 copy2.a[1] copy1.a[0]
4 6 -1 -1 copy1.b[0] copy2.b[0]
5 7 -1 -1 copy1.b[1] copy2.b[1]
6 4 -1 -1 copy2.b[0] copy1.b[0]
7 5 -1 -1 copy2.b[1] copy1.b[1]
# pi 0 0
# pi 1 1
""", encoding="utf-8")
            stats = augment_aig(orig, rel, aug, relation, discover_signed=True)
            self.assertEqual((stats["s_live"], stats["new_L"]), (8, 15))
            rows = {int(f[0]): list(map(int, f[:8])) for f in
                    (line.split() for line in relation.read_text().splitlines()) if f and f[0].isdigit()}
            self.assertEqual((rows[9][1], rows[10][1]), (10, 9))

            def members(q):
                return {frozenset((i, row[6])) for i, row in rows.items() if row[2] == q}

            self.assertEqual(members(9), {frozenset((0, 6)), frozenset((1, 7))})
            self.assertEqual(members(10), {frozenset((3, 4)), frozenset((2, 5))})
            model = parse_aiger(aug.read_bytes())
            self.assertEqual(reset_step(model, [0, 1])[9:11], [0, 0])
            result = verify_binding(orig, aug)
            self.assertEqual(result["status"], "PASS", result)
            self.assertTrue(result["checks"]["observer_mirror_commutation"])

            # A stale v4 partner column is also an error, even if both AIG
            # roots happen to reduce to constant zero.
            good = relation.read_bytes()
            stale = {2: 4, 3: 5, 4: 2, 5: 3}
            lines = []
            for line in good.decode().splitlines():
                fields = line.split()
                if fields[0].isdigit() and int(fields[0]) in stale:
                    fields[6] = str(stale[int(fields[0])])
                lines.append(" ".join(fields))
            relation.write_text("\n".join(lines) + "\n", encoding="utf-8")
            self.assertEqual(verify_binding(orig, aug)["status"], "FAIL")
            relation.write_bytes(good)

            # Recreate the old position-based q10 in the graph, leaving the
            # correct relation intact. A metadata-only checker would pass it.
            nexts = [nxt for _, nxt, _ in model.latches]
            builder = AigBuilder(18, list(model.ands.values()))
            nexts[10] = builder.make_or_tree([builder.make_xor(nexts[a], nexts[b])
                                             for a, b in [(4, 2), (5, 3)]])
            gates = len(builder.ands)
            broken = bytearray(f"aig {17 + gates} 2 15 0 {gates} 1\n".encode())
            broken.extend("".join(f"{nxt} 0\n" for nxt in nexts).encode() + b"0\n")
            for i, (a, b) in enumerate(builder.ands, builder.first_and_var):
                write_leb128(2 * i - a, broken)
                write_leb128(a - b, broken)
            aug.write_bytes(broken)
            self.assertEqual(reset_step(parse_aiger(aug.read_bytes()), [0, 1])[9:11], [0, 1])
            result = verify_binding(orig, aug)
            self.assertEqual(result["status"], "FAIL", result)
            self.assertFalse(result["checks"]["observer_mirror_commutation"])
            self.assertTrue(all(ok for key, ok in result["checks"].items()
                                if key != "observer_mirror_commutation"))

    def test_mirror_cones_permute_both_pis_and_latches(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            orig, aug = work / "original.aag", work / "rel_aug.aag"
            orig.write_bytes(b"aag 6 2 2 0 2 1\n2\n4\n6 10\n8 12\n0\n10 7 2\n12 4 9\n")
            aug.write_bytes(b"aag 8 2 4 0 2 1\n2\n4\n6 14\n8 16\n10 14\n12 16\n0\n14 7 2\n16 4 9\n")
            relation = aug.with_suffix(".relation")
            rows = ("0 1 -1 -1 2 -1 a b\n1 0 -1 -1 3 -1 b a\n"
                    "2 3 -1 -1 -1 -1 q r\n3 2 -1 -1 -1 -1 r q\n")
            for pi, expected in (("# sym_pi 0 1\n# sym_pi 1 0\n", "PASS"),
                                 ("# sym_pi 0 0\n# sym_pi 1 1\n", "FAIL"),
                                 ("# sym_pi 0 1\n# sym_pi 1 1\n", "FAIL"),
                                 ("", "FAIL")):
                with self.subTest(pi=pi):
                    relation.write_text(pi + rows, encoding="utf-8")
                    result = verify_binding(orig, aug)
                    self.assertEqual(result["status"], expected, result)

    def test_unnamed_server_pis_follow_map_bit_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory) / "ct_sqrt_iter_miter"
            work.mkdir()
            orig, rel = work / "original.aig", work / "original.relation"
            aug, extended = work / "rel_aug.aig", work / "rel_aug.relation"
            orig.write_bytes(b"aig 12 8 4 0 0 1\n2\n4\n8\n6\n0\n")
            orig.with_suffix(".map").write_text(
                "input 0 0 x_1\ninput 1 1 x_1\ninput 2 1 x_2\ninput 3 0 x_2\n"
                "input 4 0 clock\ninput 5 0 reset\ninput 6 0 start\ninput 7 0 input_en\n",
                encoding="utf-8")
            rel.write_text("0 2 -1 -1 a[0] b[0]\n1 3 -1 -1 a[1] b[1]\n"
                           "2 0 -1 -1 b[0] a[0]\n3 1 -1 -1 b[1] a[1]\n", encoding="utf-8")
            stats = augment_aig(orig, rel, aug, extended)
            self.assertEqual(stats["n_accc"], 0)
            declarations = [line for line in extended.read_text().splitlines() if line.startswith("# sym_pi ")]
            self.assertEqual(declarations, [f"# sym_pi {i} {j}" for i, j in enumerate([3, 2, 1, 0, 4, 5, 6, 7])])
            result = verify_binding(orig, aug)
            self.assertEqual(result["status"], "PASS", result)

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
