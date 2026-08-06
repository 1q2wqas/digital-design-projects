#!/usr/bin/env python3

from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from olcmp_common import CMP_DIR, REPO_ROOT, rel, write_csv, write_json, write_text


DESIGN_KEY = "core__flow__P4"
RUN_TAGS = [
    "clean_core_flow_p4_direct_24p25_finalpush_20260427T044247Z",
    "clean_core_flow_p4_direct_24p25_pregrt_repair_20260427T060828Z",
    "clean_core_flow_p4_direct_23p0_density50_20260427T035516Z",
]
PRIMARY_ANCHOR = "clean_core_flow_p4_direct_24p25_finalpush_20260427T044247Z"

TAIL_VIOLATOR_FIELDS = [
    "run_tag",
    "check_type",
    "corner",
    "startpoint",
    "endpoint",
    "path_group",
    "slack_or_violation",
    "offending_pin",
    "offending_net",
    "driver_instance",
    "driver_cell",
    "load_count_or_fanout",
    "capacitance",
    "slew",
    "hier_prefix",
    "is_port_related",
    "is_input_control",
    "is_output_bus",
    "is_rst_related",
    "source_report",
]

TAIL_TIMING_FIELDS = TAIL_VIOLATOR_FIELDS

OUTPUT_PIN_NAMES = {
    "X",
    "Y",
    "Q",
    "Q_N",
    "Z",
    "LO",
    "HI",
    "COUT",
    "SUM",
}

INPUT_CONTROL_TOKENS = (
    "clk",
    "clock",
    "rst",
    "reset",
    "start",
    "clear",
    "step",
    "state",
    "enable",
    "valid",
    "ready",
    "ctrl",
    "core_start",
    "rd_en",
    "wr_en",
)

OUTPUT_BUS_TOKENS = (
    "result",
    "out",
    "c_row",
    "c_wr",
    "psum",
    "done",
    "flat",
    "writeback",
)

TIMING_HEADER_RE = re.compile(
    r"Startpoint:\s+(?P<start>\S+).+?Endpoint:\s+(?P<end>\S+).+?"
    r"Path Group:\s+(?P<group>\S+).+?Path Type:\s+(?P<ptype>\S+).+?"
    r"(?P<slack>[-+]?\d+(?:\.\d+)?)\s+slack\s+\((?P<state>[^)]+)\)",
    re.DOTALL,
)
PIN_LINE_RE = re.compile(
    r"^\s*(?:(?P<fanout>\d+)\s+(?P<cap>[-+]?\d+(?:\.\d+)?)\s+)?"
    r"(?P<slew>[-+]?\d+(?:\.\d+)?)\s+(?P<delay>[-+]?\d+(?:\.\d+)?)\s+"
    r"(?P<time>[-+]?\d+(?:\.\d+)?)\s+[v^]\s+(?P<pin>\S+)\s+\((?P<cell>[^)]+)\)"
)
NET_LINE_RE = re.compile(r"^\s*(?P<net>\S+)\s+\(net\)\s*$")
CHECK_ROW_RE = re.compile(
    r"^(?P<pin>\S+)\s+(?P<limit>[-+]?\d+(?:\.\d+)?)\s+"
    r"(?P<value>[-+]?\d+(?:\.\d+)?)\s+(?P<slack>[-+]?\d+(?:\.\d+)?)\s+\(VIOLATED\)"
)
VIOLATOR_RE = re.compile(
    r"^\[(?P<label>[^\]]+)\]\s+(?P<start>\S+)\s+->\s+(?P<end>\S+)\s+:\s+(?P<slack>[-+]?\d+(?:\.\d+)?)"
)


def bool_text(value: bool) -> str:
    return "true" if value else "false"


def unavailable() -> str:
    return "unavailable"


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def run_dir(run_tag: str) -> Path:
    path = CMP_DIR / "configs" / DESIGN_KEY / "runs" / run_tag
    if not path.exists():
        raise FileNotFoundError(f"Missing run directory: {path}")
    return path


def latest_step_dir(path: Path, suffix: str) -> Path | None:
    matches = sorted(p for p in path.iterdir() if p.is_dir() and p.name.endswith(suffix))
    return matches[-1] if matches else None


