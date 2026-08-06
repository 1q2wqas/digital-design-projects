#!/usr/bin/env python3

from __future__ import annotations

import argparse
import csv
import fnmatch
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from olcmp_common import (
    CMP_DIR,
    META_DIR,
    REPO_ROOT,
    append_jsonl,
    detect_toolchain,
    empty_numeric,
    ensure_tmp_env,
    load_current_owner1_rtl_identity,
    load_jsonish,
    parse_design_key,
    rel,
    unavailable,
    utc_now,
    write_csv,
    write_json,
    write_text,
)


TIMING_SWEEP_FIELDS = [
    "design_key",
    "stage",
    "arch",
    "P",
    "source_run_tag",
    "sweep_run_tag",
    "target_clock_ns",
    "setup_wns",
    "hold_wns",
    "setup_closed",
    "hold_closed",
    "fully_closed",
    "worst_setup_corner",
    "worst_hold_corner",
    "analysis_method",
    "source_report",
    "notes",
]

POWER_DEFAULT_FIELDS = [
    "design_key",
    "source_run_tag",
    "run_tag",
    "corner",
    "internal_power",
    "switching_power",
    "leakage_power",
    "total_power",
    "source_report",
    "notes",
]

DERIVED_FIELDS = [
    "design_key",
    "stage",
    "arch",
    "P",
    "source_run_tag",
    "result_bus_width_bits",
    "output_storage_bits",
    "theoretical_block_cycles",
    "theoretical_tile_cycles",
    "mac_phase_utilization_flow",
    "best_clock_ns",
    "estimated_fmax_mhz",
    "tile_per_second",
    "mac_per_second",
    "throughput_per_core_area",
    "throughput_per_stdcell_area",
    "notes",
]

CANONICAL_CORNERS = [
    "nom_tt_025C_1v80",
    "nom_ss_100C_1v60",
    "nom_ff_n40C_1v95",
    "min_tt_025C_1v80",
    "min_ss_100C_1v60",
    "min_ff_n40C_1v95",
    "max_tt_025C_1v80",
    "max_ss_100C_1v60",
    "max_ff_n40C_1v95",
]

CLOCK_RE = re.compile(r"(create_clock\s+-name\s+\S+\s+-period\s+)([0-9]+(?:\.[0-9]+)?)")
POWER_TOTAL_RE = re.compile(
    r"^Total\s+([0-9.eE+-]+)\s+([0-9.eE+-]+)\s+([0-9.eE+-]+)\s+([0-9.eE+-]+)\s+",
    re.MULTILINE,
)
OLCMP_CORNER_RE = re.compile(
    r"^OLCMP_CORNER\|([^|]+)\|([^|]+)\|([^|]+)\|([^|]+)\|([^|]+)\|([^|]+)\|([^|]+)$",
    re.MULTILINE,
)
OLCMP_OVERALL_RE = re.compile(
    r"^OLCMP_OVERALL\|([^|]+)\|([^|]+)\|([^|]+)\|([^|]+)\|([^|]+)\|([^|]+)\|([^|]+)$",
    re.MULTILINE,
)


def load_existing_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def keep_other_stages(rows: list[dict[str, Any]], stage: str) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    for row in rows:
        design_key = row.get("design_key", "")
        if not design_key.startswith(f"{stage}__"):
            kept.append(row)
    return kept


def numeric_or_nan(value: Any) -> str:
    if value is None:
        return empty_numeric()
    try:
        return f"{float(value):.12g}"
    except (TypeError, ValueError):
        return empty_numeric()


def floor_to_quarter(value: float) -> float:
    return math.floor(value * 4.0) / 4.0


def ceil_to_quarter(value: float) -> float:
    return math.ceil(value * 4.0) / 4.0


def bool_text(value: bool) -> str:
    return "true" if value else "false"


def stable_float_text(value: float) -> str:
    text = f"{value:.6f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def rel_if_exists(path: Path | None) -> str:
    if path is None or not path.exists():
        return unavailable()
    return rel(path)


def select_successful_core_contexts(selected: set[str] | None = None) -> list[dict[str, Any]]:
    contexts: list[dict[str, Any]] = []
    for resolved_path in sorted((CMP_DIR / "artifacts" / "core").glob("*/*/resolved.json")):
        resolved = load_jsonish(resolved_path)
        design_key = resolved["design_key"]
        if selected and design_key not in selected:
            continue
        if resolved.get("status") != "succeeded":
            continue
        stage, arch, p_value = parse_design_key(design_key)
        manifest_path = REPO_ROOT / resolved["compile_manifest"]
        manifest = load_jsonish(manifest_path)
        run_dir = (REPO_ROOT / resolved["run_dir"]).resolve()
        final_metrics_path = CMP_DIR / "artifacts" / stage / arch / f"P{p_value}" / "final_metrics.json"
        contexts.append(
            {
                "design_key": design_key,
                "stage": stage,
                "arch": arch,
                "P": p_value,
                "resolved": resolved,
                "manifest": manifest,
                "run_dir": run_dir,
                "artifact_dir": CMP_DIR / "artifacts" / stage / arch / f"P{p_value}",
                "custom_reports_dir": CMP_DIR / "artifacts" / stage / arch / f"P{p_value}" / "custom_reports",
                "final_metrics": load_jsonish(final_metrics_path) if final_metrics_path.exists() else {},
            }
        )
    return contexts


