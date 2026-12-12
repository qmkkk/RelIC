"""Verify that explicitly requested discovery does not silently disappear."""

from pathlib import Path
import subprocess, tempfile, shutil, sys, os, unittest

root = Path(__file__).resolve().parents[1]


class DependencyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)
        shutil.copyfile(
            root / "tools/augment_aig_rel.py", self.d / "augment_aig_rel.py"
        )
        (self.d / "m.aig").write_bytes(b"aig 10 2 8 0 0 1\n2\n4\n4\n2\n2\n4\n2\n4\n0\n")
        fixture = (
            (root / "tests/test_accc_soundness.py")
            .read_text()
            .split('rel.write_text("""')[1]
            .split('"""')[0]
        )
        (self.d / "m.relation").write_text(fixture)

    def run_cli(self, *flags):
        return subprocess.run(
            [
                sys.executable,
                "-B",
                "augment_aig_rel.py",
                *flags,
                "m.aig",
                "m.relation",
                "e.aig",
                "e.relation",
            ],
            env={**os.environ, "PYTHONPATH": "", "PYTHONNOUSERSITE": "1"},
            cwd=self.d,
            capture_output=True,
            text=True,
            timeout=15,
        )

    def test_missing_module(self):
        r = self.run_cli("--discover-signed")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Signed observer discovery failed", r.stderr)
        self.assertFalse((self.d / "e.aig").exists())

    def test_invalid_sampler(self):
        (self.d / "discover_signed_rel.py").write_text(
            "def discover_signed_relations(*args):raise ValueError('no samples')\n"
        )
        r = self.run_cli("--discover-signed")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no samples", r.stderr)
        self.assertFalse((self.d / "e.aig").exists())

    def test_explicit_opt_out(self):
        self.assertEqual(self.run_cli().returncode, 0)
        self.assertTrue((self.d / "e.aig").exists())

    def test_missing_z3(self):
        shutil.copyfile(
            root / "tools/discover_signed_rel.py", self.d / "discover_signed_rel.py"
        )
        code = """from discover_signed_rel import sample_valid_traces
sample_valid_traces({'I':1,'L':0,'ands':[],'latches':[]},[(0,2)],n_cycles=1)
"""
        r = subprocess.run(
            [sys.executable, "-B", "-c", code],
            env={**os.environ, "PATH": "", "PYTHONPATH": ""},
            cwd=self.d,
            timeout=15,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Z3 is required", r.stderr)


if __name__ == "__main__":
    unittest.main()