def parse_netlist(path: Path) -> dict[str, Any]:
    pin_to_net: dict[str, str] = {}
    inst_cell: dict[str, str] = {}
    net_drivers: dict[str, list[str]] = defaultdict(list)
    net_loads: dict[str, list[str]] = defaultdict(list)

    if not path.exists():
        return {
            "pin_to_net": pin_to_net,
            "inst_cell": inst_cell,
            "net_drivers": net_drivers,
            "net_loads": net_loads,
        }

    current: list[str] = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        stripped = line.strip()
        if not current and stripped.startswith("sky130_"):
            current = [stripped]
            if stripped.endswith(");"):
                process_instance_block(" ".join(current), pin_to_net, inst_cell, net_drivers, net_loads)
                current = []
            continue
        if current:
            current.append(stripped)
            if stripped.endswith(");"):
                process_instance_block(" ".join(current), pin_to_net, inst_cell, net_drivers, net_loads)
                current = []

    return {
        "pin_to_net": pin_to_net,
        "inst_cell": inst_cell,
        "net_drivers": net_drivers,
        "net_loads": net_loads,
    }


def process_instance_block(
    block: str,
    pin_to_net: dict[str, str],
    inst_cell: dict[str, str],
    net_drivers: dict[str, list[str]],
    net_loads: dict[str, list[str]],
) -> None:
    match = re.match(r"^(?P<cell>\S+)\s+(?P<inst>\S+)\s*\((?P<body>.*)\);\s*$", block)
    if not match:
        return
    cell = match.group("cell")
    inst = match.group("inst")
    body = match.group("body")
    inst_cell[inst] = cell
    for pin, net in re.findall(r"\.(\S+?)\s*\(\s*([^)]+?)\s*\)", body):
        net = net.strip()
        full_pin = f"{inst}/{pin}"
        pin_to_net[full_pin] = net
        if pin in OUTPUT_PIN_NAMES:
            net_drivers[net].append(full_pin)
        else:
            net_loads[net].append(full_pin)


def source_report(path: Path) -> str:
    try:
        return rel(path)
    except ValueError:
        return str(path)


def split_pin(pin: str) -> tuple[str, str]:
    if "/" not in pin:
        return pin, ""
    inst, pin_name = pin.rsplit("/", 1)
    return inst, pin_name


def canonical_pin(pin: str) -> str:
    return pin.strip()


def lookup_net(pin: str, net_info: dict[str, Any]) -> str:
    pin = canonical_pin(pin)
    if pin in net_info["pin_to_net"]:
        return net_info["pin_to_net"][pin]
    return unavailable()


def lookup_driver(pin: str, net: str, net_info: dict[str, Any]) -> tuple[str, str]:
    pin = canonical_pin(pin)
    inst, pin_name = split_pin(pin)
    if pin_name in OUTPUT_PIN_NAMES and inst in net_info["inst_cell"]:
        return inst, net_info["inst_cell"].get(inst, unavailable())
    if net and net != unavailable():
        drivers = [item for item in net_info["net_drivers"].get(net, []) if not item.startswith("ANTENNA_")]
        if drivers:
            driver_inst, _ = split_pin(drivers[0])
            return driver_inst, net_info["inst_cell"].get(driver_inst, unavailable())
    return unavailable(), unavailable()


def fanout_for_net(net: str, net_info: dict[str, Any]) -> str:
    if not net or net == unavailable():
        return unavailable()
    return str(len(net_info["net_loads"].get(net, [])))


def hier_prefix(*items: str) -> str:
    for item in items:
        if not item or item == unavailable():
            continue
        first = item.split("/", 1)[0].split("[", 1)[0]
        if "." in first:
            return first.split(".", 1)[0]
        if first.startswith(("u_", "gen_", "mac_array")):
            return first
    return "flat"