def stage4_step_dir(run_dir: Path) -> Path:
    candidates = sorted(
        [path for path in run_dir.glob("*-openroad-stapostpnr") if path.is_dir()],
        key=lambda path: int(path.name.split("-", 1)[0]) if path.name.split("-", 1)[0].isdigit() else -1,
    )
    if not candidates:
        raise FileNotFoundError(f"Missing post-PnR STA directory under: {run_dir}")
    return candidates[-1]


def collect_corner_names(step_dir: Path) -> list[str]:
    found = [path.name for path in step_dir.iterdir() if path.is_dir() and (path / "power.rpt").exists()]
    ordered = [corner for corner in CANONICAL_CORNERS if corner in found]
    extras = sorted(set(found) - set(ordered))
    return ordered + extras


def map_corner_to_libs(config: dict[str, Any], corner: str) -> list[str]:
    libs = config.get("LIB", {})
    for pattern, paths in libs.items():
        if fnmatch.fnmatch(corner, pattern):
            return list(paths)
    raise KeyError(f"Could not map corner {corner} to a liberty set.")


def map_corner_to_spef(run_dir: Path, design_name: str, corner: str) -> Path:
    flavor = corner.split("_", 1)[0]
    suffix = {"nom": "nom", "min": "min", "max": "max"}[flavor]
    spef_path = run_dir / "final" / "spef" / suffix / f"{design_name}.{suffix}.spef"
    if not spef_path.exists():
        raise FileNotFoundError(f"Missing SPEF for {corner}: {spef_path}")
    return spef_path


def build_sweep_sdc(base_sdc_text: str, target_clock_ns: float) -> str:
    replacement = stable_float_text(target_clock_ns)

    def _sub(match: re.Match[str]) -> str:
        return match.group(1) + replacement

    updated, count = CLOCK_RE.subn(_sub, base_sdc_text, count=1)
    if count != 1:
        raise RuntimeError("Could not rewrite create_clock period in the base SDC.")
    return updated


def render_sta_tcl(
    *,
    design_name: str,
    netlist_path: Path,
    sdc_path: Path,
    libs_by_corner: dict[str, list[str]],
    spef_by_corner: dict[str, Path],
) -> str:
    corners = list(libs_by_corner)
    lines = [
        "set_cmd_units -time ns -capacitance pF -current mA -voltage V -resistance kOhm -distance um",
        "set sta_report_default_digits 6",
        f"define_corners {' '.join(corners)}",
    ]
    for corner in corners:
        for lib_path in libs_by_corner[corner]:
            lines.append(f"read_liberty -corner {corner} {json.dumps(str(lib_path))}")
    lines.extend(
        [
            f"read_verilog {json.dumps(str(netlist_path))}",
            f"link_design {design_name}",
            f"read_sdc {json.dumps(str(sdc_path))}",
        ]
    )
    for corner in corners:
        lines.append(f"read_spef -corner {corner} {json.dumps(str(spef_by_corner[corner]))}")

    lines.extend(
        [
            "set overall_setup_wns 0.0",
            "set overall_hold_wns 0.0",
            f"set overall_setup_corner {json.dumps(corners[0])}",
            f"set overall_hold_corner {json.dumps(corners[0])}",
            "set first_corner 1",
        ]
    )

    for corner in corners:
        lines.extend(
            [
                f"set setup_ws [worst_slack -corner {corner} -max]",
                f"set hold_ws [worst_slack -corner {corner} -min]",
                f"set setup_wns [expr {{$setup_ws < 0 ? $setup_ws : 0.0}}]",
                f"set hold_wns [expr {{$hold_ws < 0 ? $hold_ws : 0.0}}]",
                f"set setup_tns [total_negative_slack -corner {corner} -max]",
                f"set hold_tns [total_negative_slack -corner {corner} -min]",
                f"puts [format \"OLCMP_CORNER|{corner}|%.9f|%.9f|%.9f|%.9f|%.9f|%.9f\" $setup_ws $setup_wns $setup_tns $hold_ws $hold_wns $hold_tns]",
                "if {$first_corner} {",
                "    set overall_setup_wns $setup_wns",
                "    set overall_hold_wns $hold_wns",
                f"    set overall_setup_corner {json.dumps(corner)}",
                f"    set overall_hold_corner {json.dumps(corner)}",
                "    set first_corner 0",
                "} else {",
                "    if {$setup_wns < $overall_setup_wns} {",
                "        set overall_setup_wns $setup_wns",
                f"        set overall_setup_corner {json.dumps(corner)}",
                "    }",
                "    if {$hold_wns < $overall_hold_wns} {",
                "        set overall_hold_wns $hold_wns",
                f"        set overall_hold_corner {json.dumps(corner)}",
                "    }",
                "}",
            ]
        )

    lines.extend(
        [
            "set setup_closed [expr {$overall_setup_wns >= 0.0}]",
            "set hold_closed [expr {$overall_hold_wns >= 0.0}]",
            "set fully_closed [expr {$setup_closed && $hold_closed}]",
            "puts [format \"OLCMP_OVERALL|%.9f|%.9f|%s|%s|%s|%s|%s\" "
            "$overall_setup_wns $overall_hold_wns $overall_setup_corner $overall_hold_corner $setup_closed $hold_closed $fully_closed]",
            "exit 0",
        ]
    )
    return "\n".join(lines) + "\n"


