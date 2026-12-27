"""Endpoint timing for the single flattened network produced by Yosys ABC."""

from __future__ import annotations

import re
from pathlib import Path


def logic_levels(timing: str) -> int | None:
    """ABC Path 0 is the input. Count the following gates, including buffers."""
    steps = [int(i) for i in re.findall(r"^ABC: Path\s*(\d+)\s+--", timing, re.M)]
    if not steps or steps != list(range(len(steps))):
        return None
    return steps[-1]


def output_drivers(blif: str, graph: str) -> dict[str, int]:
    """Match PO labels to their immediate drivers in ABC's reverse-edge GML."""
    ports = re.findall(r"^\.outputs\s+(.+)$", blif.replace("\\\n", " "), re.M)
    if len(ports) != 1:
        raise ValueError("Expected one mapped ABC network")
    names = ports[0].split()
    wanted = set(names)
    # Both the PO (triangle) and its gate (ellipse) can carry the same name.
    port_pattern = r'node\s*\[\s*id\s+(\d+)\s+label\s+"([^"]+)"\s+graphics\s*\[\s*type\s+"triangle"'
    labels = {
        node: label
        for node, label in re.findall(port_pattern, graph)
        if label in wanted
    }
    drivers = {}
    for src, dst in re.findall(r"edge\s*\[\s*source\s+(\d+)\s+target\s+(\d+)", graph):
        if src in labels:
            name = labels[src]
            if name in drivers:
                raise ValueError(f"Multiple drivers for ABC output {name}")
            drivers[name] = int(dst)
    if not names or len(names) != len(drivers):
        raise ValueError("Incomplete ABC output graph")
    return {name: drivers[name] for name in names}


def endpoint_slacks(
    drivers: dict[str, int], nodes: str, period: float, worst_delay: float
) -> list[tuple[int, str, float, float]]:
    """One max-arrival slack per ABC output. Never sum internal node slacks."""
    summary = re.search(r"\bDelay\s*=\s*([\d.]+)\s*ps", nodes)
    worst = re.search(r"End-point\s*=\s*po(\d+)\.", nodes)
    if not summary or not worst or float(summary[1]) != worst_delay:
        raise ValueError("ABC replay and synthesis disagree on worst delay")
    arrivals = {
        int(node): float(delay)
        for node, delay in re.findall(
            r"^\s*(\d+)\s*:[^\n]*?\bD[rf]\s*=\s*(-?[\d.]+)", nodes, re.M
        )
    }
    worst_po = int(worst[1])
    if worst_po >= len(drivers):
        raise ValueError("Invalid worst ABC endpoint")
    rows = []
    for i, (name, driver) in enumerate(drivers.items()):
        if driver not in arrivals:
            raise ValueError(f"No arrival for po{i} ({name})")
        delay = arrivals[driver]
        # ABC prints the network maximum to 0.01 ps and node maxima to 0.1 ps.
        if delay > worst_delay + 0.051 or (i == worst_po and abs(delay - worst_delay) > 0.051):
            raise ValueError(f"Inconsistent ABC arrival for po{i}")
        delay = worst_delay if i == worst_po else min(delay, worst_delay)
        rows.append((i, name, delay, round(period - delay, 9)))
    return sorted(rows, key=lambda row: row[3])


def report_endpoints(run: Path, period: float, delay: float) -> list[str]:
    rpt = run / "rpt"
    detail = rpt / "top_design_endpoints.rpt"
    try:
        drivers = output_drivers(
            (run / "abc_mapped.blif").read_text(encoding="utf-8"),
            (run / "abc_network.gml").read_text(encoding="utf-8"),
        )
        nodes = (rpt / "abc_nodes.rpt").read_text(encoding="utf-8")
        rows = endpoint_slacks(drivers, nodes, period, delay)
    except (OSError, ValueError) as error:
        # Earlier runs only saved a single critical path.
        return [
            "TNS                         : N/A",
            "Violating paths             : N/A",
            f"Endpoint data unavailable   : {error}",
        ]

    violations = [slack for _, _, _, slack in rows if slack < 0]
    with detail.open("w", encoding="utf-8", newline="\n") as out:
        print(f"ABC output timing, common budget {period:.3f} ps", file=out)
        print(f"{'Output':<10} {'BLIF net':<22} {'Arrival (ps)':>14} {'Slack (ps)':>14}", file=out)
        for i, name, arrival, slack in rows:
            print(f"po{i:<8} {name:<22} {arrival:14.2f} {slack:14.3f}", file=out)

    return [
        f"TNS                         : {sum(violations):.2f} ps",
        f"Violating paths             : {len(violations)}",
        f"ABC endpoints checked       : {len(rows)}",
        f"Endpoint report             : {detail.as_posix()}",
    ]