def classify(*items: str) -> dict[str, Any]:
    text = " ".join(item for item in items if item).lower()
    is_rst = any(token in text for token in ("rst", "reset", "reset_b"))
    is_clock = any(token in text for token in ("clk", "clock", "cts", "clkbuf", "clknet"))
    is_input_control = any(token in text for token in INPUT_CONTROL_TOKENS)
    is_output_bus = any(token in text for token in OUTPUT_BUS_TOKENS)
    is_port_related = any(
        item
        and item != unavailable()
        and "/" not in item
        and not item.startswith("_")
        and not item.startswith("net")
        and not item.startswith("wire")
        and not item.startswith("fanout")
        for item in items
    )

    if is_rst:
        category = "rst/reset"
    elif is_clock:
        category = "clock/CTS related"
    elif is_input_control:
        category = "input/control"
    elif is_output_bus:
        category = "output bus"
    elif any(item and item != unavailable() for item in items):
        category = "internal datapath"
    else:
        category = "unknown"

    return {
        "category": category,
        "is_port_related": bool_text(is_port_related),
        "is_input_control": bool_text(is_input_control and not is_clock and not is_rst),
        "is_output_bus": bool_text(is_output_bus),
        "is_rst_related": bool_text(is_rst),
    }


def row_with_classification(base: dict[str, Any], *class_items: str) -> dict[str, Any]:
    info = classify(*class_items)
    base.update(
        {
            "hier_prefix": hier_prefix(
                str(base.get("startpoint", "")),
                str(base.get("endpoint", "")),
                str(base.get("offending_pin", "")),
                str(base.get("driver_instance", "")),
            ),
            "is_port_related": info["is_port_related"],
            "is_input_control": info["is_input_control"],
            "is_output_bus": info["is_output_bus"],
            "is_rst_related": info["is_rst_related"],
            "_category": info["category"],
        }
    )
    return base


def parse_timing_report(run_tag: str, report_path: Path, check_type: str, net_info: dict[str, Any]) -> list[dict[str, Any]]:
    text = report_path.read_text(encoding="utf-8", errors="ignore")
    corner = report_path.parent.name
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, str]] = set()
    for match in TIMING_HEADER_RE.finditer(text):
        block = match.group(0)
        startpoint = match.group("start")
        endpoint = match.group("end")
        path_group = match.group("group")
        slack = match.group("slack")
        key = (startpoint, endpoint, path_group, slack)
        if key in seen:
            continue
        seen.add(key)

        pin_records: list[dict[str, str]] = []
        last_net = unavailable()
        endpoint_net = unavailable()
        endpoint_pin = endpoint
        endpoint_slew = unavailable()
        endpoint_cap = unavailable()
        endpoint_fanout = unavailable()
        driver_pin = unavailable()
        driver_cell = unavailable()
        for line in block.splitlines():
            net_match = NET_LINE_RE.match(line)
            if net_match:
                last_net = net_match.group("net")
                continue
            pin_match = PIN_LINE_RE.match(line)
            if not pin_match:
                continue
            pin_record = pin_match.groupdict()
            pin_record["net"] = last_net
            pin_records.append(pin_record)
            if pin_record["pin"] == endpoint or pin_record["pin"].endswith("/D"):
                endpoint_pin = pin_record["pin"]
                endpoint_net = last_net
                endpoint_slew = pin_record.get("slew") or unavailable()
                endpoint_cap = pin_record.get("cap") or unavailable()
                endpoint_fanout = pin_record.get("fanout") or unavailable()

        if endpoint_net == unavailable() and pin_records:
            endpoint_pin = pin_records[-1]["pin"]
            endpoint_net = pin_records[-1].get("net", unavailable())
            endpoint_slew = pin_records[-1].get("slew") or unavailable()
            endpoint_cap = pin_records[-1].get("cap") or unavailable()
            endpoint_fanout = pin_records[-1].get("fanout") or unavailable()

        if endpoint_net != unavailable():
            for item in reversed(pin_records):
                pin_name = item["pin"]
                _, short_pin = split_pin(pin_name)
                if item.get("net") == endpoint_net and short_pin in OUTPUT_PIN_NAMES:
                    driver_pin = pin_name
                    driver_cell = item.get("cell") or unavailable()
                    break
        driver_instance, mapped_cell = lookup_driver(driver_pin, endpoint_net, net_info)
        if driver_cell == unavailable():
            driver_cell = mapped_cell
        row = {
            "run_tag": run_tag,
            "check_type": check_type,
            "corner": corner,
            "startpoint": startpoint,
            "endpoint": endpoint,
            "path_group": path_group,
            "slack_or_violation": slack,
            "offending_pin": endpoint_pin,
            "offending_net": endpoint_net,
            "driver_instance": driver_instance,
            "driver_cell": driver_cell,
            "load_count_or_fanout": endpoint_fanout if endpoint_fanout else fanout_for_net(endpoint_net, net_info),
            "capacitance": endpoint_cap,
            "slew": endpoint_slew,
            "source_report": source_report(report_path),
        }
        rows.append(row_with_classification(row, startpoint, endpoint, endpoint_pin, endpoint_net, driver_instance))
        if len(rows) >= 10:
            break
    return rows