def parse_sta_output(stdout: str) -> dict[str, Any]:
    def _parse_bool(token: str) -> bool:
        return token.strip().lower() in {"1", "true", "yes"}

    corners: list[dict[str, Any]] = []
    for match in OLCMP_CORNER_RE.finditer(stdout):
        corner, setup_ws, setup_wns, setup_tns, hold_ws, hold_wns, hold_tns = match.groups()
        corners.append(
            {
                "corner": corner,
                "setup_ws": float(setup_ws),
                "setup_wns": float(setup_wns),
                "setup_tns": float(setup_tns),
                "hold_ws": float(hold_ws),
                "hold_wns": float(hold_wns),
                "hold_tns": float(hold_tns),
            }
        )
    overall_match = OLCMP_OVERALL_RE.search(stdout)
    if not corners or overall_match is None:
        raise RuntimeError("Could not parse STA sweep summary markers from the tool output.")
    overall_setup_wns, overall_hold_wns, worst_setup_corner, worst_hold_corner, setup_closed, hold_closed, fully_closed = overall_match.groups()
    setup_closed_bool = _parse_bool(setup_closed)
    hold_closed_bool = _parse_bool(hold_closed)
    return {
        "corners": corners,
        "overall_setup_wns": float(overall_setup_wns),
        "overall_hold_wns": float(overall_hold_wns),
        "worst_setup_corner": worst_setup_corner,
        "worst_hold_corner": worst_hold_corner,
        "setup_closed": setup_closed_bool,
        "hold_closed": hold_closed_bool,
        "fully_closed": _parse_bool(fully_closed) or (setup_closed_bool and hold_closed_bool),
    }


def append_failure(
    context: dict[str, Any],
    *,
    run_tag: str,
    failure_phase: str,
    command: str,
    short_error: str,
    suspected_cause: str,
    notes: str,
) -> None:
    append_jsonl(
        META_DIR / "failure_log.jsonl",
        {
            "timestamp_utc": utc_now(),
            "design_key": context["design_key"],
            "stage": context["stage"],
            "arch": context["arch"],
            "P": context["P"],
            "failure_phase": failure_phase,
            "command": command,
            "source_files": context["manifest"]["explicit_verilog_files"],
            "include_dirs": context["manifest"]["explicit_include_dirs_ordered"],
            "defines": context["manifest"]["explicit_verilog_defines"],
            "run_tag": run_tag,
            "short_error": short_error,
            "suspected_cause": suspected_cause,
            "retryable": True,
            "notes": notes,
        },
    )


def baseline_record(context: dict[str, Any]) -> dict[str, Any]:
    final_metrics = context["final_metrics"]
    base_clock = float(context["manifest"].get("target_clock_ns", 10.0))

    setup_ws_items = [
        (key.split("corner:", 1)[1], float(value))
        for key, value in final_metrics.items()
        if key.startswith("timing__setup__ws__corner:")
    ]
    hold_ws_items = [
        (key.split("corner:", 1)[1], float(value))
        for key, value in final_metrics.items()
        if key.startswith("timing__hold__ws__corner:")
    ]

    if not setup_ws_items:
        raise RuntimeError(f"Missing setup worst-slack per-corner metrics for {context['design_key']}.")
    if not hold_ws_items:
        raise RuntimeError(f"Missing hold worst-slack per-corner metrics for {context['design_key']}.")

    worst_setup_corner, worst_setup_ws = min(setup_ws_items, key=lambda item: item[1])
    worst_hold_corner, worst_hold_ws = min(hold_ws_items, key=lambda item: item[1])
    setup_wns = worst_setup_ws if worst_setup_ws < 0 else 0.0
    hold_wns = worst_hold_ws if worst_hold_ws < 0 else 0.0

    return {
        "design_key": context["design_key"],
        "stage": context["stage"],
        "arch": context["arch"],
        "P": context["P"],
        "source_run_tag": context["resolved"]["run_tag"],
        "sweep_run_tag": context["resolved"]["run_tag"],
        "target_clock_ns": stable_float_text(base_clock),
        "setup_wns": numeric_or_nan(setup_wns),
        "hold_wns": numeric_or_nan(hold_wns),
        "setup_closed": bool_text(setup_wns >= 0.0),
        "hold_closed": bool_text(hold_wns >= 0.0),
        "fully_closed": bool_text((setup_wns >= 0.0) and (hold_wns >= 0.0)),
        "worst_setup_corner": worst_setup_corner,
        "worst_hold_corner": worst_hold_corner,
        "analysis_method": "stage3_postroute_signoff_baseline",
        "source_report": rel_if_exists(stage4_step_dir(context["run_dir"]) / worst_setup_corner / "wns.max.rpt"),
        "notes": "Baseline timing point imported from the existing STAGE3 signoff reports at the frozen post-route netlist and parasitics.",
        "_worst_setup_ws": worst_setup_ws,
        "_worst_hold_ws": worst_hold_ws,
    }


