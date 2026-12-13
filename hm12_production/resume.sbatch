#!/bin/bash
#SBATCH --job-name=hm12-c25
#SBATCH --partition=all
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=64
#SBATCH --mem=128G
#SBATCH --time=10-00:00:00
#SBATCH --dependency=singleton
#SBATCH --output=hm12-%j.log
#SBATCH --open-mode=append

# Submit from hm12_production with the existing output root as the only argument.
set -euo pipefail
: "${SLURM_JOB_ID:?Submit this script with sbatch}"
cd "${SLURM_SUBMIT_DIR:?Missing Slurm submission directory}"
out=${1:?Usage: sbatch resume.sbatch /path/to/output-root}
case_dir="$out/production/hm_2012"
if [[ ! -f run.py || ! -s "$case_dir/hm_2012.run" || ! -x "$case_dir/cloudy.exe" ]]; then
    echo "Submit from hm12_production. Check the existing hm_2012.run and cloudy.exe in $case_dir." >&2
    exit 1
fi

# One local CIAOLoop worker per CPU. Reuse the executable from the first run.
export OMP_NUM_THREADS=1
echo "Job $SLURM_JOB_ID on $(hostname), $SLURM_CPUS_PER_TASK workers, output root $out"

# Leave five minutes to finish active temperatures before the allocation ends.
if [[ ${SLURM_JOB_END_TIME:-} =~ ^[0-9]+$ ]] && (( SLURM_JOB_END_TIME > 300 )); then
    export CIAOLOOP_STOP_AT=$((SLURM_JOB_END_TIME - 300))
fi
exec python3 -u run.py all --resume-temperatures --jobs "$SLURM_CPUS_PER_TASK" \
    --out "$out" --exe "$case_dir/cloudy.exe"
