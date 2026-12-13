# HM12 production grids for CIAOLoop

The eight parameter files are ready for full production. The launcher runs the enriched and metal-free maps, checks their coordinates and calls [subtract_cooling_lite.pl](subtract_cooling_lite.pl) for each pair. It uses the [25 HM12 spectra](HM12_UVB) and [metal-free abundances](metal_free.dat) already in the repository.

## Build Cloudy C25.00 on the cluster

The clone includes a [project-specific patch](cloudy/c25.00-hm12.patch) for [Cloudy C25.00](https://data.nublado.org/cloudy_releases/c25/) and the [Cloudy license](cloudy/license.txt). The patch saves weak heating and cooling fractions in scientific notation and recomputes radiative recombination cooling after a fixed-temperature iteration resets the coefficients. It keeps Cloudy's discrete calculation for abundant species. The archive and executable stay outside Git.

If you cloned the [already patched Cloudy branch](https://github.com/aqua-hl/cloudy_cooling_tools/tree/cloudy-c25-hm12), follow its build instructions and skip directly to [running the tests](#run-on-a-compute-node). Keep the CIAOLoop checkout on `hm12-production`.

The archive instructions below assume the `hm12-production` branch is checked out in `~/cloudy_cooling_tools`. If you already extracted a fresh C25.00 release into `~/cloudy-hm12`, skip the download and extraction. The checksum below comes from the archive used in our tests.

```sh
cd "$HOME"
wget -nc https://data.nublado.org/cloudy_releases/c25/c25.00.tar.gz
echo '12a4fac7a29f888f56b37885df0067c92eae47a53c78060743e3c92140add5f3  c25.00.tar.gz' | sha256sum -c - &&
    mkdir cloudy-hm12 &&
    tar -xzf c25.00.tar.gz -C cloudy-hm12
```

On an allocated node with a C++17 compiler, GNU Make, Perl and GNU patch, apply the patch once to the unmodified source. The dry run checks all three files before editing them. `NATIVE=` disables the Makefile's CPU-specific tuning for clusters with different processor models.

```sh
HM12_PATCH="$HOME/cloudy_cooling_tools/hm12_production/cloudy/c25.00-hm12.patch"
cd "$HOME/cloudy-hm12/c25.00/source" &&
    patch --dry-run -p1 < "$HM12_PATCH" &&
    patch -p1 < "$HM12_PATCH" &&
    make -j"${SLURM_CPUS_PER_TASK:-1}" NATIVE= EXTRA=-DUSE_DENORM
```

On x86-64 with GCC, `-DUSE_DENORM` keeps very small recombination rates positive. The 10 K no-UVB model with `eden -30` can otherwise fail the `Heavy.xLyaHeavy` assertion in `ion_recomb.cpp`. If the source is already patched and compiled, run `make -W cpu.cpp NATIVE= EXTRA=-DUSE_DENORM` in the source directory to force the relevant file to rebuild. Leave `eden -30` in the no-UVB inputs.

Keep the extracted directory tree in place so Cloudy can find its data. Check the test log for `denormalized float: T` and `Cloudy exited OK`. Then run the HM12 smoke test below in a fresh output directory to check the physics and the saved fractions.

```sh
export CLOUDY_EXE="$HOME/cloudy-hm12/c25.00/source/cloudy.exe"
printf 'test\n' | "$CLOUDY_EXE" > "$HOME/cloudy-hm12/cloudy-test.log" 2>&1
tail -n 5 "$HOME/cloudy-hm12/cloudy-test.log"
```

## Run on a compute node

Use a normal Git clone with its relative symbolic links intact. From this directory, point `CLOUDY_EXE` at your separately installed Cloudy executable. Perl and Python 3.8+ with the standard library are sufficient. Choose a scratch filesystem with room for the raw Cloudy saves.

```sh
cd "$HOME/cloudy_cooling_tools/hm12_production"
export CLOUDY_EXE="$HOME/cloudy-hm12/c25.00/source/cloudy.exe"
export HM12_OUT=/path/to/cluster/scratch/hm12
python3 run.py all --smoke --out "$HM12_OUT"
```

The smoke test uses temporary parameter settings in a separate `smoke/` directory. It runs both gas compositions at 10 and 10,000 K with log₁₀ n_H = −3, at z = 0 for the illuminated cases. It checks shielded stopping depths, weak cooling fractions and warm H/He recombination in the unshielded metal-free case. It also runs the metal extraction.

Use the same environment for the full grids. Without `--smoke` the launcher always reads the full production settings.

```sh
python3 run.py all --out "$HM12_OUT"
```

The launcher uses `SLURM_CPUS_PER_TASK` local workers if set, otherwise one. Pass `--jobs N` to use N allocated CPUs on one node. To run the four pairs as independent jobs, replace `all` with one of the case names below. Each can use the same output root. Only one job should write to a given case directory at a time.

| Case | Enriched | Metal-free | Maps per gas |
| --- | --- | --- | ---: |
| `hm_2012` | [hm_2012.par](hm_2012.par) | [hm_2012_mf.par](hm_2012_mf.par) | 725 |
| `hm_2012_sh` | [hm_2012_sh.par](hm_2012_sh.par) | [hm_2012_sh_mf.par](hm_2012_sh_mf.par) | 725 |
| `noUVB` | [noUVB.par](noUVB.par) | [noUVB_mf.par](noUVB_mf.par) | 29 |
| `noUVB_shielded` | [noUVB_shielded.par](noUVB_shielded.par) | [noUVB_shielded_mf.par](noUVB_shielded_mf.par) | 29 |

Each map has 161 logarithmically spaced temperatures from 10 to 10⁹ K. There are 29 hydrogen densities, log₁₀(n_H / cm⁻³) from −10 to 4 in steps of 0.5. Each illuminated grid uses all 25 repository redshifts from 0 to 14.849. Each separate no-UVB grid uses coronal equilibrium and `eden -30` at every density and temperature. The four pairs together request **485,576 Cloudy calculations**.

## Files and restarts

Each case has its own working directory under `$HM12_OUT/production/`. For example, `hm_2012_sh/` contains `hm_2012_sh.run`, `hm_2012_sh_mf.run`, `metals.run` and the corresponding `*_runN.dat` files. All prefixes are local. There is no `outputDir` or machine-specific executable setting in the parameter files. The launcher links the selected executable as `./cloudy.exe` inside each working directory. Keep the raw `.cooling` and `.heating` files for subtraction.

### Continuing an interrupted run

The `.run` file lists complete maps in order. It can have zero data lines even after many successful Cloudy calculations. For example, count saved temperatures in the first enriched grid with

```sh
awk '/^[0-9]/ {n++} END {print n+0, "saved rows in", ARGC-1, "maps"}' \
    "$HM12_OUT"/production/hm_2012/hm_2012_run[0-9]*.dat
```

Once the original workers have stopped, keep the same output root, executable and model inputs. Back up the interrupted case before the first recovery. From `hm12_production`, use the following command with the number of CPUs allocated on this node.

```sh
python3 -u run.py all --jobs 8 --out "$HM12_OUT" --resume-temperatures
```

Use `--resume-temperatures` on each restart. Plain `-r` restarts incomplete maps from the first temperature. The new option selects CIAOLoop `-rt`. It checks the saved executable hash, parameter files and grid, then validates the temperature rows, model inputs and raw output blocks for maps missing from the ordered list. It prints the number of saved rows before launching workers. Each partial map continues at its next temperature. Completed maps waiting for an earlier map to finish are also reused. Files ending in `.temp` belong to the interrupted calculation and are regenerated.

If validation fails, keep the existing files and inspect the named file before retrying. A disconnect during an append can leave a partial line or an extra raw block. The restart stops before changing the affected grid. Use a new output root when changing inputs, spectra or solver. Review Cloudy cautions and convergence diagnostics before using the results.

### Resuming under Slurm

Run [resume.sbatch](resume.sbatch) from this directory to continue an existing `all` production job. The script uses the executable linked in `production/hm_2012`. The checkout, executable, Cloudy data and output root must be visible on the compute node. The defaults request one task on one node with 64 CPUs, 128 GB of memory and ten days on the `all` partition. You can override these settings with `sbatch` options. CIAOLoop starts one worker per allocated CPU.

```sh
sbatch --test-only resume.sbatch "$HM12_OUT"
sbatch resume.sbatch "$HM12_OUT"
squeue -u "$USER" -n hm12-c25
```

The first command estimates a start time. The second submits the job. Once the job starts, its log is `hm12-<job ID>.log` in the submission directory. Slurm serializes submissions from the same user with this job name. Keep any interactive writers stopped.

When Slurm supplies `SLURM_JOB_END_TIME`, the launcher stops starting new temperatures five minutes before the deadline. Active models can finish and save their rows during that period. A planned pause prints `Paused` in the log and exits with status 75, which Slurm can report as a failed job. Submit the same script again after the job ends to continue. A model that outlasts the five minutes can still hit the time limit. The script never resubmits automatically.

For a direct Perl run from this directory, link your executable as `cloudy.exe` first. For example, the following runs one full pair and writes into the current directory. Use a distinct metal output prefix for each pair.

```sh
ln -s "$CLOUDY_EXE" cloudy.exe
perl CIAOLoop -r -np 8 hm_2012.par
perl CIAOLoop -r -np 8 hm_2012_mf.par
perl subtract_cooling_lite.pl hm_2012.run hm_2012_mf.run hm_2012_metals.run
```

## Model conventions

- Optically thin runs use zone 1. Shielded runs use the final zone at the local Jeans length capped at 100 pc. The 9.99 K stopping threshold lets cold models reach the outer radius.
- The no-UVB electron contribution is 10⁻³⁰ cm⁻³. The illuminated models have no added electrons. All files use `set WeakHeatCool -20`.
- Use a Cloudy build that retains weak process fractions and H/He recombination cooling across constant-temperature iterations. Stock C25.00 can lose both. The parameter files alone cannot fix those solver and output issues. Cloudy is installed separately.
- The metal extractor matches map coordinates and temperatures, reads the last zone per temperature and uses positive components unique to the enriched gas with the original exclusions. Heating and cooling are normalized by n_H². The extracted rates are at 0.001 solar. Multiply the extracted metal rates by 1,000 during conversion to the Grackle solar convention. This step produces ASCII maps. HDF5 assembly is separate.

To check the production coordinates without a Cloudy installation, run `python3 -B -m unittest discover -s tests -v` at the repository root.
