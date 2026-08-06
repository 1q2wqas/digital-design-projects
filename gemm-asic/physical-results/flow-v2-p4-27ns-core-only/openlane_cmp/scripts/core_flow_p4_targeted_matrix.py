#!/usr/bin/env python3

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from olcmp_common import CMP_DIR, REPO_ROOT, rel, write_csv, write_json, write_text


DESIGN_KEY = "core__flow__P4"
CONFIG_DIR = CMP_DIR / "configs" / DESIGN_KEY
OVERLAY_PATH = CONFIG_DIR / "clean_baseline_overlay.json"
TRIAL_DIR = CONFIG_DIR / "closure_trials"
TRIAL_SUMMARY_PATH = CMP_DIR / "extracted" / "core_flow_p4_targeted_trials.csv"
TRIAL_LOG_PATH = CMP_DIR / "notes" / "core_flow_p4_targeted_closure_log.md"
DIAGNOSIS_PATH = CMP_DIR / "extracted" / "core_flow_p4_tail_diagnosis.json"
RESOLVED_PATH = CMP_DIR / "artifacts" / "core" / "flow" / "P4" / "resolved.json"
METRICS_PATH = CMP_DIR / "extracted" / "metrics_curated.csv"
SIGNOFF_PATH = CMP_DIR / "extracted" / "signoff_summary.csv"
PRIMARY_ANCHOR = "clean_core_flow_p4_direct_24p25_finalpush_20260427T044247Z"
DEFAULT_MIN_LEGAL_DENSITY_PCT = 42

BASE_PROFILE = {
    "RUN_POST_CTS_RESIZER_TIMING": True,
    "RUN_POST_GRT_RESIZER_TIMING": True,
    "RUN_POST_GRT_DESIGN_REPAIR": True,
    "PL_RESIZER_ALLOW_SETUP_VIOS": True,
    "GRT_RESIZER_ALLOW_SETUP_VIOS": True,
    "PL_RESIZER_SETUP_SLACK_MARGIN": 0.1,
    "GRT_RESIZER_SETUP_SLACK_MARGIN": 0.1,
    "RUN_HEURISTIC_DIODE_INSERTION": True,
    "DIODE_ON_PORTS": "in",
    "RUN_ANTENNA_REPAIR": True,
    "GRT_ANTENNA_ITERS": 10,
    "GRT_ANTENNA_MARGIN": 50,
    "DESIGN_REPAIR_MAX_WIRE_LENGTH": 800,
    "PL_WIRE_LENGTH_COEF": 0.1,
}

TRIAL_FIELDS = [
    "trial_index",
    "run_tag",
    "variant_label",
    "clock_ns",
    "density_pct",
    "hold_margin",
    "hold_buffer_pct",
    "wire_length",
    "slew_pct",
    "cap_pct",
    "status",
    "valid_variable_recognition",
    "setup_wns",
    "hold_wns",
    "max_cap_violations",
    "max_slew_violations",
    "antenna_count",
    "tr_drc_count",
    "magic_drc_count",
    "klayout_drc_count",
    "lvs_pass",
    "clean",
    "resolved_json",
    "overlay_snapshot",
    "recognition_json",
    "notes",
]


def utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def bool_text(value: bool) -> str:
    return "true" if value else "false"


def unavailable() -> str:
    return "unavailable"


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def read_overlay() -> dict[str, Any]:
    if not OVERLAY_PATH.exists():
        raise FileNotFoundError(f"Missing clean-baseline overlay: {OVERLAY_PATH}")
    overlay = load_json(OVERLAY_PATH)
    if not isinstance(overlay, dict):
        raise RuntimeError(f"Overlay must be a JSON object: {OVERLAY_PATH}")
    return overlay


def write_overlay(overlay: dict[str, Any]) -> None:
    write_json(OVERLAY_PATH, overlay)