def run_sta_sweep_point(
    context: dict[str, Any],
    *,
    stage4_run_tag: str,
    target_clock_ns: float,
) -> dict[str, Any]:
    design_key = context["design_key"]
    sweep_tag = f"{stage4_run_tag}__{design_key}__T{stable_float_text(target_clock_ns).replace('.', 'p')}ns"
    sweep_root = context["custom_reports_dir"] / "timing_sweep" / stage4_run_tag
    sweep_root.mkdir(parents=True, exist_ok=True)

    run_dir = context["run_dir"]
    step_dir = stage4_step_dir(run_dir)
    step_config = load_jsonish(step_dir / "config.json")
    design_name = context["manifest"]["top_module"]
    netlist_path = run_dir / "final" / "nl" / f"{design_name}.nl.v"
    base_sdc_path = run_dir / "final" / "sdc" / f"{design_name}.sdc"
    if not netlist_path.exists():
        raise FileNotFoundError(f"Missing final netlist for {design_key}: {netlist_path}")
    if not base_sdc_path.exists():
        raise FileNotFoundError(f"Missing final SDC for {design_key}: {base_sdc_path}")

    corner_names = collect_corner_names(step_dir)
    libs_by_corner = {corner: map_corner_to_libs(step_config, corner) for corner in corner_names}
    spef_by_corner = {corner: map_corner_to_spef(run_dir, design_name, corner) for corner in corner_names}

    sweep_sdc_path = sweep_root / f"{design_key}__T{stable_float_text(target_clock_ns).replace('.', 'p')}ns.sdc"
    sweep_tcl_path = sweep_root / f"{design_key}__T{stable_float_text(target_clock_ns).replace('.', 'p')}ns.tcl"
    sweep_log_path = sweep_root / f"{design_key}__T{stable_float_text(target_clock_ns).replace('.', 'p')}ns.log"
    sweep_summary_path = sweep_root / f"{design_key}__T{stable_float_text(target_clock_ns).replace('.', 'p')}ns.summary.json"

    sweep_sdc = build_sweep_sdc(base_sdc_path.read_text(encoding="utf-8"), target_clock_ns)
    write_text(sweep_sdc_path, sweep_sdc)
    write_text(
        sweep_tcl_path,
        render_sta_tcl(
            design_name=design_name,
            netlist_path=netlist_path,
            sdc_path=sweep_sdc_path,
            libs_by_corner=libs_by_corner,
            spef_by_corner=spef_by_corner,
        ),
    )

    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(
        ["sta", "-no_splash", "-exit", str(sweep_tcl_path)],
        cwd=REPO_ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    write_text(sweep_log_path, proc.stdout + proc.stderr)
    if proc.returncode != 0:
        append_failure(
            context,
            run_tag=sweep_tag,
            failure_phase="timing_sweep",
            command=f"sta -no_splash -exit {rel(sweep_tcl_path)}",
            short_error=(proc.stderr.strip().splitlines() or proc.stdout.strip().splitlines() or ["STA sweep failed"])[0],
            suspected_cause="Post-route STA replay did not complete successfully; inspect the sweep log for details.",
            notes="This failure occurred during STAGE4 post-route timing sweep replay, not during a new OpenLane PnR run.",
        )
        raise RuntimeError(f"STA sweep failed for {design_key} at {target_clock_ns} ns.")

    summary = parse_sta_output(proc.stdout)
    summary_payload = {
        "design_key": design_key,
        "target_clock_ns": target_clock_ns,
        "source_run_tag": context["resolved"]["run_tag"],
        "sweep_run_tag": sweep_tag,
        "analysis_method": "postroute_sta_replay_with_existing_netlist_sdc_spef",
        "source_netlist": rel(netlist_path),
        "source_sdc": rel(base_sdc_path),
        "generated_sdc": rel(sweep_sdc_path),
        "generated_tcl": rel(sweep_tcl_path),
        "log_path": rel(sweep_log_path),
        **summary,
    }
    write_json(sweep_summary_path, summary_payload)
    return {
        "design_key": context["design_key"],
        "stage": context["stage"],
        "arch": context["arch"],
        "P": context["P"],
        "source_run_tag": context["resolved"]["run_tag"],
        "sweep_run_tag": sweep_tag,
        "target_clock_ns": stable_float_text(target_clock_ns),
        "setup_wns": numeric_or_nan(summary["overall_setup_wns"]),
        "hold_wns": numeric_or_nan(summary["overall_hold_wns"]),
        "setup_closed": bool_text(summary["setup_closed"]),
        "hold_closed": bool_text(summary["hold_closed"]),
        "fully_closed": bool_text(summary["fully_closed"]),
        "worst_setup_corner": summary["worst_setup_corner"],
        "worst_hold_corner": summary["worst_hold_corner"],
        "analysis_method": "postroute_sta_replay_with_existing_netlist_sdc_spef",
        "source_report": rel(sweep_summary_path),
        "notes": "Actual STA replay at a new target clock using the frozen post-route netlist, original parasitics, and a generated SDC clone.",
    }


def collect_sweep_rows_for_design(context: dict[str, Any], stage4_run_tag: str) -> tuple[list[dict[str, Any]], float]:
    rows: list[dict[str, Any]] = []
    baseline = baseline_record(context)
    rows.append(baseline)

    baseline_clock = float(baseline["target_clock_ns"])
    predicted_threshold = max(0.25, baseline_clock - float(baseline["_worst_setup_ws"]))
    low = max(0.25, floor_to_quarter(predicted_threshold))
    high = max(0.25, ceil_to_quarter(predicted_threshold))
    evaluated: dict[float, dict[str, Any]] = {baseline_clock: baseline}

    def evaluate(target: float) -> dict[str, Any]:
        rounded = round(target + 0.0, 6)
        if rounded not in evaluated:
            evaluated[rounded] = run_sta_sweep_point(context, stage4_run_tag=stage4_run_tag, target_clock_ns=rounded)
        return evaluated[rounded]

    def row_is_true(row: dict[str, Any], field: str) -> bool:
        return str(row[field]).strip().lower() == "true"

    if row_is_true(baseline, "fully_closed"):
        current = low
        current_row = evaluate(current)
        while row_is_true(current_row, "fully_closed") and current > 0.25:
            current = round(max(0.25, current - 0.25), 6)
            current_row = evaluate(current)
    else:
        low_row = evaluate(low)
        if row_is_true(low_row, "fully_closed"):
            while row_is_true(low_row, "fully_closed") and low > 0.25:
                low = round(max(0.25, low - 0.25), 6)
                low_row = evaluate(low)
        else:
            if row_is_true(low_row, "setup_closed") and not row_is_true(low_row, "hold_closed"):
                pass
            if math.isclose(high, low):
                high = round(low + 0.25, 6)
            else:
                high_row = evaluate(high)
                while True:
                    if row_is_true(high_row, "fully_closed"):
                        break
                    if row_is_true(high_row, "setup_closed") and not row_is_true(high_row, "hold_closed"):
                        break
                    if not row_is_true(high_row, "setup_closed"):
                        high = round(high + 0.25, 6)
                        high_row = evaluate(high)
                        if high > predicted_threshold + 5.0:
                            raise RuntimeError(f"Could not bracket a setup-passing timing point for {context['design_key']}.")
                        continue
                    break

    rows.extend(
        row
        for target, row in sorted(evaluated.items(), key=lambda item: item[0])
        if target != baseline_clock
    )

    closed_targets = sorted(
        float(row["target_clock_ns"])
        for row in rows
        if row["fully_closed"] == "true"
    )
    best_clock = closed_targets[0] if closed_targets else math.nan
    for row in rows:
        row.pop("_worst_setup_ws", None)
        row.pop("_worst_hold_ws", None)
    return rows, best_clock


def parse_power_report(path: Path) -> tuple[float, float, float, float]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    match = POWER_TOTAL_RE.search(text)
    if match is None:
        raise RuntimeError(f"Could not parse total power totals from {path}")
    internal, switching, leakage, total = match.groups()
    return float(internal), float(switching), float(leakage), float(total)


def collect_power_rows(contexts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for context in contexts:
        step_dir = stage4_step_dir(context["run_dir"])
        for corner in collect_corner_names(step_dir):
            power_path = step_dir / corner / "power.rpt"
            if not power_path.exists():
                rows.append(
                    {
                        "design_key": context["design_key"],
                        "source_run_tag": context["resolved"]["run_tag"],
                        "run_tag": context["resolved"]["run_tag"],
                        "corner": corner,
                        "internal_power": empty_numeric(),
                        "switching_power": empty_numeric(),
                        "leakage_power": empty_numeric(),
                        "total_power": empty_numeric(),
                        "source_report": unavailable(),
                        "notes": "Default power report was unavailable for this corner.",
                    }
                )
                continue
            internal, switching, leakage, total = parse_power_report(power_path)
            rows.append(
                {
                    "design_key": context["design_key"],
                    "source_run_tag": context["resolved"]["run_tag"],
                    "run_tag": context["resolved"]["run_tag"],
                    "corner": corner,
                    "internal_power": numeric_or_nan(internal),
                    "switching_power": numeric_or_nan(switching),
                    "leakage_power": numeric_or_nan(leakage),
                    "total_power": numeric_or_nan(total),
                    "source_report": rel(power_path),
                    "notes": "Default post-route power report from OpenLane/OpenSTA. This is not workload-equalized activity-injected dynamic power.",
                }
            )
    return rows


def compute_derived_rows(
    contexts: list[dict[str, Any]],
    timing_rows: list[dict[str, Any]],
    metrics_curated_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    best_clock_by_design: dict[str, float] = {}
    for row in timing_rows:
        if row["fully_closed"] != "true":
            continue
        design_key = row["design_key"]
        target = float(row["target_clock_ns"])
        current = best_clock_by_design.get(design_key)
        if current is None or target < current:
            best_clock_by_design[design_key] = target

    curated_by_design = {row["design_key"]: row for row in metrics_curated_rows if row["design_key"].startswith("core__")}
    rows: list[dict[str, Any]] = []
    for context in contexts:
        design_key = context["design_key"]
        curated = curated_by_design.get(design_key)
        if curated is None:
            raise RuntimeError(f"Missing metrics_curated row for {design_key}.")
        arch = context["arch"]
        p_value = context["P"]
        best_clock = best_clock_by_design.get(design_key)
        estimated_fmax = (1000.0 / best_clock) if best_clock and best_clock > 0 else math.nan

        if arch == "broadcast":
            result_bus_width_bits = 32 * p_value * p_value
            output_storage_bits = 8 * 8 * 32
            theoretical_block_cycles = p_value * p_value + 10
            theoretical_tile_cycles = ((8 / p_value) ** 2) * (p_value * p_value + 10)
            mac_phase_utilization_flow = math.nan
        else:
            result_bus_width_bits = 32 * p_value
            output_storage_bits = p_value * (32 * p_value + 10)
            theoretical_block_cycles = 3 * p_value + 9
            theoretical_tile_cycles = ((8 / p_value) ** 2) * (3 * p_value + 9)
            mac_phase_utilization_flow = 8 / (2 * p_value + 7)

        tile_per_second = (estimated_fmax * 1_000_000 / theoretical_tile_cycles) if math.isfinite(estimated_fmax) else math.nan
        mac_per_second = tile_per_second * 512 if math.isfinite(tile_per_second) else math.nan

        try:
            core_area = float(curated["core_area"])
        except (TypeError, ValueError):
            core_area = math.nan
        try:
            stdcell_area = float(curated["stdcell_area"])
        except (TypeError, ValueError):
            stdcell_area = math.nan

        throughput_per_core_area = mac_per_second / core_area if math.isfinite(mac_per_second) and core_area > 0 else math.nan
        throughput_per_stdcell_area = mac_per_second / stdcell_area if math.isfinite(mac_per_second) and stdcell_area > 0 else math.nan

        notes = []
        if not math.isfinite(estimated_fmax):
            notes.append("No fully closed sweep point was found; Fmax-dependent metrics are NaN.")
        if arch == "broadcast":
            notes.append("mac_phase_utilization_flow is not defined for broadcast and is reported as NaN.")
        rows.append(
            {
                "design_key": design_key,
                "stage": context["stage"],
                "arch": arch,
                "P": p_value,
                "source_run_tag": context["resolved"]["run_tag"],
                "result_bus_width_bits": result_bus_width_bits,
                "output_storage_bits": output_storage_bits,
                "theoretical_block_cycles": theoretical_block_cycles,
                "theoretical_tile_cycles": f"{theoretical_tile_cycles:.12g}",
                "mac_phase_utilization_flow": numeric_or_nan(mac_phase_utilization_flow),
                "best_clock_ns": numeric_or_nan(best_clock),
                "estimated_fmax_mhz": numeric_or_nan(estimated_fmax),
                "tile_per_second": numeric_or_nan(tile_per_second),
                "mac_per_second": numeric_or_nan(mac_per_second),
                "throughput_per_core_area": numeric_or_nan(throughput_per_core_area),
                "throughput_per_stdcell_area": numeric_or_nan(throughput_per_stdcell_area),
                "notes": " ".join(notes) if notes else "Derived from validated STAGE4 timing sweep plus STAGE3 area metrics.",
            }
        )
    return rows


def write_power_methodology() -> None:
    text = """# Power Methodology

- Scope: owner1-only core comparison under the current core-only experiment scope.
- Default power in `extracted/power_default.csv` is copied from the existing OpenLane/OpenSTA post-route reports at the frozen Stage 3 implementation state.
- Those numbers are traceable and useful for signoff context, but they are not a fair workload-equalized dynamic power comparison.

## Why No Activity-Injected Power Was Run In STAGE4

- The maintained cocotb harness in `sim/owner1/Makefile` and `tests/owner1/test_gemm_core.py` targets the flow-style `rtl/owner1/` source tree and `rtl/include/accel.vh`.
- Broadcast OpenLane runs use `rtl/owner1old/` plus generated wrapper-local shims for `mac_array_pxp` and `gemm_core`, so the simulation source tree and synthesized hierarchy are not yet symmetric across the two architectures.
- The current owner1 testbench also does not provide a standardized VCD/SAIF dump path that is already frozen across simulators, P values, and both architectures.

## Required Conditions Before Fair Activity Power

- A common, architecture-neutral testbench or wrapper contract for both broadcast and flow core implementations.
- Stable instance-name mapping from the simulation hierarchy to the synthesized/post-route design hierarchy.
- A frozen waveform export recipe that is identical across all compared design points.
- A documented annotation path from VCD/SAIF into the same post-route timing/power context used by OpenLane signoff.

## Current Recommendation

- Treat `power_default.csv` as default tool-reported power only.
- Do not interpret it as fair dynamic power under a shared workload.
- Use `scripts/run_power_with_activity.py` only as a methodology skeleton until the hierarchy and waveform prerequisites above are satisfied.
"""
    write_text(CMP_DIR / "notes" / "power_methodology.md", text)


def write_activity_script() -> None:
    text = """#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--design-key", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    record = {
        "design_key": args.design_key,
        "status": "blocked",
        "reason": [
            "STAGE4 did not authorize automatic activity-power execution yet.",
            "The current cocotb harness is flow-oriented and does not yet provide a frozen, architecture-neutral VCD/SAIF contract.",
            "Broadcast OpenLane runs use generated shim RTL, so hierarchy mapping into post-route power annotation is not yet symmetric.",
        ],
        "next_requirements": [
            "freeze a shared waveform dump recipe",
            "freeze hierarchy mapping from simulation to post-route netlist",
            "validate the same workload on both broadcast and flow core implementations",
        ],
    }

    (out_dir / "activity_power_blocked.json").write_text(json.dumps(record, indent=2) + "\\n", encoding="utf-8")
    print(json.dumps(record))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""
    write_text(CMP_DIR / "scripts" / "run_power_with_activity.py", text)
    os.chmod(CMP_DIR / "scripts" / "run_power_with_activity.py", 0o755)


def copy_if_exists(src: Path, dst: Path) -> None:
    if not src.exists():
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(src, dst)
    else:
        shutil.copy2(src, dst)


def snapshot_stage4_outputs(
    rtl_identity: dict[str, Any],
    stage4_run_tag: str,
    contexts: list[dict[str, Any]],
) -> str:
    snapshot_tag = str(rtl_identity.get("snapshot_tag", "owner1_rtl_unlabeled"))
    batch_dir = CMP_DIR / "snapshots" / snapshot_tag / "stage4" / f"_batch__{stage4_run_tag}"
    batch_dir.mkdir(parents=True, exist_ok=True)

    write_json(batch_dir / "rtl_identity.json", rtl_identity)
    copy_if_exists(META_DIR / "stage4_toolchain_probe.json", batch_dir / "meta" / "stage4_toolchain_probe.json")
    copy_if_exists(CMP_DIR / "notes" / "stage_4_summary.md", batch_dir / "notes" / "stage_4_summary.md")
    copy_if_exists(CMP_DIR / "notes" / "power_methodology.md", batch_dir / "notes" / "power_methodology.md")
    copy_if_exists(CMP_DIR / "scripts" / "run_power_with_activity.py", batch_dir / "refs" / "run_power_with_activity.py")

    extracted_dir = CMP_DIR / "extracted"
    core_only_dir = batch_dir / "extracted_core_only"
    core_only_dir.mkdir(parents=True, exist_ok=True)
    for name in ("timing_sweep.csv", "power_default.csv", "derived_analytic_metrics.csv"):
        src = extracted_dir / name
        if not src.exists():
            continue
        with src.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            rows = list(reader)
            fieldnames = list(reader.fieldnames or [])
        filtered = [row for row in rows if row.get("design_key", "").startswith("core__")]
        with (core_only_dir / name).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            for row in filtered:
                writer.writerow(row)

    for context in contexts:
        design_key = context["design_key"]
        design_dir = batch_dir / "designs" / design_key
        design_dir.mkdir(parents=True, exist_ok=True)
        timing_src = context["custom_reports_dir"] / "timing_sweep" / stage4_run_tag
        if timing_src.exists():
            copy_if_exists(timing_src, design_dir / "timing_sweep")
        power_step_dir = stage4_step_dir(context["run_dir"])
        copy_if_exists(power_step_dir, design_dir / "stage3_postroute_power_reports")
        write_json(
            design_dir / "source_context.json",
            {
                "design_key": design_key,
                "source_run_tag": context["resolved"]["run_tag"],
                "stage4_run_tag": stage4_run_tag,
                "stage3_artifact_dir": rel(context["artifact_dir"]),
                "stage3_run_dir": rel(context["run_dir"]),
                "timing_sweep_dir": rel(timing_src) if timing_src.exists() else unavailable(),
                "notes": [
                    "This snapshot directory preserves the STAGE4 timing sweep and default-power inputs for the current owner1 RTL baseline.",
                    "Canonical extracted CSVs may be replaced by later reruns, but this snapshot keeps the current batch separated from older residual outputs.",
                ],
            },
        )

    write_text(
        batch_dir / "notes" / "snapshot_scope.md",
        "\n".join(
            [
                "# Stage4 Snapshot Scope",
                "",
                f"- Snapshot tag: `{snapshot_tag}`",
                f"- Batch run tag: `{stage4_run_tag}`",
                "- This snapshot contains only the current core STAGE4 outputs for the current owner1 RTL baseline.",
                "- Historical array outputs and older unlabeled or differently tagged outputs remain outside this snapshot.",
                "",
            ]
        ),
    )
    return rel(batch_dir)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--design-key", action="append", default=[])
    parser.add_argument("--run-tag", default=None)
    args = parser.parse_args()

    ensure_tmp_env()
    selected = set(args.design_key) if args.design_key else None
    contexts = select_successful_core_contexts(selected)
    if not contexts:
        raise RuntimeError("STAGE4 is blocked because there are no successful core implementation runs to sweep.")

    rtl_identity = load_current_owner1_rtl_identity()
    rtl_snapshot_tag = str(rtl_identity.get("snapshot_tag", "owner1_rtl_unlabeled"))
    stage4_run_tag = args.run_tag or f"stage4_core__{rtl_snapshot_tag}__{utc_now().replace(':', '').replace('-', '')}"
    toolchain_probe = detect_toolchain()
    write_json(META_DIR / "stage4_toolchain_probe.json", toolchain_probe)
    if shutil.which("sta") is None:
        raise RuntimeError("STAGE4 timing sweep requires the 'sta' executable in PATH. Use the native Stage 4 runner.")

    flow_freeze = load_jsonish(META_DIR / "flow_freeze.json")
    flow_freeze["stage4_timing_sweep"] = {
        "scope": "owner1_core_only",
        "rtl_snapshot_tag": rtl_snapshot_tag,
        "owner1_rtl_hashes": rtl_identity.get("owner1_rtl_hashes", {}),
        "method": "postroute_sta_replay_with_existing_netlist_sdc_spef",
        "baseline_clock_ns": 10.0,
        "coarse_estimation": "worst setup slack from STAGE3 signoff metrics",
        "fine_validation_step_ns": 0.25,
        "notes": [
            "STAGE4 timing sweep reuses the frozen STAGE3 post-route implementation and does not rerun PnR.",
            "Sweep closure is validated with actual OpenSTA replays around the predicted threshold for each design point.",
        ],
    }
    flow_freeze["stage4_default_power"] = {
        "method": "parse_existing_openlane_postroute_power_reports",
        "label": "default_tool_report_only",
    }
    write_json(META_DIR / "flow_freeze.json", flow_freeze)

    timing_rows: list[dict[str, Any]] = []
    best_clock_by_design: dict[str, float] = {}
    for context in contexts:
        design_rows, best_clock = collect_sweep_rows_for_design(context, stage4_run_tag)
        timing_rows.extend(design_rows)
        best_clock_by_design[context["design_key"]] = best_clock

    timing_sweep_path = CMP_DIR / "extracted" / "timing_sweep.csv"
    write_csv(
        timing_sweep_path,
        TIMING_SWEEP_FIELDS,
        keep_other_stages(load_existing_rows(timing_sweep_path), "core") + timing_rows,
    )

    power_rows = collect_power_rows(contexts)
    power_default_path = CMP_DIR / "extracted" / "power_default.csv"
    write_csv(
        power_default_path,
        POWER_DEFAULT_FIELDS,
        keep_other_stages(load_existing_rows(power_default_path), "core") + power_rows,
    )

    metrics_curated_path = CMP_DIR / "extracted" / "metrics_curated.csv"
    metrics_curated_rows = load_existing_rows(metrics_curated_path)
    derived_rows = compute_derived_rows(contexts, timing_rows, metrics_curated_rows)
    derived_path = CMP_DIR / "extracted" / "derived_analytic_metrics.csv"
    write_csv(
        derived_path,
        DERIVED_FIELDS,
        keep_other_stages(load_existing_rows(derived_path), "core") + derived_rows,
    )

    write_activity_script()
    write_power_methodology()
    batch_snapshot_dir = snapshot_stage4_outputs(rtl_identity, stage4_run_tag, contexts)

    closed_count = sum(1 for value in best_clock_by_design.values() if math.isfinite(value))
    summary_lines = [
        "# STAGE4 Summary",
        "",
        f"- Timestamp: {utc_now()}",
        f"- RTL snapshot tag: `{rtl_snapshot_tag}`",
        f"- Run tag: `{stage4_run_tag}`",
        f"- Scope: owner1-only core timing sweep on the 8 successful core design points.",
        f"- Swept design points: {len(contexts)}",
        f"- Sweep records written: {len([row for row in timing_rows if row['design_key'].startswith('core__')])}",
        f"- Fully closed design points with validated best clock: {closed_count}",
        "- Timing sweep method: actual post-route OpenSTA replays around the threshold predicted from STAGE3 setup slack.",
        "- Default power method: parsed from existing OpenLane/OpenSTA power reports at the frozen STAGE3 implementation state.",
        "- Activity power execution: not run; methodology and blocker skeleton were written instead.",
        f"- Snapshot copy for this current owner1 RTL batch: `{batch_snapshot_dir}`",
    ]
    write_text(CMP_DIR / "notes" / "stage_4_summary.md", "\n".join(summary_lines) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
