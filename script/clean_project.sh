#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
project_root="$(cd -- "${script_dir}/.." && pwd)"

if [[ -z "${project_root}" || "${project_root}" == "/" ]]; then
  echo "ERROR: unsafe project root: ${project_root}" >&2
  exit 1
fi
if [[ ! -d "${project_root}/rtl" || ! -d "${project_root}/techlib" || \
      ! -f "${project_root}/script/run_synthesis.sh" ]]; then
  echo "ERROR: project markers are missing under ${project_root}" >&2
  exit 1
fi

validate_project_child() {
  local requested="$1"
  local resolved
  resolved="$(realpath -m -- "${requested}")"
  case "${resolved}" in
    "${project_root}"/*) ;;
    *)
      echo "ERROR: refusing to clean path outside project: ${resolved}" >&2
      exit 1
      ;;
  esac
  if [[ "${resolved}" == "${project_root}" ]]; then
    echo "ERROR: refusing to clean the project root" >&2
    exit 1
  fi
  printf '%s\n' "${resolved}"
}

syn_dir="$(validate_project_child "${project_root}/syn")"
if [[ "${syn_dir}" != "${project_root}/syn" ]]; then
  echo "ERROR: unexpected synthesis directory: ${syn_dir}" >&2
  exit 1
fi
if [[ -d "${syn_dir}" ]]; then
  find "${syn_dir}" -mindepth 1 -maxdepth 1 ! -name '.gitignore' -exec rm -rf -- {} +
fi

for relative_target in script/__pycache__ .claude .agents; do
  target="$(validate_project_child "${project_root}/${relative_target}")"
  if [[ -e "${target}" ]]; then
    rm -rf -- "${target}"
  fi
done

echo "Cleaned syn contents except .gitignore, script/__pycache__, .claude, and .agents."