def base_trial(
    *,
    trial_index: int,
    clock_ns: float,
    density_pct: int,
    hold_margin: float,
    hold_buffer_pct: int,
    wire_length: int,
    slew_pct: int,
    cap_pct: int,
    variant_label: str,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    profile = dict(BASE_PROFILE)
    profile.update(
        {
            "PL_TARGET_DENSITY_PCT": density_pct,
            "PL_RESIZER_HOLD_SLACK_MARGIN": hold_margin,
            "GRT_RESIZER_HOLD_SLACK_MARGIN": hold_margin,
            "PL_RESIZER_HOLD_MAX_BUFFER_PCT": hold_buffer_pct,
            "GRT_RESIZER_HOLD_MAX_BUFFER_PCT": hold_buffer_pct,
            "GRT_DESIGN_REPAIR_MAX_WIRE_LENGTH": wire_length,
            "GRT_DESIGN_REPAIR_MAX_SLEW_PCT": slew_pct,
            "GRT_DESIGN_REPAIR_MAX_CAP_PCT": cap_pct,
        }
    )
    if extra:
        profile.update(extra)
    return {
        "trial_index": trial_index,
        "variant_label": variant_label,
        "clean_target_clock_ns": clock_ns,
        "closure_profile": profile,
        "trial_parameters": {
            "clock_ns": clock_ns,
            "density_pct": density_pct,
            "hold_margin": hold_margin,
            "hold_buffer_pct": hold_buffer_pct,
            "wire_length": wire_length,
            "slew_pct": slew_pct,
            "cap_pct": cap_pct,
        },
    }


def diagnosis_branch() -> str:
    if not DIAGNOSIS_PATH.exists():
        return "internal_density40"
    diagnosis = load_json(DIAGNOSIS_PATH)
    return str(diagnosis.get("recommended_branch") or "internal_density40")


def parse_density_pct(text: str) -> int | None:
    try:
        value = float(text)
    except ValueError:
        return None
    if value <= 1.5:
        value *= 100.0
    return int(math.ceil(value - 1e-9))


def suggested_density_pct_from_log(log_path: Path) -> int | None:
    text = log_path.read_text(encoding="utf-8", errors="ignore")
    if "GPL-0302" not in text:
        return None
    match = re.search(r"Suggested target density:\s*([0-9.]+)", text)
    if not match:
        return None
    return parse_density_pct(match.group(1))


def minimum_legal_density_pct() -> int:
    candidates = [DEFAULT_MIN_LEGAL_DENSITY_PCT]
    runs_dir = CONFIG_DIR / "runs"
    if runs_dir.exists():
        for log_path in runs_dir.glob("*/23-openroad-globalplacementskipio/openroad-globalplacementskipio.log"):
            suggested = suggested_density_pct_from_log(log_path)
            if suggested is not None:
                candidates.append(suggested)
    return max(candidates)


def legal_density_pct(requested_density_pct: int) -> int:
    return max(requested_density_pct, minimum_legal_density_pct())


def trial_spec(trial_index: int) -> dict[str, Any] | None:
    low_density_pct = legal_density_pct(40)
    fixed = {
        1: base_trial(
            trial_index=1,
            clock_ns=24.75,
            density_pct=50,
            hold_margin=0.35,
            hold_buffer_pct=80,
            wire_length=75,
            slew_pct=30,
            cap_pct=20,
            variant_label="hold_first_slew_overrepair_t1",
        ),
        2: base_trial(
            trial_index=2,
            clock_ns=25.00,
            density_pct=50,
            hold_margin=0.35,
            hold_buffer_pct=80,
            wire_length=75,
            slew_pct=30,
            cap_pct=20,
            variant_label="hold_first_slew_overrepair_t2",
        ),
        3: base_trial(
            trial_index=3,
            clock_ns=24.75,
            density_pct=45,
            hold_margin=0.50,
            hold_buffer_pct=100,
            wire_length=60,
            slew_pct=50,
            cap_pct=20,
            variant_label="combined_closure_seeking_t3",
        ),
        4: base_trial(
            trial_index=4,
            clock_ns=25.00,
            density_pct=45,
            hold_margin=0.50,
            hold_buffer_pct=100,
            wire_length=60,
            slew_pct=50,
            cap_pct=20,
            variant_label="combined_closure_seeking_t4",
        ),
    }
    if trial_index in fixed:
        return fixed[trial_index]

    branch = diagnosis_branch()
    if branch == "synthesis_high_fanout":
        if trial_index == 5:
            return base_trial(
                trial_index=5,
                clock_ns=25.00,
                density_pct=45,
                hold_margin=0.50,
                hold_buffer_pct=100,
                wire_length=60,
                slew_pct=50,
                cap_pct=20,
                variant_label="synthesis-flow clean-baseline variant fanout6_delay1",
                extra={"MAX_FANOUT_CONSTRAINT": 6, "SYNTH_STRATEGY": "DELAY 1"},
            )
        if trial_index == 6:
            return base_trial(
                trial_index=6,
                clock_ns=25.00,
                density_pct=45,
                hold_margin=0.50,
                hold_buffer_pct=100,
                wire_length=60,
                slew_pct=50,
                cap_pct=20,
                variant_label="synthesis-flow clean-baseline variant fanout4_delay2",
                extra={"MAX_FANOUT_CONSTRAINT": 4, "SYNTH_STRATEGY": "DELAY 2"},
            )
        return None

    if branch == "output_port_sdc":
        if trial_index == 5:
            return base_trial(
                trial_index=5,
                clock_ns=25.00,
                density_pct=45,
                hold_margin=0.50,
                hold_buffer_pct=100,
                wire_length=60,
                slew_pct=50,
                cap_pct=20,
                variant_label="output_port_pnr_sdc_overconstraint",
                extra={
                    "CORE_FLOW_P4_SPLIT_PNR_SIGNOFF_SDC": True,
                    "CORE_FLOW_P4_PNR_MAX_TRANSITION": 0.60,
                },
            )
        if trial_index == 6:
            return base_trial(
                trial_index=6,
                clock_ns=25.00,
                density_pct=low_density_pct,
                hold_margin=0.50,
                hold_buffer_pct=100,
                wire_length=60,
                slew_pct=50,
                cap_pct=20,
                variant_label=f"output_port_pnr_sdc_overconstraint_density{low_density_pct}",
                extra={
                    "CORE_FLOW_P4_SPLIT_PNR_SIGNOFF_SDC": True,
                    "CORE_FLOW_P4_PNR_MAX_TRANSITION": 0.60,
                },
            )
        return None

    if trial_index == 5:
        return base_trial(
            trial_index=5,
            clock_ns=24.75,
            density_pct=low_density_pct,
            hold_margin=0.50,
            hold_buffer_pct=100,
            wire_length=60,
            slew_pct=50,
            cap_pct=20,
            variant_label=f"internal_density{low_density_pct}_t5",
        )
    if trial_index == 6:
        return base_trial(
            trial_index=6,
            clock_ns=25.00,
            density_pct=low_density_pct,
            hold_margin=0.50,
            hold_buffer_pct=100,
            wire_length=60,
            slew_pct=50,
            cap_pct=20,
            variant_label=f"internal_density{low_density_pct}_t6",
        )
    if trial_index == 7:
        return base_trial(
            trial_index=7,
            clock_ns=25.50,
            density_pct=low_density_pct,
            hold_margin=0.75,
            hold_buffer_pct=100,
            wire_length=60,
            slew_pct=50,
            cap_pct=20,
            variant_label=f"internal_density{low_density_pct}_near_clean_hold075_t7",
        )
    if trial_index == 8:
        return base_trial(
            trial_index=8,
            clock_ns=26.00,
            density_pct=low_density_pct,
            hold_margin=1.00,
            hold_buffer_pct=100,
            wire_length=60,
            slew_pct=50,
            cap_pct=20,
            variant_label=f"internal_density{low_density_pct}_near_clean_hold100_t8",
        )
    if trial_index == 9:
        return base_trial(
            trial_index=9,
            clock_ns=26.00,
            density_pct=low_density_pct,
            hold_margin=0.55,
            hold_buffer_pct=100,
            wire_length=60,
            slew_pct=50,
            cap_pct=20,
            variant_label=f"internal_density{low_density_pct}_setup_protected_hold055_t9",
            extra={
                "PL_RESIZER_ALLOW_SETUP_VIOS": False,
                "GRT_RESIZER_ALLOW_SETUP_VIOS": False,
            },
        )
    if trial_index == 10:
        return base_trial(
            trial_index=10,
            clock_ns=26.50,
            density_pct=low_density_pct,
            hold_margin=0.55,
            hold_buffer_pct=100,
            wire_length=60,
            slew_pct=50,
            cap_pct=20,
            variant_label=f"internal_density{low_density_pct}_setup_protected_hold055_t10",
            extra={
                "PL_RESIZER_ALLOW_SETUP_VIOS": False,
                "GRT_RESIZER_ALLOW_SETUP_VIOS": False,
            },
        )
    if trial_index == 11:
        return base_trial(
            trial_index=11,
            clock_ns=26.50,
            density_pct=low_density_pct,
            hold_margin=0.60,
            hold_buffer_pct=100,
            wire_length=60,
            slew_pct=50,
            cap_pct=20,
            variant_label=f"internal_density{low_density_pct}_setup_protected_hold060_t11",
            extra={
                "PL_RESIZER_ALLOW_SETUP_VIOS": False,
                "GRT_RESIZER_ALLOW_SETUP_VIOS": False,
            },
        )
    if trial_index == 12:
        return base_trial(
            trial_index=12,
            clock_ns=27.00,
            density_pct=low_density_pct,
            hold_margin=0.65,
            hold_buffer_pct=100,
            wire_length=60,
            slew_pct=50,
            cap_pct=20,
            variant_label=f"internal_density{low_density_pct}_setup_protected_hold065_t12",
            extra={
                "PL_RESIZER_ALLOW_SETUP_VIOS": False,
                "GRT_RESIZER_ALLOW_SETUP_VIOS": False,
            },
        )
    return None


def create_run_tag(trial_index: int, spec: dict[str, Any]) -> str:
    clock = str(spec["clean_target_clock_ns"]).replace(".", "p")
    return f"clean_core_flow_p4_targeted_t{trial_index}_{clock}_{utc_stamp()}"


def write_trial(trial_index: int, run_tag: str | None = None) -> dict[str, Any]:
    spec = trial_spec(trial_index)
    if spec is None:
        raise SystemExit(f"No targeted trial spec remains for trial_index={trial_index}")
    run_tag = run_tag or create_run_tag(trial_index, spec)

    overlay = read_overlay()
    overlay["enabled"] = True
    overlay["design_key"] = DESIGN_KEY
    overlay["top_module"] = "gemm_core"
    overlay["primary_anchor_run_tag"] = PRIMARY_ANCHOR
    overlay["clean_target_clock_ns"] = spec["clean_target_clock_ns"]
    overlay["closure_profile"] = spec["closure_profile"]
    overlay["targeted_closure_trial"] = {
        "trial_index": trial_index,
        "run_tag": run_tag,
        "variant_label": spec["variant_label"],
        "parameters": spec["trial_parameters"],
        "branch": diagnosis_branch(),
        "notes": [
            "Trial 3/4 are combined closure-seeking trials, not single-factor attribution trials.",
            "RTL is intentionally untouched; only Flow/SDC/config/floorplan knobs are changed.",
        ],
    }
    if spec["closure_profile"].get("MAX_FANOUT_CONSTRAINT") or spec["closure_profile"].get("SYNTH_STRATEGY"):
        overlay["targeted_closure_trial"]["variant_class"] = "synthesis-flow clean-baseline variant"

    write_overlay(overlay)
    TRIAL_DIR.mkdir(parents=True, exist_ok=True)
    snapshot = TRIAL_DIR / f"{run_tag}_overlay.json"
    write_json(snapshot, overlay)
    append_log(
        [
            f"## Trial {trial_index}: `{run_tag}`",
            "",
            f"- Variant: `{spec['variant_label']}`",
            f"- Clock: `{spec['clean_target_clock_ns']}` ns",
            f"- Overlay snapshot: `{rel(snapshot)}`",
            "",
        ]
    )
    result = {"trial_index": trial_index, "run_tag": run_tag, "overlay_snapshot": rel(snapshot), **spec}
    print(json.dumps(result, indent=2))
    return result


def append_log(lines: list[str]) -> None:
    TRIAL_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with TRIAL_LOG_PATH.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines).rstrip() + "\n")


