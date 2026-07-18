#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
project_root="$(cd -- "${script_dir}/.." && pwd)"

cd "${project_root}"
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
python3 script/generate_abc_script.py sdc/top_design.sdc "${run_dir}/abc_mapping.ys"
python3 script/generate_synth_script.py script/synth.ys "${run_dir}" "${run_dir}/synth.ys"

merged_lib="syn/asap7_lvt_tt_merged.lib"
if [[ -s "${merged_lib}" ]]; then
  echo "Reusing existing merged LVT Liberty: ${merged_lib}"
else
  python3 script/merge_lvt_liberty.py "${merged_lib}"
fi

yosys -l "${run_dir}/top_design_yosys.log" -s "${run_dir}/synth.ys"
python3 script/summarize_qor.py "${run_dir}"

echo "Synthesis completed. Results are in ${project_root}/${run_dir}."
