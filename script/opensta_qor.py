"""Check OpenSTA's design-wide metrics against the independent path reports."""

from __future__ import annotations

import csv
import json
import math
import re
from pathlib import Path


def read_metrics(run: Path, period_ps: float) -> dict[str, str]:
    report = run / "rpt/top_design_slacks.rpt"
    metrics = dict(line.rsplit(maxsplit=1) for line in report.read_text().splitlines())
    if not math.isclose(float(metrics["period_ps"]), period_ps, abs_tol=1e-5):
        raise ValueError("OpenSTA clock period differs from SDC (check time units)")
    if int(metrics["path_limit"]) < 1:
        raise ValueError("Invalid OpenSTA path limit")
    return metrics


def timing_section(run: Path, metrics: dict[str, str], mode: str) -> list[str]:
    title, prefix = {"max": ("Setup", "top_design"), "min": ("Hold", "top_design_hold")}[mode]
    wns = float(metrics[f"wns {mode}"])
    tns = float(metrics[f"tns {mode}"])
    slack = float(metrics[f"worst slack {mode}"])
    limit = int(metrics["path_limit"])
    rpt = run / "rpt"
    with (rpt / f"{prefix}_endpoints.rpt").open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    endpoints = [float(row["Slack (ps)"]) for row in rows]
    violations = [value for value in endpoints if value < 0]
    if (
        not rows
        or len({row["Endpoint"] for row in rows}) != len(rows)
        or not math.isclose(min(endpoints), slack, abs_tol=1e-4)
        or not math.isclose(min(0.0, slack), wns, abs_tol=1e-4)
        or not math.isclose(
            math.fsum(violations), tns, rel_tol=1e-4, abs_tol=1e-4 + len(violations) * 1e-6
        )
    ):
        raise ValueError(f"Inconsistent OpenSTA {title} endpoint, WNS or TNS data")

    detail = rpt / f"{prefix}_timing.rpt"
    text = detail.read_text(encoding="utf-8")
    paths = []
    for block in re.split(r"(?=^Startpoint:)", text, flags=re.M)[1:]:
        match = re.search(r"^\s*([-+.\d]+)\s+slack \((MET|VIOLATED)\)", block, re.M)
        if not match:
            raise ValueError(f"Incomplete path in {detail}")
        paths.append((float(match[1]), match[2], block))
    # OpenSTA treats nearly equal slacks as ties and limits paths per group.
    # Rank by printed slack and apply the limit across groups.
    ranked = sorted(paths, key=lambda path: path[0])[:limit]
    if not ranked or not math.isclose(ranked[0][0], slack, abs_tol=1e-4):
        raise ValueError(f"OpenSTA {title} detail disagrees with worst slack")
    if ranked != paths:
        detail.write_text("".join(p[2] for p in ranked), encoding="utf-8", newline="\n")

    checks = json.loads((run / f"worst_{mode}.json").read_text(encoding="utf-8"))["checks"]
    worst = checks[0]
    levels = sum(point.get("arc_type") == "combinational" for point in worst["source_path"])
    endpoint = next(row for row in rows if row["Endpoint"] == worst["endpoint"])
    arrival = float(endpoint["Arrival (ps)"])
    return [
        "",
        f"{title} timing (OpenSTA, pre-layout)",
        "-----------------------------------------",
        f"WNS                         : {wns:.3f} ps",
        f"TNS                         : {tns:.3f} ps",
        f"Violating endpoints         : {len(violations)}",
        f"Constrained endpoints       : {len(rows)}",
        f"Detailed paths reported     : {len(ranked)} (limit {limit})",
        f"Violating paths in report   : {sum(p[1] == 'VIOLATED' for p in ranked)}",
        f"Worst path slack            : {slack:.3f} ps",
        f"Worst path data arrival     : {arrival:.3f} ps",
        f"Worst path logic levels     : {levels}",
        f"Worst path start point      : {worst['startpoint']}",
        f"Worst path end point        : {worst['endpoint']}",
        f"Status                      : {'VIOLATED' if slack < 0 else 'MET'}",
    ]