def as_float(value: str | None, default: float = math.nan) -> float:
    if value in (None, "", "nan", "NaN", unavailable()):
        return default
    return float(value)


def as_int(value: str | None) -> int:
    if value in (None, "", "nan", "NaN", unavailable()):
        return 0
    return int(float(value))


def row_for_design(path: Path, run_tag: str) -> dict[str, str]:
    for row in load_rows(path):
        if row.get("design_key") == DESIGN_KEY and row.get("run_tag") == run_tag:
            return row
    return {}


def run_path_from_resolved(resolved: dict[str, Any]) -> Path:
    run_dir_text = resolved.get("run_dir") or resolved.get("planned_run_dir")
    if not run_dir_text:
        raise RuntimeError("resolved.json did not include run_dir or planned_run_dir")
    path = Path(run_dir_text)
    return path if path.is_absolute() else REPO_ROOT / path


def find_step_config_hits(run_path: Path, key: str) -> list[str]:
    hits: list[str] = []
    for config_path in sorted(run_path.glob("*-*/config.json")):
        try:
            data = load_json(config_path)
        except Exception:
            continue
        if key in data:
            hits.append(rel(config_path))
    return hits


def find_log_hits(run_path: Path, key: str) -> list[str]:
    patterns = {
        "GRT_DESIGN_REPAIR_MAX_WIRE_LENGTH": ("max_wire_length", "repair_design_postgrt.tcl"),
        "GRT_DESIGN_REPAIR_MAX_SLEW_PCT": ("slew_margin", "repair_design_postgrt.tcl"),
        "GRT_DESIGN_REPAIR_MAX_CAP_PCT": ("cap_margin", "repair_design_postgrt.tcl"),
        "PL_RESIZER_HOLD_SLACK_MARGIN": ("hold", "openroad-resizertimingpostcts.log"),
        "GRT_RESIZER_HOLD_SLACK_MARGIN": ("hold", "openroad-resizertimingpostgrt.log"),
        "PL_RESIZER_HOLD_MAX_BUFFER_PCT": ("Inserted", "openroad-resizertimingpostcts.log"),
        "GRT_RESIZER_HOLD_MAX_BUFFER_PCT": ("Inserted", "openroad-resizertimingpostgrt.log"),
        "PL_RESIZER_ALLOW_SETUP_VIOS": ("setup", "openroad-resizertimingpostcts.log"),
        "GRT_RESIZER_ALLOW_SETUP_VIOS": ("setup", "openroad-resizertimingpostgrt.log"),
        "MAX_FANOUT_CONSTRAINT": ("fanout", "yosys"),
        "SYNTH_STRATEGY": ("DELAY", "yosys"),
    }
    needle, filename_token = patterns.get(key, (key, ""))
    hits: list[str] = []
    if filename_token.endswith(".tcl"):
        script = Path("/home/haoyu/openlane2/openlane/scripts/openroad") / filename_token
        if script.exists() and needle in script.read_text(encoding="utf-8", errors="ignore"):
            hits.append(str(script))
    for log_path in sorted(run_path.glob("*-*/*.log")):
        if filename_token and filename_token not in log_path.name and filename_token not in log_path.parent.name:
            continue
        text = log_path.read_text(encoding="utf-8", errors="ignore")
        if needle in text or key in text:
            hits.append(rel(log_path))
    return hits


