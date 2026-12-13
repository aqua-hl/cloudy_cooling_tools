from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase

CIAOLOOP = Path(__file__).resolve().parents[1] / "CIAOLoop"


class TestSavedCoolingOutput(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "model.par").write_text(
            "outputFilePrefix = sample\ncloudyRunMode = 1\nexitOnCrash = 0\n"
            "saveCloudyOutputFiles = 0\ncoolingMapTmin = 12345.6\n"
            "coolingMapTmax = 12345.6\ncoolingMapTpoints = 1\nloop [hden] 0\n"
        )
        self.data = {"cooling": "1\t1.2346e4\t1e-30\t2e-30\n",
                     "physical": "1\t1.235e4\t1\t1\n",
                     "abundance": "#abund H\tHELI\n0.00\t-1.0\n",
                     "ionization": " Hydrogen  -30.000 -0.000\n"
                                   " Helium    -30.000-30.000 -0.000\n\n"}
        for key, text in self.data.items():
            self.write(key, text)

    def write(self, key, text):
        path = self.root / f"sample_run1.{key}"
        path.write_text(f"## {key} for T = 1.235e+04.\n" + text)

    def run_reprocess(self):
        return subprocess.run(["perl", str(CIAOLOOP), "-x", "model.par"], cwd=self.root,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, timeout=15)

    def test_corrupt_raw_does_not_replace_last_table(self):
        previous = self.root / "sample_run1.dat"
        first = self.run_reprocess()
        self.assertEqual(first.returncode, 0, first.stderr)
        good = previous.read_bytes()
        for name, contents in (("cooling", "#depth\tT\theating\tcooling\n"),
                               ("cooling", "1 12346 nan 1\n"), ("cooling", "1 12346 1 inf\n"),
                               ("cooling", "1 13000 1 1\n"), ("physical", "1 13000 1 1\n"),
                               ("physical", "1 12346 0 1\n"), ("physical", "1 12346 1 -1\n"),
                               ("abundance", "#abund H HELI\n"), ("abundance", "0 nan\n"),
                               ("abundance", "#abund H HELI\n0\n")):
            with self.subTest(name=name, contents=contents):
                self.write(name, contents)
                self.assertNotEqual(self.run_reprocess().returncode, 0)
                self.assertEqual(previous.read_bytes(), good)
                self.write(name, self.data[name])
