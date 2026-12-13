from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "subtract_cooling_lite.pl"


class TestSubtractCooling(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.enriched = [(1, "-3", "0"), (2, "-3", "3"), (3, "0", "0")]
        self.metal_free = [(2, "0.0", "-3"), (7, "0", "0"), (5, "3.0", "-3")]

    def write_grid(self, name, maps, historical=False):
        directory = self.root / name
        directory.mkdir(exist_ok=True)
        enriched = name == "all"
        axes = "hden\tz" if enriched else "z\thden"
        rows = [f"#run\t{axes}", "# A comment\twith tabs"]
        for index, first, second in maps:
            rows.append(f"{index}\t{first}\t{second}")
            hden, z = (first, second) if enriched else (second, first)
            # Different weights by coordinate and temperature expose swapped MF maps and rows.
            base_mmw = 1 + (float(hden) + 3) * 0.01 + float(z) * 0.04
            temperatures = [100, 10000] if enriched else [10, 100, 1000, 10000]
            lines = []
            for t in temperatures:
                mmw = base_mmw + t / 1.e5 + (0.0005 if enriched else 0)
                lines.append(f"{t}\t200\t300\t{mmw}")
            base = directory / f"{name}_run{index}"
            base.with_suffix(".dat").write_text("\n".join(lines) + "\n")
            for field, total, portion in (("heating", "Htot", 2), ("cooling", "Ctot", 3)):
                if historical:
                    lines = ["# historical absolute rates"]
                else:
                    lines = [f"#depth cm\tTemp K\tHtot erg/cm3/s\tCtot erg/cm3/s\tAdve {total} erg/cm3/s\t{field[:4]} fracs"]
                for t in temperatures:
                    tokens = [1, t, 2, 3]
                    if historical:
                        tokens += ["H", portion * (0.6 if enriched else 1.)]
                        if enriched:
                            tokens += ["O", portion * 0.4]
                    else:
                        tokens += [0, "H", 0.6 if enriched else 1.]
                        if enriched:
                            tokens += ["O", 0.1, "O", 0.3]
                    lines.append("\t".join(map(str, tokens)))
                base.with_suffix("." + field).write_text("\n".join(lines) + "\n")
        (directory / f"{name}.run").write_text("\n".join(rows) + "\n")

    def subtract(self, output):
        return subprocess.run(
            ["perl", str(SCRIPT), "all/all.run", "mf/mf.run", f"{output}/{output}.run"],
            cwd=self.root, capture_output=True, text=True, timeout=10,
        )

    def test_fraction_conversion_and_map_matching(self):
        self.write_grid("all", self.enriched)
        self.write_grid("mf", self.metal_free)
        result = self.subtract("diff")
        self.assertEqual(result.returncode, 0, result.stderr)
        for index, _, _ in self.enriched:
            lines = (self.root / f"diff/diff_run{index}.dat").read_text().splitlines()
            values = [list(map(float, line.split())) for line in lines if not line.startswith("#")]
            self.assertEqual(values, [[100., 80., 120., .0005], [10000., 80., 120., .0005]])

        before = {p: p.read_bytes() for p in (self.root / "diff").iterdir()}
        self.write_grid("mf", self.metal_free[:1])
        result = self.subtract("diff")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("No metal-free match", result.stderr)
        self.assertEqual(before, {p: p.read_bytes() for p in (self.root / "diff").iterdir()})
        self.assertNotEqual(self.subtract("fresh").returncode, 0)
        self.assertFalse((self.root / "fresh/fresh.run").exists())

    def test_historical_absolute_rates(self):
        self.write_grid("all", self.enriched[:1], historical=True)
        self.write_grid("mf", self.metal_free[:1], historical=True)
        result = self.subtract("diff")
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = (self.root / "diff/diff_run1.dat").read_text().splitlines()
        self.assertEqual(list(map(float, lines[-1].split())), [10000., 80., 120., .0005])