def requested_variables(overlay: dict[str, Any]) -> dict[str, Any]:
    profile = dict(overlay.get("closure_profile") or {})
    variables = {
        "CLOCK_PERIOD": overlay.get("clean_target_clock_ns"),
        **profile,
    }
    return {
        key: value
        for key, value in variables.items()
        if key
        in {
            "CLOCK_PERIOD",
            "PL_TARGET_DENSITY_PCT",
            "PL_RESIZER_HOLD_SLACK_MARGIN",
            "GRT_RESIZER_HOLD_SLACK_MARGIN",
            "PL_RESIZER_ALLOW_SETUP_VIOS",
            "GRT_RESIZER_ALLOW_SETUP_VIOS",
            "PL_RESIZER_HOLD_MAX_BUFFER_PCT",
            "GRT_RESIZER_HOLD_MAX_BUFFER_PCT",
            "GRT_DESIGN_REPAIR_MAX_WIRE_LENGTH",
            "GRT_DESIGN_REPAIR_MAX_SLEW_PCT",
            "GRT_DESIGN_REPAIR_MAX_CAP_PCT",
            "MAX_FANOUT_CONSTRAINT",
            "SYNTH_STRATEGY",
        }
    }


def update_resolved_with_trial(resolved: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    trial = overlay.get("targeted_closure_trial") or {}
    resolved["targeted_closure_trial"] = trial
    resolved["targeted_closure_requested_variables"] = requested_variables(overlay)
    write_json(RESOLVED_PATH, resolved)
    try:
        run_path = run_path_from_resolved(resolved)
        write_json(run_path / "targeted_closure_resolved_snapshot.json", resolved)
    except Exception:
        pass
    return resolved


def variable_recognition(run_tag: str, run_path: Path, resolved: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    variables = requested_variables(overlay)
    resolved_variables = resolved.get("targeted_closure_requested_variables") or {}
    checks: dict[str, Any] = {}
    all_valid = True
    for key, value in variables.items():
        present_in_resolved = key in resolved_variables and str(resolved_variables.get(key)) == str(value)
        config_hits = find_step_config_hits(run_path, key)
        log_hits = find_log_hits(run_path, key)
        config_consumed = bool(config_hits)
        downstream_consumed = bool(log_hits) or key in {
            "CLOCK_PERIOD",
            "PL_TARGET_DENSITY_PCT",
            "RUN_POST_CTS_RESIZER_TIMING",
            "RUN_POST_GRT_RESIZER_TIMING",
        }
        valid = present_in_resolved and config_consumed and downstream_consumed
        all_valid = all_valid and valid
        checks[key] = {
            "requested_value": value,
            "present_in_resolved": present_in_resolved,
            "config_hits": config_hits,
            "downstream_log_or_script_hits": log_hits,
            "recognized": valid,
        }
    payload = {
        "run_tag": run_tag,
        "valid_variable_recognition": all_valid,
        "checks": checks,
    }
    recognition_path = TRIAL_DIR / f"{run_tag}_variable_recognition.json"
    write_json(recognition_path, payload)
    return payload


def detect_invalid_environment_config(run_path: Path) -> dict[str, Any] | None:
    for log_path in sorted(run_path.glob("*-openroad-globalplacementskipio/openroad-globalplacementskipio.log")):
        text = log_path.read_text(encoding="utf-8", errors="ignore")
        if "GPL-0302" not in text:
            continue
        given_match = re.search(r"Given target density:\s*([0-9.]+)", text)
        suggested_match = re.search(r"Suggested target density:\s*([0-9.]+)", text)
        given = parse_density_pct(given_match.group(1)) if given_match else None
        suggested = parse_density_pct(suggested_match.group(1)) if suggested_match else None
        return {
            "status": "invalid_environment_config",
            "reason": "infeasible_density",
            "given_density_pct": given,
            "suggested_density_pct": suggested,
            "source_log": rel(log_path),
            "message": "OpenROAD GPL-0302 rejected the requested placement density before closure evidence could be produced.",
        }
    return None


def evaluate_trial(run_tag: str) -> dict[str, Any]:
    if not RESOLVED_PATH.exists():
        raise FileNotFoundError(f"Missing resolved.json: {RESOLVED_PATH}")
    overlay = read_overlay()
    resolved = load_json(RESOLVED_PATH)
    resolved = update_resolved_with_trial(resolved, overlay)
    run_path = run_path_from_resolved(resolved)
    if resolved.get("run_tag") != run_tag:
        raise RuntimeError(f"resolved.json run_tag is {resolved.get('run_tag')}, expected {run_tag}")

    recognition = variable_recognition(run_tag, run_path, resolved, overlay)
    invalid_environment = detect_invalid_environment_config(run_path)
    if invalid_environment is not None:
        recognition["environment_classification"] = invalid_environment
        recognition["valid_variable_recognition"] = False
        write_json(TRIAL_DIR / f"{run_tag}_variable_recognition.json", recognition)

    metrics = row_for_design(METRICS_PATH, run_tag)
    signoff = row_for_design(SIGNOFF_PATH, run_tag)
    setup_wns = as_float(metrics.get("setup_wns"), -999.0)
    hold_wns = as_float(metrics.get("hold_wns"), -999.0)
    max_cap = as_int(metrics.get("max_cap_violations"))
    max_slew = as_int(metrics.get("max_slew_violations"))
    antenna = as_int(metrics.get("antenna_count") or signoff.get("antenna_count"))
    tr_drc = as_int(metrics.get("tr_drc_count") or signoff.get("tr_drc_count"))
    magic_drc = as_int(metrics.get("magic_drc_count") or signoff.get("magic_drc_count"))
    klayout_drc = as_int(metrics.get("klayout_drc_count") or signoff.get("klayout_drc_count"))
    lvs_pass = str(metrics.get("lvs_pass") or signoff.get("lvs_pass") or "").strip().lower() == "true"
    clean = (
        resolved.get("status") == "succeeded"
        and invalid_environment is None
        and recognition["valid_variable_recognition"]
        and setup_wns >= 0.0
        and hold_wns >= 0.0
        and max_cap == 0
        and max_slew == 0
        and antenna == 0
        and tr_drc == 0
        and magic_drc == 0
        and klayout_drc == 0
        and lvs_pass
    )
    trial = overlay.get("targeted_closure_trial") or {}
    params = trial.get("parameters") or {}
    recognition_path = TRIAL_DIR / f"{run_tag}_variable_recognition.json"
    overlay_snapshot = TRIAL_DIR / f"{run_tag}_overlay.json"
    if invalid_environment is not None:
        status = invalid_environment["status"]
        notes = (
            f"{invalid_environment['reason']}: requested density "
            f"{invalid_environment.get('given_density_pct')} below OpenROAD suggested minimum "
            f"{invalid_environment.get('suggested_density_pct')}; not closure evidence."
        )
        setup_text = hold_text = unavailable()
        max_cap_text = max_slew_text = antenna_text = unavailable()
        tr_drc_text = magic_drc_text = klayout_drc_text = unavailable()
        lvs_text = unavailable()
    else:
        status = str(resolved.get("status", ""))
        notes = "First fully clean Stage3 stops the matrix." if clean else "Continue bounded matrix."
        setup_text = f"{setup_wns:.12g}"
        hold_text = f"{hold_wns:.12g}"
        max_cap_text = str(max_cap)
        max_slew_text = str(max_slew)
        antenna_text = str(antenna)
        tr_drc_text = str(tr_drc)
        magic_drc_text = str(magic_drc)
        klayout_drc_text = str(klayout_drc)
        lvs_text = bool_text(lvs_pass)
    result = {
        "trial_index": str(trial.get("trial_index", "")),
        "run_tag": run_tag,
        "variant_label": str(trial.get("variant_label", "")),
        "clock_ns": str(params.get("clock_ns", overlay.get("clean_target_clock_ns", ""))),
        "density_pct": str(params.get("density_pct", "")),
        "hold_margin": str(params.get("hold_margin", "")),
        "hold_buffer_pct": str(params.get("hold_buffer_pct", "")),
        "wire_length": str(params.get("wire_length", "")),
        "slew_pct": str(params.get("slew_pct", "")),
        "cap_pct": str(params.get("cap_pct", "")),
        "status": status,
        "valid_variable_recognition": bool_text(recognition["valid_variable_recognition"]),
        "setup_wns": setup_text,
        "hold_wns": hold_text,
        "max_cap_violations": max_cap_text,
        "max_slew_violations": max_slew_text,
        "antenna_count": antenna_text,
        "tr_drc_count": tr_drc_text,
        "magic_drc_count": magic_drc_text,
        "klayout_drc_count": klayout_drc_text,
        "lvs_pass": lvs_text,
        "clean": bool_text(clean),
        "resolved_json": rel(RESOLVED_PATH),
        "overlay_snapshot": rel(overlay_snapshot) if overlay_snapshot.exists() else unavailable(),
        "recognition_json": rel(recognition_path),
        "notes": notes,
    }
    rows = [row for row in load_rows(TRIAL_SUMMARY_PATH) if row.get("run_tag") != run_tag]
    rows.append(result)
    write_csv(TRIAL_SUMMARY_PATH, TRIAL_FIELDS, rows)
    append_log(
        [
            f"- Result `{run_tag}`: status `{result['status']}`, setup `{result['setup_wns']}`, hold `{result['hold_wns']}`, "
            f"slew `{result['max_slew_violations']}`, cap `{result['max_cap_violations']}`, antenna `{result['antenna_count']}`, clean `{result['clean']}`.",
            f"- Variable recognition: `{result['valid_variable_recognition']}` via `{result['recognition_json']}`.",
            "",
        ]
    )
    print(json.dumps(result, indent=2))
    return result


def verify_stage4(source_run_tag: str) -> dict[str, Any]:
    checks: dict[str, Any] = {}
    for name in ("timing_sweep.csv", "power_default.csv", "derived_analytic_metrics.csv"):
        path = CMP_DIR / "extracted" / name
        rows = [row for row in load_rows(path) if row.get("design_key") == DESIGN_KEY]
        has_source = "source_run_tag" in (rows[0].keys() if rows else [])
        matching = [row for row in rows if row.get("source_run_tag") == source_run_tag]
        checks[name] = {
            "path": rel(path),
            "has_rows_for_design": bool(rows),
            "has_source_run_tag_column": has_source,
            "rows_matching_source_run_tag": len(matching),
        }
    ok = all(item["has_rows_for_design"] and item["has_source_run_tag_column"] and item["rows_matching_source_run_tag"] > 0 for item in checks.values())
    payload = {"source_run_tag": source_run_tag, "stage4_outputs_ok": ok, "checks": checks}
    write_json(TRIAL_DIR / f"{source_run_tag}_stage4_verify.json", payload)
    print(json.dumps(payload, indent=2))
    if not ok:
        raise SystemExit("Stage4 CSV source_run_tag verification failed")
    return payload


def init_log() -> None:
    write_text(
        TRIAL_LOG_PATH,
        "\n".join(
            [
                "# core__flow__P4 Targeted Closure Log",
                "",
                "- Scope: flow/SDC/config/floorplan only.",
                "- RTL edits: forbidden and not used.",
                "- Stage5/Stage6: forbidden and not used.",
                f"- Primary anchor: `{PRIMARY_ANCHOR}`.",
                "",
            ]
        ),
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    write_parser = sub.add_parser("write-trial")
    write_parser.add_argument("--trial-index", type=int, required=True)
    write_parser.add_argument("--run-tag", default=None)
    eval_parser = sub.add_parser("evaluate-trial")
    eval_parser.add_argument("--run-tag", required=True)
    stage4_parser = sub.add_parser("verify-stage4")
    stage4_parser.add_argument("--source-run-tag", required=True)
    sub.add_parser("init-log")
    spec_parser = sub.add_parser("has-trial")
    spec_parser.add_argument("--trial-index", type=int, required=True)
    args = parser.parse_args()

    if args.cmd == "write-trial":
        write_trial(args.trial_index, args.run_tag)
    elif args.cmd == "evaluate-trial":
        evaluate_trial(args.run_tag)
    elif args.cmd == "verify-stage4":
        verify_stage4(args.source_run_tag)
    elif args.cmd == "init-log":
        init_log()
    elif args.cmd == "has-trial":
        spec = trial_spec(args.trial_index)
        print("true" if spec is not None else "false")
        return 0 if spec is not None else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