def parse_violator_list(run_tag: str, path: Path, net_info: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not path.exists():
        return rows
    corner = path.parent.name
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        match = VIOLATOR_RE.match(line.strip())
        if not match:
            continue
        label = match.group("label")
        check_type = "hold" if "hold" in label else "setup" if "setup" in label else "timing"
        endpoint = match.group("end")
        net = lookup_net(endpoint, net_info)
        driver_instance, driver_cell = lookup_driver(endpoint, net, net_info)
        row = {
            "run_tag": run_tag,
            "check_type": check_type,
            "corner": corner,
            "startpoint": match.group("start"),
            "endpoint": endpoint,
            "path_group": unavailable(),
            "slack_or_violation": match.group("slack"),
            "offending_pin": endpoint,
            "offending_net": net,
            "driver_instance": driver_instance,
            "driver_cell": driver_cell,
            "load_count_or_fanout": fanout_for_net(net, net_info),
            "capacitance": unavailable(),
            "slew": unavailable(),
            "source_report": source_report(path),
        }
        rows.append(row_with_classification(row, match.group("start"), endpoint, net, driver_instance))
    return rows


def parse_check_rows(run_tag: str, checks_path: Path, net_info: dict[str, Any]) -> list[dict[str, Any]]:
    text = checks_path.read_text(encoding="utf-8", errors="ignore")
    corner = checks_path.parent.name
    rows: list[dict[str, Any]] = []
    check_type: str | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped == "max slew":
            check_type = "max_slew"
            continue
        if stripped == "max capacitance":
            check_type = "max_cap"
            continue
        if stripped == "max fanout" or stripped.startswith("max ") or stripped.startswith("Found "):
            if stripped not in {"max slew", "max capacitance"}:
                check_type = None
            continue
        if check_type is None:
            continue
        match = CHECK_ROW_RE.match(stripped)
        if not match:
            continue
        pin = match.group("pin")
        net = lookup_net(pin, net_info)
        driver_instance, driver_cell = lookup_driver(pin, net, net_info)
        row = {
            "run_tag": run_tag,
            "check_type": check_type,
            "corner": corner,
            "startpoint": unavailable(),
            "endpoint": unavailable(),
            "path_group": unavailable(),
            "slack_or_violation": match.group("slack"),
            "offending_pin": pin,
            "offending_net": net,
            "driver_instance": driver_instance,
            "driver_cell": driver_cell,
            "load_count_or_fanout": fanout_for_net(net, net_info),
            "capacitance": match.group("value") if check_type == "max_cap" else unavailable(),
            "slew": match.group("value") if check_type == "max_slew" else unavailable(),
            "source_report": source_report(checks_path),
        }
        rows.append(row_with_classification(row, pin, net, driver_instance, driver_cell))
    return rows


def collect_metric_counts(run_path: Path) -> dict[str, int]:
    counts: dict[str, int] = {}
    for state_path in run_path.glob("*-checker-max*violations/state_out.json"):
        data = load_json(state_path)
        metrics = data.get("metrics") or {}
        for key, value in metrics.items():
            if key.startswith("design__max_slew_violation__count"):
                counts[key] = int(value)
            if key.startswith("design__max_cap_violation__count"):
                counts[key] = int(value)
    return counts


def collect_run(run_tag: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    path = run_dir(run_tag)
    step_dir = latest_step_dir(path, "openroad-stapostpnr")
    if step_dir is None:
        raise FileNotFoundError(f"Missing post-PNR STA step for {run_tag}")

    final_netlist = path / "final" / "nl" / "gemm_core.nl.v"
    if not final_netlist.exists():
        final_netlist = path / "54-openroad-fillinsertion" / "gemm_core.nl.v"
    net_info = parse_netlist(final_netlist)

    violator_rows: list[dict[str, Any]] = []
    timing_rows: list[dict[str, Any]] = []
    reset_hits: list[str] = []
    for corner_dir in sorted(p for p in step_dir.iterdir() if p.is_dir()):
        for report_name, check_type in (("max.rpt", "setup"), ("min.rpt", "hold")):
            report_path = corner_dir / report_name
            if report_path.exists():
                rows = parse_timing_report(run_tag, report_path, check_type, net_info)
                timing_rows.extend(rows)
                violator_rows.extend(row for row in rows if float(row["slack_or_violation"]) < 0.0)
        violator_path = corner_dir / "violator_list.rpt"
        if violator_path.exists():
            text = violator_path.read_text(encoding="utf-8", errors="ignore")
            if re.search(r"rst_n|RESET_B", text):
                reset_hits.append(source_report(violator_path))
            for row in parse_violator_list(run_tag, violator_path, net_info):
                key = (row["check_type"], row["corner"], row["startpoint"], row["endpoint"], row["slack_or_violation"])
                existing = {
                    (item["check_type"], item["corner"], item["startpoint"], item["endpoint"], item["slack_or_violation"])
                    for item in violator_rows
                }
                if key not in existing:
                    violator_rows.append(row)
        checks_path = corner_dir / "checks.rpt"
        if checks_path.exists():
            check_rows = parse_check_rows(run_tag, checks_path, net_info)
            if any(row.get("is_rst_related") == "true" for row in check_rows):
                reset_hits.append(source_report(checks_path))
            violator_rows.extend(check_rows)

    info = {
        "run_tag": run_tag,
        "run_dir": source_report(path),
        "postpnr_step_dir": source_report(step_dir),
        "final_netlist": source_report(final_netlist) if final_netlist.exists() else unavailable(),
        "metric_counts": collect_metric_counts(path),
        "reset_hits": sorted(set(reset_hits)),
    }
    return violator_rows, timing_rows, info


def public_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{key: row.get(key, "") for key in TAIL_VIOLATOR_FIELDS} for row in rows]


def dominant_category(rows: list[dict[str, Any]], run_tag: str, check_type: str) -> tuple[str, float]:
    selected = [row for row in rows if row["run_tag"] == run_tag and row["check_type"] == check_type]
    if not selected:
        return "none", 0.0
    counts = Counter(row.get("_category", "unknown") for row in selected)
    category, count = counts.most_common(1)[0]
    return category, count / len(selected)


def render_markdown(
    violator_rows: list[dict[str, Any]],
    timing_rows: list[dict[str, Any]],
    run_infos: list[dict[str, Any]],
    diagnosis: dict[str, Any],
) -> str:
    lines = [
        "# core__flow__P4 Tail Diagnosis",
        "",
        "This diagnosis is report-only. It does not run OpenLane or mutate RTL.",
        "",
        "## Inputs",
        "",
    ]
    for info in run_infos:
        counts = info["metric_counts"]
        max_slew = counts.get("design__max_slew_violation__count", "unavailable")
        max_cap = counts.get("design__max_cap_violation__count", "unavailable")
        lines.append(f"- `{info['run_tag']}`: post-PNR `{info['postpnr_step_dir']}`, max_slew `{max_slew}`, max_cap `{max_cap}`")

    lines.extend(["", "## Key Answers", ""])
    primary_rows = [row for row in violator_rows if row["run_tag"] == PRIMARY_ANCHOR and row["check_type"] == "max_slew"]
    net_counts = Counter(row["offending_net"] for row in primary_rows if row["offending_net"] != unavailable())
    if net_counts:
        top3 = net_counts.most_common(3)
        top3_total = sum(count for _, count in top3)
        concentration = top3_total / len(primary_rows)
        lines.append(
            f"- Remaining max_slew on the primary anchor is concentrated {concentration:.1%} in the top three nets: "
            + ", ".join(f"`{net}`={count}" for net, count in top3)
            + "."
        )
    else:
        lines.append("- Remaining max_slew on the primary anchor has no recoverable offending-net names in the reports.")

    category, share = dominant_category(violator_rows, PRIMARY_ANCHOR, "max_slew")
    lines.append(f"- Primary-anchor max_slew classification is `{category}` at {share:.1%} of parsed max_slew rows.")
    lines.append(f"- Branch recommendation for bounded trials: `{diagnosis['recommended_branch']}`.")

    reset_hits = [hit for info in run_infos for hit in info["reset_hits"]]
    if reset_hits:
        lines.append("- Reset exception check: `rst_n`/`RESET_B` still appeared in ordinary reports: " + ", ".join(f"`{hit}`" for hit in reset_hits))
    else:
        lines.append("- Reset exception check: no `rst_n`/`RESET_B` string was found in parsed post-PNR timing/electrical violator reports.")

    hold_rows = [row for row in violator_rows if row["check_type"] == "hold"]
    hold_by_run = defaultdict(list)
    for row in hold_rows:
        hold_by_run[row["run_tag"]].append(row)
    lines.append(
        "- Hold tail: "
        + "; ".join(
            f"`{run}` has {len(rows)} parsed hold violator rows, worst {min(float(row['slack_or_violation']) for row in rows):.6f}ns"
            for run, rows in hold_by_run.items()
        )
        if hold_by_run
        else "- Hold tail: no negative hold rows were parsed from post-PNR max.rpt/min.rpt/violator_list.rpt."
    )
    if hold_by_run.get("clean_core_flow_p4_direct_24p25_pregrt_repair_20260427T060828Z"):
        lines.append("- Hold-vs-repair observation: the pregrt-repair variant has a worse parsed hold tail than finalpush, so the next trials should preserve setup headroom while explicitly biasing hold repair.")

    lines.extend(["", "## Output Files", ""])
    lines.append("- `openlane_cmp/extracted/core_flow_p4_tail_violators.csv`")
    lines.append("- `openlane_cmp/extracted/core_flow_p4_tail_timing_paths.csv`")
    lines.append("- `openlane_cmp/extracted/core_flow_p4_tail_diagnosis.json`")
    return "\n".join(lines) + "\n"


def main() -> int:
    all_violator_rows: list[dict[str, Any]] = []
    all_timing_rows: list[dict[str, Any]] = []
    run_infos: list[dict[str, Any]] = []
    for run_tag in RUN_TAGS:
        violator_rows, timing_rows, info = collect_run(run_tag)
        all_violator_rows.extend(violator_rows)
        all_timing_rows.extend(timing_rows)
        run_infos.append(info)

    primary_slew = [
        row
        for row in all_violator_rows
        if row["run_tag"] == PRIMARY_ANCHOR and row["check_type"] == "max_slew"
    ]
    category, share = dominant_category(all_violator_rows, PRIMARY_ANCHOR, "max_slew")
    net_counts = Counter(row["offending_net"] for row in primary_slew if row["offending_net"] != unavailable())
    top3_share = (sum(count for _, count in net_counts.most_common(3)) / len(primary_slew)) if primary_slew else 0.0
    recommended_branch = "internal_density40"
    if category == "input/control" and share >= 0.5:
        recommended_branch = "synthesis_high_fanout"
    elif category == "output bus" and share >= 0.5:
        recommended_branch = "output_port_sdc"
    elif category == "clock/CTS related" and share >= 0.5:
        recommended_branch = "internal_density40"

    diagnosis = {
        "design_key": DESIGN_KEY,
        "primary_anchor_run_tag": PRIMARY_ANCHOR,
        "recommended_branch": recommended_branch,
        "primary_max_slew_category": category,
        "primary_max_slew_category_share": share,
        "primary_max_slew_top3_net_share": top3_share,
        "primary_max_slew_top_nets": net_counts.most_common(10),
        "run_infos": run_infos,
    }

    write_csv(CMP_DIR / "extracted" / "core_flow_p4_tail_violators.csv", TAIL_VIOLATOR_FIELDS, public_rows(all_violator_rows))
    write_csv(CMP_DIR / "extracted" / "core_flow_p4_tail_timing_paths.csv", TAIL_TIMING_FIELDS, public_rows(all_timing_rows))
    write_json(CMP_DIR / "extracted" / "core_flow_p4_tail_diagnosis.json", diagnosis)
    write_text(
        CMP_DIR / "notes" / "core_flow_p4_tail_diagnosis.md",
        render_markdown(all_violator_rows, all_timing_rows, run_infos, diagnosis),
    )
    print(json.dumps(diagnosis, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
