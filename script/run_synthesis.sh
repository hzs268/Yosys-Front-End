#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
project_root="$(cd -- "${script_dir}/.." && pwd)"

cd "${project_root}"
usage() {
  echo "Usage: bash script/run_synthesis.sh [--vt CONFIG] [--paths N]"
  echo "  --paths N   Maximum detailed paths per analysis (default: 1000)"
  echo "  --vt CONFIG rvt, lvt, slvt, rvt+lvt (default), rvt+lvt+slvt"
}
paths=1000
vt_args=()
while (($#)); do
  case "$1" in
    --help|-h) usage; exit 0 ;;
    --paths|--vt)
      if (($# < 2)); then usage >&2; exit 2; fi
      if [[ "$1" == --paths ]]; then paths="$2"; else vt_args=(--vt "$2"); fi
      shift 2 ;;
    --paths=*) paths="${1#*=}"; shift ;;
    --vt=*) vt_args=("$1"); shift ;;
    *) usage >&2; exit 2 ;;
  esac
done
if ! [[ "$paths" =~ ^[1-9][0-9]{0,9}$ ]] || ((paths > 2147483647)); then
  echo "ERROR: --paths requires a positive 32-bit integer" >&2
  exit 2
fi
if ! command -v sta >/dev/null; then
  echo "ERROR: OpenSTA (sta) not found. Add its bin directory to PATH." >&2
  exit 1
fi
if [[ ! -f rtl/rtl.lst ]]; then
  echo "ERROR: missing RTL file list: rtl/rtl.lst" >&2
  exit 1
fi
if [[ ! -f sdc/top_design.sdc ]]; then
  echo "ERROR: missing timing constraints: sdc/top_design.sdc" >&2
  exit 1
fi

run_stamp="$(date '+%Y_%m%d_%H%M%S')"
run_dir="syn/${run_stamp}"
if [[ -e "${run_dir}" ]]; then
  echo "ERROR: synthesis run directory already exists: ${run_dir}" >&2
  exit 1
fi

mkdir -p "${run_dir}/tmp" "${run_dir}/rpt" "${run_dir}/output"
cp sdc/top_design.sdc "${run_dir}/top_design.sdc"
export TMP="${project_root}/${run_dir}/tmp"
export TEMP="${TMP}"
python3 script/generate_rtl_script.py rtl/rtl.lst "${run_dir}/rtl_sources.ys"
python3 script/generate_abc_script.py "${run_dir}/top_design.sdc" "${run_dir}/abc_mapping.ys"
python3 script/generate_synth_script.py script/synth.ys "${run_dir}" "${run_dir}/synth.ys"

python3 script/merge_lib.py --run-dir "${run_dir}" "${vt_args[@]}"

yosys -l "${run_dir}/top_design_yosys.log" -s "${run_dir}/synth.ys"
# Keep a replayable timing script with the design and constraint snapshots.
{
  echo "set path_limit $paths"
  cat script/opensta.tcl
} > "$run_dir/opensta.tcl"
sta -no_init -no_splash -exit "$run_dir/opensta.tcl" 2>&1 | tee "$run_dir/top_design_opensta.log"
python3 script/summarize_qor.py "${run_dir}"

echo "Synthesis completed. Results are in ${project_root}/${run_dir}."
