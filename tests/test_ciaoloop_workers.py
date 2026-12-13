from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase

CIAOLOOP = Path(__file__).resolve().parents[1] / "CIAOLoop"

# The fixture writes only the punch fields consumed by cooling map mode.
FAKE_CLOUDY = r"""#!/usr/bin/env python3
import re, sys, time
from pathlib import Path
model = sys.stdin.read()
t = float(re.search(r'^constant temperature ([.\d]+)', model, re.M)[1])
h = re.search(r'^hden ([-\d]+)', model, re.M)[1]
with open("calls", "a") as log:
    print(h, t, file=log)
if h == "-10":
    time.sleep(0.05)
if h == "-9" and Path("fail").exists():
    print("Cloudy exited OK")
    sys.exit(2)
outputs = {
    "physical conditions": f"1\t{t}\t{10**int(h)}\t{10**int(h)}\n",
    "cooling": f"1\t{t}\t1e-30\t2e-30\t0\n",
    "heating": f"1\t{t}\t1e-30\t2e-30\n",
    "abundance": "0.00\n",
    "ionization means": " Hydrogen  -30.000 -0.000\n\n",
}
for key, name in re.findall(r'punch last (.*?) file = "([^"]+)"', model):
    if h == "-9" and key == "physical conditions" and Path("missing").exists():
        continue
    Path(name).write_text(outputs[key])
print("Cloudy exited OK")
"""


class TestCoolingWorkers(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        solver = self.root / "cloudy"
        solver.write_text(FAKE_CLOUDY)
        solver.chmod(0o755)
        (self.root / "model.par").write_text(
            "cloudyExe = ./cloudy\ncloudyRunMode = 1\noutputFilePrefix = sample\n"
            "exitOnCrash = 1\nsaveCloudyOutputFiles = 0\ncoolingMapTmin = 10\n"
            "coolingMapTmax = 100\ncoolingMapTpoints = 2\nloop [hden] -10 -9 -8\n"
        )

    def run_driver(self, *flags, ok=True):
        result = subprocess.run(["perl", str(CIAOLOOP), *flags, "model.par"], cwd=self.root,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                universal_newlines=True, timeout=15)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        self.assertEqual(list(self.root.glob("*.mach")), [])

    def test_order_and_resume_partial_map(self):
        self.run_driver("-np", "2")
        manifest = (self.root / "sample.run").read_text()
        self.assertEqual([line for line in manifest.splitlines() if line[0].isdigit()],
                         ["1\t-10", "2\t-9", "3\t-8"])
        calls = self.root / "calls"
        first = calls.read_text()
        self.run_driver("-rx", "-np", "2")
        self.assertEqual(calls.read_text(), first)
        second = self.root / "sample_run2.dat"
        second.write_text(second.read_text().rsplit("\n", 2)[0] + "\n")
        self.run_driver("-r")
        self.assertEqual(calls.read_text()[len(first):], "-9 10.0\n-9 100.0\n")

    def test_failed_solver_and_failed_worker(self):
        for marker in ("fail", "missing"):
            with self.subTest(marker=marker):
                flag = self.root / marker
                flag.touch()
                self.run_driver("-np", "2", ok=False)
                flag.unlink()
                self.run_driver("-r", "-np", "2")
