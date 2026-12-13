"""Exercise the complete production coordinates without launching Cloudy."""
import hashlib
import itertools
import os
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]
PROD = ROOT / "hm12_production"


class TestProduction(TestCase):
    def test_batch_resume_respects_slurm_cutoff(self):
        with TemporaryDirectory() as temp:
            out = Path(temp)
            case = out / "production" / "hm_2012"
            case.mkdir(parents=True)
            solver = case / "cloudy.exe"
            solver.write_text("#!/bin/sh\ntouch called\nexit 1\n")
            solver.chmod(0o755)
            (case / "cloudy.sha256").write_text(hashlib.sha256(solver.read_bytes()).hexdigest() + "\n")
            for name in ("HM12_UVB", "metal_free.dat"):
                (case / name).symlink_to(PROD / name)
            par = (PROD / "hm_2012.par").read_text()
            (case / "hm_2012.par").write_text(par)
            (case / "coords.par").write_text(par.replace("test = 0", "test = 1"))
            subprocess.run(["perl", PROD / "CIAOLoop", "coords.par"], cwd=case,
                           stdout=subprocess.PIPE, check=True, timeout=15)
            manifest = case / "hm_2012.run"
            manifest.write_text("".join(s for s in manifest.read_text().splitlines(True)
                                        if s.startswith("#")))
            env = dict(os.environ, SLURM_SUBMIT_DIR=str(PROD), SLURM_JOB_ID="test",
                       SLURM_CPUS_PER_TASK="2", SLURM_JOB_END_TIME=str(int(time.time()) + 60))
            result = subprocess.run(["bash", PROD / "resume.sbatch", out], cwd=out, env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, timeout=20)
            self.assertEqual(result.returncode, 75, result.stdout)
            self.assertIn("Paused hm_2012", result.stdout)
            self.assertFalse((case / "called").exists())
            self.assertFalse((case / "hm_2012_mf.run").exists())

    def test_full_grids(self):
        for name in ("hm_2012", "hm_2012_sh", "noUVB", "noUVB_shielded"):
            with self.subTest(case=name), TemporaryDirectory() as temp:
                work = Path(temp)
                for f in ("metal_free.dat", "HM12_UVB"):
                    (work / f).symlink_to(PROD / f)
                illuminated = name.startswith("hm_")
                shielded = "_sh" in name
                redshifts = sorted((p.stem[2:] for p in (work / "HM12_UVB").glob("z_*.out")),
                                   key=float)
                self.assertEqual(len(redshifts), 25)
                densities = [f"{-10 + i * 0.5:g}" for i in range(29)]
                coords = (itertools.product(densities, redshifts) if illuminated
                          else ((d,) for d in densities))
                expected = [str(i) + "\t" + "\t".join(row) for i, row in enumerate(coords, 1)]
                for prefix in (name, name + "_mf"):
                    par = (PROD / (prefix + ".par")).read_text()
                    self.assertNotRegex(par, r"(?m)^\s*(outputDir|cloudyExe)\s*=")
                    self.assertIn("test = 0\n", par)
                    self.assertIn("saveCloudyOutputFiles = 1", par)
                    self.assertIn("command set WeakHeatCool -20", par)
                    self.assertEqual("command eden -30" in par, not illuminated)
                    self.assertEqual("command coronal equilibrium" in par, not illuminated)
                    self.assertEqual("file metal_free.dat" in par, prefix.endswith("_mf"))
                    self.assertEqual("command metals -3 log" in par, prefix == name)
                    self.assertIn(f"coolingMapUseJeansLength = {int(shielded)}", par)
                    self.assertEqual("command stop zone 1" in par, not shielded)
                    self.assertEqual("command stop temperature 9.99 linear" in par, shielded)
                    (work / "grid.par").write_text(par.replace("test = 0", "test = 1"))
                    subprocess.run(["perl", str(PROD / "CIAOLoop"), "grid.par"], cwd=work,
                                   stdout=subprocess.PIPE, check=True, timeout=20)
                    lines = (work / (prefix + ".run")).read_text().splitlines()
                    self.assertEqual([s for s in lines if s and not s.startswith("#")], expected)
                    temps = next(s for s in lines if s.startswith("# Cooling map temperatures:"))
                    self.assertEqual(temps.split(":")[1].split(),
                                     [f"{10**(1 + k/20):.6e}" for k in range(161)])
