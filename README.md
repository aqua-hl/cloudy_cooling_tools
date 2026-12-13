# Cloudy C25.00 with HM12 changes

This branch contains the full [Cloudy C25.00 release](https://data.nublado.org/cloudy_releases/c25/) by Gary J. Ferland and collaborators, with project-specific changes for the HM12 cooling tables. The first commit preserves the release files. The next commit applies the [HM12 patch](https://github.com/aqua-hl/cloudy_cooling_tools/blob/hm12-production/hm12_production/cloudy/c25.00-hm12.patch) and adds these instructions. The [software license](license.txt) and [documentation license](license_doc.txt) are included.

The patch saves small heating and cooling fractions in scientific notation and recomputes radiative recombination cooling when fixed-temperature iterations reset the stored coefficients. It keeps Cloudy's discrete recombination calculation for abundant species. **The patch is already applied.** Skip the download, extraction and patch steps in the CIAOLoop instructions.

## Build and check the cluster copy

Keep your CIAOLoop checkout on `hm12-production`. Clone this branch into a separate, empty directory on a shared filesystem with several GB free. Leave the source and data directories together.

```sh
git clone --depth 1 --single-branch --branch cloudy-c25-hm12 \
    https://github.com/aqua-hl/cloudy_cooling_tools.git "$HOME/cloudy-hm12/c25.00"
```

On an allocated node with GNU Make, Perl and a C++17 compiler, build Cloudy from the clone. The worker count defaults to one outside a Slurm allocation. `NATIVE=` disables CPU-specific tuning, and `REVISION=` selects the C25.00 release version logic used by the archive. Record the Git commit alongside the simulation outputs to identify this modified build.

```sh
cd "$HOME/cloudy-hm12/c25.00/source"
git rev-parse HEAD
make -j"${SLURM_CPUS_PER_TASK:-1}" NATIVE= REVISION=
```

After compilation succeeds, run Cloudy's built-in test. The end of the log should say `Cloudy exited OK`.

```sh
export CLOUDY_EXE="$HOME/cloudy-hm12/c25.00/source/cloudy.exe"
printf 'test\n' | "$CLOUDY_EXE" > "$HOME/cloudy-hm12/cloudy-test.log" 2>&1
tail -n 5 "$HOME/cloudy-hm12/cloudy-test.log"
```

In the same shell, check the four CIAOLoop pairs with Python 3.8+ before production. Use a fresh output directory when changing Cloudy builds.

```sh
cd "$HOME/cloudy_cooling_tools/hm12_production"
python3 run.py all --smoke --out "$HOME/cloudy-hm12/check"
```

See the [HM12 production instructions](https://github.com/aqua-hl/cloudy_cooling_tools/blob/hm12-production/hm12_production/README.md#run-on-a-compute-node) for the full runs. Export `CLOUDY_EXE` again in each new job.

## Original release notes


# Cloudy

Cloudy is an _ab initio_ spectral synthesis code designed to model a wide range
of interstellar "clouds", from H II regions and planetary nebulae, to Active
Galactic Nuclei, and the hot intracluster medium that permeates galaxy clusters.

Cloudy has been in continuous development since 1978, led by Gary Ferland, and
in close collaboration with a number of scientists -- see the
[list of contributors](others.txt).


# Version

The current version of Cloudy is C25, released in 2025.
A summary of what is new is available
[here](https://gitlab.nublado.org/cloudy/cloudy/-/wikis/NewC25).

If you used Cloudy in your research, please cite our most recent
[release paper](https://ui.adsabs.harvard.edu/abs/2025arXiv250801102G)

## Brief History

Cloudy recently migrated to a pure git version control system from a
subversion (SVN) system (with limited support for git).
Cloudy had been on a SVN repository for about 15 years, which is still 
maintained as a read-only reference at
[https://trac.nublado.org](https://trac.nublado.org).

The migration was done on 2020 Dec 2 at r14364.
Only the trunk and a few actively maintained branches were migrated.

Previous releases of Cloudy are still available on the SVN site,
as well as tarballs on our
[release folder](https://data.nublado.org/cloudy_releases).


# Directory structure

There are seven directories below this one containing the:
1. atomic, molecular, grains data, as well as SEDs (```data/```);
1. documentation (```docs/```);
1. doxygen setup files (```doxygen/```);
1. a unit test library (```library/```);
1. some helpful scripts (```scripts/```);
1. the source (```source/```);
1. and test suite (```tsuite/```).
The test suite directory, tsuite, has a number of directories below it,
each exercising different aspects of Cloudy.

These directories contain all files needed to build and execute Cloudy.
Each directory has a readme file giving more information on its contents.
It is important to maintain this directory structure when the download is
opened on your computer.


# Building Cloudy

Instructions for building the code on various platforms are available on
[the wiki](https://gitlab.nublado.org/cloudy/cloudy/-/wikis/CompileCode).
Makefiles are provided for most popular compilers (see ```source/sys_*```).


# Documentation

The ```docs``` directory contains Hazy, Cloudy's documentation.


# API

Cloudy's API is described with [Doxygen](https://doxygen.nl).
A precompiled version is available
[online](https://data.nublado.org/doxygen/c22.00).

If you wish to produce a local instance, please follow the instructions in
the ```doxygen/``` directory.


# Contact us

See the project's [website](https://nublado.org) for new versions, bug fixes,
etc.

If you have any questions, please post them on the
[Cloudy user group](https://cloudyastrophysics.groups.io/g/Main/topics).
