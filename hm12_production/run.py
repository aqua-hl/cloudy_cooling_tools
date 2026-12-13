#!/usr/bin/env python3
"""Run one or all HM12 pairs in isolated directories on one compute node."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess

HERE = Path(__file__).resolve().parent
PAIRS = ("hm_2012", "hm_2012_sh", "noUVB", "noUVB_shielded")


def parameter_text(prefix, smoke):
    text = (HERE / (prefix + ".par")).read_text()
    if smoke:
        # Keep the gas physics, but run just 10 and 10,000 K at one density.
        for key, value in (("coolingMapTmax", "1e4"), ("coolingMapTpoints", "2"),
                           ("loop [hden]", "-3"), ('loop [init "HM12_UVB/z_*.out"]', "0.0000e+00")):
            text = re.sub("^" + re.escape(key) + r"( = | ).+$",
                          lambda m: key + m[1] + value, text, flags=re.M)
    return text


def preserve(path, content):
    if path.exists():
        if path.read_text() != content:
            raise SystemExit(f"{path} differs from the previous run. Use a fresh --out directory.")
    else:
        with path.open("x") as stream:
            stream.write(content)


def link(dest, target):
    if dest.is_symlink() or dest.exists():
        if dest.resolve() != target.resolve():
            raise SystemExit(f"Unexpected file or link at {dest}. Use a fresh --out directory.")
    else:
        dest.symlink_to(target)


def check_smoke(path, prefix):
    # C25 can exit successfully after just one cold zone. Check the final
    # stop reason in each smoke model and the warm hydrogen coolant.
    if "_sh" in prefix:
        log = (path / (prefix + "_run1.cloudyOut")).read_text()
        ends = log.split("Cloudy ends:")[:-1]
        if len(ends) != 2 or any("outer radius reached." not in
                                 part.split("Calculation stopped because ")[-1] for part in ends):
            raise SystemExit(f"{prefix} did not reach the requested depth. Inspect {path}.")
    if prefix == "hm_2012_mf":
        row = (path / (prefix + "_run1.cooling")).read_text().splitlines()[-1]
        fractions = [float(v) for v in row.split("\t")[6::2]]
        if "ISrcolH H" not in row or "ISrcolH He" not in row:
            raise SystemExit("Missing warm H/He recombination cooling. Check the Cloudy build.")
        if not any(0 < v < 1.e-8 for v in fractions):
            raise SystemExit("Weak cooling fractions unresolved. Check Cloudy output precision.")


def run_pair(case, args, exe):
    path = args.out.resolve() / ("smoke" if args.smoke else "production") / case
    path.mkdir(parents=True, exist_ok=True)
    print(f"Running {case} in {path}", flush=True)
    prefixes = (case, case + "_mf")
    if args.resume_temperatures:
        for prefix in prefixes:
            if (path / (prefix + ".run")).exists() or any(path.glob(prefix + "_run*.dat")):
                for name in ("cloudy.sha256", prefix + ".par"):
                    if not (path / name).is_file():
                        raise SystemExit(f"Cannot verify previous run without {path / name}")
    link(path / "cloudy.exe", exe)
    link(path / "metal_free.dat", HERE / "metal_free.dat")
    if case.startswith("hm_"):
        link(path / "HM12_UVB", HERE / "HM12_UVB")
    preserve(path / "cloudy.sha256", hashlib.sha256(exe.read_bytes()).hexdigest() + "\n")
    for prefix in prefixes:
        preserve(path / (prefix + ".par"), parameter_text(prefix, args.smoke))
    expected = 1 if args.smoke else (725 if case.startswith("hm_") else 29)
    first_rows = None
    for prefix in prefixes:
        restart = "-rt" if args.resume_temperatures else "-r"
        result = subprocess.run(["perl", str(HERE / "CIAOLoop"), restart, "-np",
                                 str(args.jobs), prefix + ".par"], cwd=path)
        if result.returncode == 75 and args.resume_temperatures and "CIAOLOOP_STOP_AT" in os.environ:
            print(f"Paused {prefix} before the time limit. Resubmit with the same output root.",
                  flush=True)
            raise SystemExit(75)
        result.check_returncode()
        rows = [s for s in (path / (prefix + ".run")).read_text().splitlines()
                if s.strip() and not s.startswith("#")]
        if len(rows) != expected or (first_rows is not None and rows != first_rows):
            raise SystemExit(f"Incomplete or mismatched maps in {path}")
        first_rows = rows
        if args.smoke:
            check_smoke(path, prefix)
    subprocess.run(["perl", str(HERE / "subtract_cooling_lite.pl"),
                    case + ".run", case + "_mf.run", "metals.run"], cwd=path, check=True)
    print(f"Completed {expected} paired maps in {path}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=(*PAIRS, "all"))
    parser.add_argument("--exe", type=Path, default=os.environ.get("CLOUDY_EXE", HERE / "cloudy.exe"),
                        help="corrected Cloudy 25.00 executable (or set CLOUDY_EXE)")
    parser.add_argument("--out", type=Path, default=HERE / "runs", help="parent of run directories")
    parser.add_argument("--jobs", type=int, default=int(os.environ.get("SLURM_CPUS_PER_TASK", "1")),
                        help="local CIAOLoop workers (default SLURM_CPUS_PER_TASK or 1)")
    parser.add_argument("--smoke", action="store_true", help="run a small, separate grid")
    parser.add_argument("--resume-temperatures", action="store_true",
                        help="validate saved rows and continue each partial map at its next temperature")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    exe = args.exe.expanduser().resolve()
    if not exe.is_file() or not os.access(exe, os.X_OK):
        parser.error(f"Cannot execute {exe}. Set CLOUDY_EXE or pass --exe.")
    for case in PAIRS if args.case == "all" else (args.case,):
        run_pair(case, args, exe)


if __name__ == "__main__":
    main()
