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
        return result

    def interrupt_first_map(self):
        # Fail on the second temperature of run 1. Runs 2 and 3 finish,
        # but cannot enter the ordered manifest until run 1 finishes.
        par = self.root / "model.par"
        par.write_text(par.read_text().replace("saveCloudyOutputFiles = 0",
                                                "saveCloudyOutputFiles = 1"))
        (self.root / "cloudy").write_text(FAKE_CLOUDY.replace(
            'h == "-9" and Path("fail")', 'h == "-10" and t > 10 and Path("fail")'))
        failure = self.root / "fail"
        failure.touch()
        self.run_driver("-r", "-np", "3", ok=False)
        failure.unlink()
        self.assertFalse(any(row[0].isdigit() for row in
                             (self.root / "sample.run").read_text().splitlines()))

    def test_resume_temperatures_after_parallel_interruption(self):
        self.interrupt_first_map()
        calls = self.root / "calls"
        before = calls.read_text()
        prefix = {p: p.read_bytes() for p in self.root.glob("sample_run*.*")
                  if p.suffix != ".temp"}
        result = self.run_driver("-rt", "-np", "3")
        self.assertIn("reusing 5 saved temperatures across 3 maps", result.stdout)
        self.assertEqual(calls.read_text(), before + "-10 100.0\n")
        for path, old in prefix.items():
            self.assertTrue(path.read_bytes().startswith(old), path)
            if path.suffix != ".dat":
                self.assertEqual(path.read_bytes().count(b" for T = "), 2, path)
        rows = (self.root / "sample.run").read_text().splitlines()
        self.assertEqual([r for r in rows if r[0].isdigit()], ["1\t-10", "2\t-9", "3\t-8"])
        self.run_driver("-rt", "-np", "2")
        self.assertEqual(calls.read_text(), before + "-10 100.0\n")

    def test_invalid_saved_files_stop_before_any_worker_or_manifest_write(self):
        self.interrupt_first_map()
        for ext, old, new in (("dat", b"1.000000e+01", b"1.000000e+02"),
                              ("dat", b"# hden -8", b"# hden -9"),
                              ("cloudyIn", b"hden -8", b"hden -9"),
                              ("cloudyOut", b"Cloudy exited OK", b"Cloudy crashed"),
                              ("cooling", b"1.000e+02.", b"1.000e+01."),
                              ("heating", b"1.000e+02.", b"1.000e+02.\n## Heating punch for T = 1.000e+02.")):
            with self.subTest(ext=ext, old=old):
                path = self.root / ("sample_run3." + ext)
                original = path.read_bytes()
                self.assertIn(old, original)
                path.write_bytes(original.replace(old, new))
                before = {p: p.read_bytes() for p in self.root.iterdir()}
                result = self.run_driver("-rt", "-np", "3", ok=False)
                self.assertIn(path.name, result.stderr)
                self.assertEqual({p: p.read_bytes() for p in self.root.iterdir()}, before)
                path.write_bytes(original)

    def test_resume_temperatures_accepts_new_maps_and_header_only_map(self):
        par = self.root / "model.par"
        par.write_text(par.read_text().replace("saveCloudyOutputFiles = 0",
                                                "saveCloudyOutputFiles = 1"))
        failure = self.root / "fail"
        failure.touch()
        self.run_driver("-rt", ok=False)
        failure.unlink()
        result = self.run_driver("-rt")
        self.assertIn("sample_run2: verified 0/2 temperatures", result.stdout)
        self.assertEqual((self.root / "calls").read_text().splitlines(),
                         ["-10 10.0", "-10 100.0", "-9 10.0", "-9 10.0",
                          "-9 100.0", "-8 10.0", "-8 100.0"])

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
