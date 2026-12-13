from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase

CIAOLOOP = Path(__file__).resolve().parents[1] / "CIAOLoop"


class TestIonFractionRounding(TestCase):
    def run_map(self, neutral_log):
        # The H and He neutral log fractions can both round to -0.000.
        # These archive sections exercise the real CIAOLoop -x path.
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "map.par").write_text(
                "outputFilePrefix = sample\ncloudyRunMode = 1\nsaveCloudyOutputFiles = 0\n"
                "exitOnCrash = 1\ncoolingMapTmin = 1000\ncoolingMapTmax = 1000\n"
                "coolingMapTpoints = 1\nloop [hden] 0\n"
            )
            sections = {
                "physical": "1\t1000\t1\t0.001\n",
                "cooling": "1\t1000\t2\t3\t0\n",
                "abundance": "0.00\t-1.00\n",
                "ionization": (
                    "#Mean ionization distribution\n\n"
                    + f"{' Hydrogen':11s}{neutral_log:7.3f}{-2.985:7.3f}\n"
                    + f"{' Helium':11s}{-0.0:7.3f}{-3.250:7.3f}{-8.515:7.3f}\n\n"
                ),
            }
            for suffix, data in sections.items():
                (root / f"sample_run1.{suffix}").write_text(f"## {suffix} for T = 1.000e+03.\n" + data)
            result = subprocess.run(
                ["perl", str(CIAOLOOP), "-x", "map.par"], cwd=root, check=True,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
            )
            row = (root / "sample_run1.dat").read_text().splitlines()[-1].split()
            return float(row[3]), result.stderr

    def test_mmw_with_rounding_or_incomplete_populations(self):
        hplus = 10**-2.985
        heplus = 10**-3.250
        heplusplus = 10**-8.515
        mass = 1.00794 + 0.1 * 4.002602
        helium_particles = 0.1 * (1 + heplus + 2 * heplusplus)
        mu, diagnostics = self.run_map(-0.0)
        self.assertNotIn("retaining printed values", diagnostics)
        self.assertAlmostEqual(mu, mass / (1 + hplus + helium_particles), places=6)
        mu, diagnostics = self.run_map(-0.301)
        self.assertIn("retaining printed values", diagnostics)
        self.assertAlmostEqual(mu, mass / (10**-0.301 + 2 * hplus + helium_particles), places=6)
