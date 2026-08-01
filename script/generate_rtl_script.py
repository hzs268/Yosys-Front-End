#!/usr/bin/env python3
"""Expand recursive RTL file lists into Yosys read_verilog commands."""

from __future__ import annotations

import shlex
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
LIST_SUFFIXES = {".f", ".lst"}
VERILOG_SUFFIXES = {".v", ".sv"}


def resolve_entry(entry: str, list_path: Path) -> Path:
    candidate = Path(entry.replace("\\", "/"))
    if candidate.is_absolute():
        return candidate.resolve()

    project_relative = (PROJECT_ROOT / candidate).resolve()
    if project_relative.exists():
        return project_relative
    return (list_path.parent / candidate).resolve()


def yosys_path(path: Path) -> str:
    try:
        relative = path.relative_to(PROJECT_ROOT)
    except ValueError as error:
        raise ValueError(f"RTL path is outside the project: {path}") from error
    return '"' + relative.as_posix().replace('"', '\\"') + '"'


def expand_file_list(
    list_path: Path,
    active_lists: set[Path],
    seen_sources: set[Path],
    sources: list[Path],
    seen_include_dirs: set[Path],
    include_dirs: list[Path],
) -> None:
    list_path = list_path.resolve()
    if list_path in active_lists:
        chain = " -> ".join(path.as_posix() for path in [*active_lists, list_path])
        raise ValueError(f"Recursive RTL file-list cycle: {chain}")
    if not list_path.is_file():
        raise FileNotFoundError(f"RTL file list not found: {list_path}")

    active_lists.add(list_path)
    try:
        for line_number, raw_line in enumerate(
            list_path.read_text(encoding="utf-8-sig").splitlines(), start=1
        ):
            line = raw_line.strip()
            if not line or line.startswith("#") or line.startswith("//"):
                continue
            tokens = shlex.split(line, comments=True, posix=True)
            if not tokens:
                continue
            if len(tokens) == 1 and tokens[0].startswith("+incdir+"):
                entries = tokens[0].split("+")[2:]
                if not entries or any(not entry for entry in entries):
                    raise ValueError(
                        f"{list_path}:{line_number}: expected "
                        f"'+incdir+DIR[+DIR...]', got {line!r}"
                    )
                for entry in entries:
                    path = resolve_entry(entry, list_path)
                    if not path.is_dir():
                        raise FileNotFoundError(
                            f"{list_path}:{line_number}: RTL include directory "
                            f"not found: {path}"
                        )
                    if path not in seen_include_dirs:
                        seen_include_dirs.add(path)
                        include_dirs.append(path)
                continue
            if tokens[0] in {"-f", "-F"}:
                if len(tokens) != 2:
                    raise ValueError(
                        f"{list_path}:{line_number}: expected '-f FILE', got {line!r}"
                    )
                entry = tokens[1]
                nested = True
            elif len(tokens) == 1:
                entry = tokens[0]
                nested = Path(entry).suffix.lower() in LIST_SUFFIXES
            else:
                raise ValueError(
                    f"{list_path}:{line_number}: expected one source/list path, got {line!r}"
                )

            path = resolve_entry(entry, list_path)
            if nested:
                expand_file_list(
                    path,
                    active_lists,
                    seen_sources,
                    sources,
                    seen_include_dirs,
                    include_dirs,
                )
                continue
            if path.suffix.lower() not in VERILOG_SUFFIXES:
                raise ValueError(
                    f"{list_path}:{line_number}: unsupported RTL source type: {path}"
                )
            if not path.is_file():
                raise FileNotFoundError(
                    f"{list_path}:{line_number}: RTL source not found: {path}"
                )
            if path not in seen_sources:
                seen_sources.add(path)
                sources.append(path)
    finally:
        active_lists.remove(list_path)


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit("usage: generate_rtl_script.py RTL_LIST OUTPUT.ys")

    root_list = resolve_entry(sys.argv[1], PROJECT_ROOT / "rtl.lst")
    output = resolve_entry(sys.argv[2], PROJECT_ROOT / "generated.ys")
    sources: list[Path] = []
    include_dirs: list[Path] = []
    expand_file_list(root_list, set(), set(), sources, set(), include_dirs)
    if not sources:
        raise ValueError(f"No RTL sources found through {root_list}")

    lines = ["# Generated from rtl/rtl.lst; do not edit."]
    for source in sources:
        options = ["-sv"] if source.suffix.lower() == ".sv" else []
        options.extend(f"-I{yosys_path(path)}" for path in include_dirs)
        option_text = f" {' '.join(options)}" if options else ""
        lines.append(f"read_verilog{option_text} {yosys_path(source)}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"Generated {output.relative_to(PROJECT_ROOT)} with {len(sources)} RTL sources.")


if __name__ == "__main__":
    main()
