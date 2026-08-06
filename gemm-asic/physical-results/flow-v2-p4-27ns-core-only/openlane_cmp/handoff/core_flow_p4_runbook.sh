#!/usr/bin/env bash
set -euo pipefail

ROOT=/home/haoyu/my_designs/liudong
OPENLANE2_ROOT=${OPENLANE2_ROOT:-/home/haoyu/openlane2}
PDK_VERSIONS_DIR=${PDK_VERSIONS_DIR:-/home/haoyu/.volare/volare/sky130/versions}
PDK_ROOT=${PDK_ROOT:-$(find "$PDK_VERSIONS_DIR" -mindepth 1 -maxdepth 1 -type d | sort | tail -n 1)}
PDK=${PDK:-sky130A}
STD_CELL_LIBRARY=${STD_CELL_LIBRARY:-sky130_fd_sc_hd}
TMPDIR=${TMPDIR:-$ROOT/openlane_cmp/tmp}
TEMP=${TEMP:-$TMPDIR}
TMP=${TMP:-$TMPDIR}

DESIGN_KEY=core__flow__P4
CONFIG_DIR=$ROOT/openlane_cmp/configs/$DESIGN_KEY
OVERLAY_PATH=$CONFIG_DIR/clean_baseline_overlay.json
ANALYSIS_PATH=$CONFIG_DIR/clean_baseline_analysis.json
SDC_PATH=$CONFIG_DIR/clean_baseline_constraints.sdc
RESOLVED_PATH=$ROOT/openlane_cmp/artifacts/core/flow/P4/resolved.json
METRICS_CURATED_PATH=$ROOT/openlane_cmp/extracted/metrics_curated.csv
SIGNOFF_SUMMARY_PATH=$ROOT/openlane_cmp/extracted/signoff_summary.csv
TIMING_SWEEP_PATH=$ROOT/openlane_cmp/extracted/timing_sweep.csv

export PATH=/nix/var/nix/profiles/default/bin:$PATH
mkdir -p "$TMPDIR"

usage() {
  cat <<USAGE
Usage:
  $(basename "$0") inspect
  $(basename "$0") analyze [stage4_run_tag]
  $(basename "$0") diagnose-tail
  $(basename "$0") show-overlay
  $(basename "$0") closure-status
  $(basename "$0") stage3 [run_tag]
  $(basename "$0") stage4 [run_tag]
  $(basename "$0") targeted-matrix [max_trial_index] [start_trial_index]
  $(basename "$0") clock-bump
  $(basename "$0") enable-postgrt-repair
  $(basename "$0") raise-antenna-margin
  $(basename "$0") clean-loop [max_trials]
USAGE
}

run_in_devshell() {
  local command=$1
  nix develop "$OPENLANE2_ROOT#default" --command env \
    OPENLANE2_ROOT="$OPENLANE2_ROOT" \
    PDK_ROOT="$PDK_ROOT" \
    PDK="$PDK" \
    STD_CELL_LIBRARY="$STD_CELL_LIBRARY" \
    TMPDIR="$TMPDIR" \
    TEMP="$TEMP" \
    TMP="$TMP" \
    bash -lc "set -euo pipefail; cd '$ROOT'; $command"
}

current_source_run_tag() {
  python3 - <<'PY'
import json
from pathlib import Path

overlay_path = Path("/home/haoyu/my_designs/liudong/openlane_cmp/configs/core__flow__P4/clean_baseline_overlay.json")
resolved_path = Path("/home/haoyu/my_designs/liudong/openlane_cmp/artifacts/core/flow/P4/resolved.json")

if overlay_path.exists():
    overlay = json.loads(overlay_path.read_text(encoding="utf-8"))
    run_tag = overlay.get("source_run_tag")
    if run_tag:
        print(run_tag)
        raise SystemExit(0)

if not resolved_path.exists():
    raise SystemExit("resolved.json not found")

resolved = json.loads(resolved_path.read_text(encoding="utf-8"))
if resolved.get("status") != "succeeded":
    raise SystemExit("resolved.json is not currently succeeded and no overlay source_run_tag was pinned")

print(resolved["run_tag"])
PY
}

inspect() {
  echo "[processes]"
  ps -ef | grep -E 'openlane|openroad|yosys|stage3_core_only.py|run_design_point.py|stage4_core_only.py' | grep -v grep || true
  echo
  echo "[resolved]"
  python3 - <<'PY'
from pathlib import Path
p = Path('/home/haoyu/my_designs/liudong/openlane_cmp/artifacts/core/flow/P4/resolved.json')
if p.exists():
    print(p.read_text(encoding='utf-8'))
else:
    print('resolved.json not found')
PY
  echo
  echo "[overlay]"
  show_overlay || true
  echo
  echo "[closure-status]"
  closure_status || true
}

show_overlay() {
  python3 - <<'PY'
import json
from pathlib import Path

for label, path_text in [
    ("overlay", "/home/haoyu/my_designs/liudong/openlane_cmp/configs/core__flow__P4/clean_baseline_overlay.json"),
    ("analysis", "/home/haoyu/my_designs/liudong/openlane_cmp/configs/core__flow__P4/clean_baseline_analysis.json"),
]:
    path = Path(path_text)
    print(f"[{label}]")
    if path.exists():
        print(path.read_text(encoding="utf-8"))
    else:
        print(f"{path.name} not found")
    print()
PY
}

run_stage3() {
  local run_tag=${1:-clean_core_flow_p4_stage3_$(date -u +%Y%m%dT%H%M%SZ)}
  echo "STAGE3_RUN_TAG=$run_tag"
  run_in_devshell "python3 openlane_cmp/scripts/stage3_core_only.py --design-key $DESIGN_KEY --run-tag '$run_tag'"
}

run_stage4() {
  local run_tag=${1:-clean_core_flow_p4_stage4_$(date -u +%Y%m%dT%H%M%SZ)}
  echo "STAGE4_RUN_TAG=$run_tag"
  run_in_devshell "python3 openlane_cmp/scripts/stage4_core_only.py --design-key $DESIGN_KEY --run-tag '$run_tag'"
}

diagnose_tail() {
  python3 openlane_cmp/scripts/diagnose_core_flow_p4_tail.py
}

analyze() {
  local source_run_tag
  source_run_tag=$(current_source_run_tag)
  local stage4_run_tag=${1:-clean_core_flow_p4_analysis_$(date -u +%Y%m%dT%H%M%SZ)}

  echo "SOURCE_RUN_TAG=$source_run_tag"
  run_stage4 "$stage4_run_tag"

  SOURCE_RUN_TAG="$source_run_tag" STAGE4_RUN_TAG="$stage4_run_tag" python3 - <<'PY'
import csv
import json
import os
from pathlib import Path

design_key = "core__flow__P4"
source_run_tag = os.environ["SOURCE_RUN_TAG"]
stage4_run_tag = os.environ["STAGE4_RUN_TAG"]
timing_sweep_path = Path("/home/haoyu/my_designs/liudong/openlane_cmp/extracted/timing_sweep.csv")
overlay_path = Path("/home/haoyu/my_designs/liudong/openlane_cmp/configs/core__flow__P4/clean_baseline_overlay.json")
analysis_path = Path("/home/haoyu/my_designs/liudong/openlane_cmp/configs/core__flow__P4/clean_baseline_analysis.json")
sdc_path = Path("/home/haoyu/my_designs/liudong/openlane_cmp/configs/core__flow__P4/clean_baseline_constraints.sdc")

rows = []
with timing_sweep_path.open(encoding="utf-8", newline="") as handle:
    for row in csv.DictReader(handle):
        if row.get("design_key") == design_key and row.get("source_run_tag") == source_run_tag:
            rows.append(row)

if not rows:
    raise SystemExit("No timing_sweep rows found for core__flow__P4 and the selected source_run_tag")

def as_float(text: str) -> float:
    return float(str(text).strip())

setup_closed_targets = sorted(
    as_float(row["target_clock_ns"])
    for row in rows
    if str(row["setup_closed"]).strip().lower() == "true"
)

if setup_closed_targets:
    clean_target_clock_ns = setup_closed_targets[0]
    decision_reason = "minimum setup_closed=true point from the Stage4 timing sweep"
else:
    negative_setup_rows = [
        (as_float(row["target_clock_ns"]), as_float(row["setup_wns"]))
        for row in rows
        if as_float(row["setup_wns"]) < 0.0
    ]
    if not negative_setup_rows:
        raise SystemExit("Could not derive clean_target_clock_ns because no setup_closed=true point or negative setup rows were found")
    source_target, source_setup_wns = max(negative_setup_rows, key=lambda item: item[1])
    clean_target_clock_ns = round(source_target + 0.25, 6)
    decision_reason = (
        "no setup_closed=true point was found, so clean_target_clock_ns was set to the closest negative-setup point plus 0.25ns"
    )

analysis = {
    "design_key": design_key,
    "analysis_stage4_run_tag": stage4_run_tag,
    "source_run_tag": source_run_tag,
    "clean_target_clock_ns": clean_target_clock_ns,
    "decision_reason": decision_reason,
    "timing_sweep_path": "openlane_cmp/extracted/timing_sweep.csv",
    "sdc_path": "openlane_cmp/configs/core__flow__P4/clean_baseline_constraints.sdc",
    "evaluated_rows": [
        {
            "target_clock_ns": row["target_clock_ns"],
            "setup_wns": row["setup_wns"],
            "hold_wns": row["hold_wns"],
            "setup_closed": row["setup_closed"],
            "hold_closed": row["hold_closed"],
            "fully_closed": row["fully_closed"],
            "worst_setup_corner": row["worst_setup_corner"],
            "worst_hold_corner": row["worst_hold_corner"],
            "source_report": row["source_report"],
        }
        for row in sorted(rows, key=lambda item: as_float(item["target_clock_ns"]))
    ],
}

overlay = {
    "enabled": True,
    "design_key": design_key,
    "top_module": "gemm_core",
    "source_run_tag": source_run_tag,
    "analysis_stage4_run_tag": stage4_run_tag,
    "clean_target_clock_ns": clean_target_clock_ns,
    "derived_sdc_path": "openlane_cmp/configs/core__flow__P4/clean_baseline_constraints.sdc",
    "closure_profile": {
        "RUN_POST_CTS_RESIZER_TIMING": True,
        "RUN_POST_GRT_RESIZER_TIMING": True,
        "PL_RESIZER_SETUP_SLACK_MARGIN": 0.1,
        "GRT_RESIZER_SETUP_SLACK_MARGIN": 0.1,
        "PL_RESIZER_HOLD_SLACK_MARGIN": 0.2,
        "GRT_RESIZER_HOLD_SLACK_MARGIN": 0.2,
        "RUN_HEURISTIC_DIODE_INSERTION": True,
        "DIODE_ON_PORTS": "in",
        "RUN_ANTENNA_REPAIR": True,
        "GRT_ANTENNA_ITERS": 10,
        "GRT_ANTENNA_MARGIN": 15,
        "DESIGN_REPAIR_MAX_WIRE_LENGTH": 800,
        "PL_WIRE_LENGTH_COEF": 0.05,
        "RUN_POST_GRT_DESIGN_REPAIR": False
    },
    "notes": [
        "This design-local closure overlay applies only to core__flow__P4.",
        "rst_n is treated as an asynchronous control and will be excluded from normal setup/hold closure by the derived SDC.",
        "All implementation tuning remains flow/SDC-only; RTL is intentionally untouched."
    ],
}

overlay_path.write_text(json.dumps(overlay, indent=2) + "\n", encoding="utf-8")
analysis_path.write_text(json.dumps(analysis, indent=2) + "\n", encoding="utf-8")
print(json.dumps(analysis, indent=2))
print(f"OVERLAY_PATH={overlay_path}")
print(f"SDC_PATH={sdc_path}")
PY
}

closure_status() {
  python3 - <<'PY'
import csv
import json
from pathlib import Path

design_key = "core__flow__P4"
resolved_path = Path("/home/haoyu/my_designs/liudong/openlane_cmp/artifacts/core/flow/P4/resolved.json")
metrics_path = Path("/home/haoyu/my_designs/liudong/openlane_cmp/extracted/metrics_curated.csv")
signoff_path = Path("/home/haoyu/my_designs/liudong/openlane_cmp/extracted/signoff_summary.csv")
overlay_path = Path("/home/haoyu/my_designs/liudong/openlane_cmp/configs/core__flow__P4/clean_baseline_overlay.json")

resolved = json.loads(resolved_path.read_text(encoding="utf-8")) if resolved_path.exists() else {}

def load_row(path: Path) -> dict:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("design_key") == design_key:
                return row
    return {}

metrics = load_row(metrics_path)
signoff = load_row(signoff_path)
overlay = json.loads(overlay_path.read_text(encoding="utf-8")) if overlay_path.exists() else {}

def f(key: str, default: float = 0.0) -> float:
    value = metrics.get(key)
    if value in (None, "", "nan", "NaN"):
        return default
    return float(value)

def i_from_metrics(key: str) -> int:
    value = metrics.get(key)
    if value in (None, "", "nan", "NaN"):
        return 0
    return int(float(value))

def i_from_signoff(key: str) -> int:
    value = signoff.get(key)
    if value in (None, "", "nan", "NaN"):
        return 0
    return int(float(value))

clean = (
    resolved.get("status") == "succeeded"
    and f("setup_wns") >= 0.0
    and f("hold_wns") >= 0.0
    and i_from_metrics("max_cap_violations") == 0
    and i_from_metrics("max_slew_violations") == 0
    and i_from_signoff("antenna_count") == 0
    and i_from_signoff("tr_drc_count") == 0
    and i_from_signoff("magic_drc_count") == 0
    and i_from_signoff("klayout_drc_count") == 0
    and str(metrics.get("lvs_pass", signoff.get("lvs_pass", ""))).strip().lower() == "true"
)

status = {
    "design_key": design_key,
    "resolved_status": resolved.get("status"),
    "run_tag": metrics.get("run_tag") or resolved.get("run_tag"),
    "setup_wns": metrics.get("setup_wns"),
    "hold_wns": metrics.get("hold_wns"),
    "max_cap_violations": metrics.get("max_cap_violations"),
    "max_slew_violations": metrics.get("max_slew_violations"),
    "antenna_count": signoff.get("antenna_count"),
    "tr_drc_count": signoff.get("tr_drc_count"),
    "magic_drc_count": signoff.get("magic_drc_count"),
    "klayout_drc_count": signoff.get("klayout_drc_count"),
    "lvs_pass": metrics.get("lvs_pass", signoff.get("lvs_pass")),
    "clean_baseline_satisfied": clean,
    "overlay_clock_period_ns": overlay.get("clean_target_clock_ns"),
    "overlay_post_grt_design_repair": overlay.get("closure_profile", {}).get("RUN_POST_GRT_DESIGN_REPAIR"),
    "overlay_antenna_margin": overlay.get("closure_profile", {}).get("GRT_ANTENNA_MARGIN"),
}
print(json.dumps(status, indent=2))
PY
}

clock_bump() {
  python3 - <<'PY'
import json
from pathlib import Path

overlay_path = Path("/home/haoyu/my_designs/liudong/openlane_cmp/configs/core__flow__P4/clean_baseline_overlay.json")
overlay = json.loads(overlay_path.read_text(encoding="utf-8"))
overlay["clean_target_clock_ns"] = round(float(overlay["clean_target_clock_ns"]) + 0.25, 6)
overlay_path.write_text(json.dumps(overlay, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"clean_target_clock_ns": overlay["clean_target_clock_ns"]}, indent=2))
PY
}

enable_postgrt_repair() {
  python3 - <<'PY'
import json
from pathlib import Path

overlay_path = Path("/home/haoyu/my_designs/liudong/openlane_cmp/configs/core__flow__P4/clean_baseline_overlay.json")
overlay = json.loads(overlay_path.read_text(encoding="utf-8"))
overlay.setdefault("closure_profile", {})["RUN_POST_GRT_DESIGN_REPAIR"] = True
overlay_path.write_text(json.dumps(overlay, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"RUN_POST_GRT_DESIGN_REPAIR": True}, indent=2))
PY
}

raise_antenna_margin() {
  python3 - <<'PY'
import json
from pathlib import Path

overlay_path = Path("/home/haoyu/my_designs/liudong/openlane_cmp/configs/core__flow__P4/clean_baseline_overlay.json")
overlay = json.loads(overlay_path.read_text(encoding="utf-8"))
overlay.setdefault("closure_profile", {})["GRT_ANTENNA_MARGIN"] = 20
overlay_path.write_text(json.dumps(overlay, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"GRT_ANTENNA_MARGIN": 20}, indent=2))
PY
}

next_action() {
  python3 - <<'PY'
import csv
import json
from pathlib import Path

design_key = "core__flow__P4"
resolved_path = Path("/home/haoyu/my_designs/liudong/openlane_cmp/artifacts/core/flow/P4/resolved.json")
metrics_path = Path("/home/haoyu/my_designs/liudong/openlane_cmp/extracted/metrics_curated.csv")
signoff_path = Path("/home/haoyu/my_designs/liudong/openlane_cmp/extracted/signoff_summary.csv")
overlay_path = Path("/home/haoyu/my_designs/liudong/openlane_cmp/configs/core__flow__P4/clean_baseline_overlay.json")

resolved = json.loads(resolved_path.read_text(encoding="utf-8")) if resolved_path.exists() else {}
overlay = json.loads(overlay_path.read_text(encoding="utf-8")) if overlay_path.exists() else {}

def load_row(path: Path) -> dict:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("design_key") == design_key:
                return row
    return {}

metrics = load_row(metrics_path)
signoff = load_row(signoff_path)

def as_float(text: str | None, default: float = 0.0) -> float:
    if text in (None, "", "nan", "NaN"):
        return default
    return float(text)

def as_int(text: str | None) -> int:
    if text in (None, "", "nan", "NaN"):
        return 0
    return int(float(text))

setup_wns = as_float(metrics.get("setup_wns"))
hold_wns = as_float(metrics.get("hold_wns"))
max_cap = as_int(metrics.get("max_cap_violations"))
max_slew = as_int(metrics.get("max_slew_violations"))
antenna = as_int(signoff.get("antenna_count"))
tr_drc = as_int(signoff.get("tr_drc_count"))
magic_drc = as_int(signoff.get("magic_drc_count"))
klayout_drc = as_int(signoff.get("klayout_drc_count"))
lvs_pass = str(metrics.get("lvs_pass", signoff.get("lvs_pass", ""))).strip().lower() == "true"
post_grt_design_repair = bool(overlay.get("closure_profile", {}).get("RUN_POST_GRT_DESIGN_REPAIR", False))
antenna_margin = int(overlay.get("closure_profile", {}).get("GRT_ANTENNA_MARGIN", 15))

clean = (
    resolved.get("status") == "succeeded"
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

if clean:
    action = "clean"
elif resolved.get("status") != "succeeded":
    action = "stop_stage3_failed"
elif setup_wns < 0.0:
    action = "clock_bump"
elif hold_wns < 0.0:
    if not post_grt_design_repair:
        action = "enable_postgrt_repair"
    elif antenna > 0 and antenna_margin < 20:
        action = "raise_antenna_margin"
    else:
        action = "stop_unresolved_hold"
elif max_cap > 0 or max_slew > 0:
    if not post_grt_design_repair:
        action = "enable_postgrt_repair"
    elif antenna > 0 and antenna_margin < 20:
        action = "raise_antenna_margin"
    else:
        action = "stop_unresolved_electrical"
elif antenna > 0:
    if antenna_margin < 20:
        action = "raise_antenna_margin"
    else:
        action = "stop_unresolved_antenna"
else:
    action = "stop_unknown"

print(
    json.dumps(
        {
            "action": action,
            "resolved_status": resolved.get("status"),
            "run_tag": metrics.get("run_tag") or resolved.get("run_tag"),
            "setup_wns": setup_wns,
            "hold_wns": hold_wns,
            "max_cap_violations": max_cap,
            "max_slew_violations": max_slew,
            "antenna_count": antenna,
            "tr_drc_count": tr_drc,
            "magic_drc_count": magic_drc,
            "klayout_drc_count": klayout_drc,
            "lvs_pass": lvs_pass,
            "overlay_clock_period_ns": overlay.get("clean_target_clock_ns"),
            "overlay_post_grt_design_repair": post_grt_design_repair,
            "overlay_antenna_margin": antenna_margin,
        },
        indent=2,
    )
)
PY
}

clean_loop() {
  local max_trials=${1:-8}
  if [[ ! -f "$OVERLAY_PATH" ]]; then
    analyze
  fi

  local trial=1
  while [[ "$trial" -le "$max_trials" ]]; do
    local stage3_run_tag="clean_core_flow_p4_trial${trial}_$(date -u +%Y%m%dT%H%M%SZ)"
    echo "[trial $trial/$max_trials] stage3 run_tag=$stage3_run_tag"
    run_stage3 "$stage3_run_tag"

    local decision_json
    decision_json=$(next_action)
    echo "$decision_json"

    local action
    action=$(python3 -c 'import json,sys; print(json.loads(sys.stdin.read())["action"])' <<<"$decision_json")

    case "$action" in
      clean)
        local final_stage4_tag="clean_core_flow_p4_final_stage4_$(date -u +%Y%m%dT%H%M%SZ)"
        echo "[clean] running final stage4 with run_tag=$final_stage4_tag"
        run_stage4 "$final_stage4_tag"
        return 0
        ;;
      clock_bump)
        echo "[next] setup still negative; bumping clean_target_clock_ns by 0.25ns"
        clock_bump
        ;;
      enable_postgrt_repair)
        echo "[next] enabling RUN_POST_GRT_DESIGN_REPAIR for the next trial"
        enable_postgrt_repair
        ;;
      raise_antenna_margin)
        echo "[next] raising GRT_ANTENNA_MARGIN to 20 for the next trial"
        raise_antenna_margin
        ;;
      *)
        echo "[stop] unable to progress automatically"
        return 1
        ;;
    esac

    trial=$((trial + 1))
  done

  echo "[stop] reached max_trials=$max_trials without finding a clean baseline"
  return 1
}

targeted_matrix() {
  local max_trials=${1:-12}
  local start_trial=${2:-1}
  diagnose_tail
  if [[ "$start_trial" -le 1 ]]; then
    python3 openlane_cmp/scripts/core_flow_p4_targeted_matrix.py init-log
  else
    {
      echo
      echo "## Resume"
      echo
      echo "- Resuming bounded matrix at trial index \`$start_trial\` on $(date -u +%Y-%m-%dT%H:%M:%SZ)."
      echo "- Earlier invalid environment/config runs remain recorded but are not closure evidence."
      echo
    } >> "$ROOT/openlane_cmp/notes/core_flow_p4_targeted_closure_log.md"
  fi

  local trial=$start_trial
  while [[ "$trial" -le "$max_trials" ]]; do
    if ! python3 openlane_cmp/scripts/core_flow_p4_targeted_matrix.py has-trial --trial-index "$trial" >/dev/null; then
      echo "[stop] targeted matrix has no further bounded trial spec after trial_index=$((trial - 1))"
      return 1
    fi

    local trial_json
    trial_json=$(python3 openlane_cmp/scripts/core_flow_p4_targeted_matrix.py write-trial --trial-index "$trial")
    echo "$trial_json"

    local stage3_run_tag
    stage3_run_tag=$(python3 -c 'import json,sys; print(json.loads(sys.stdin.read())["run_tag"])' <<<"$trial_json")
    echo "[targeted trial $trial/$max_trials] stage3 run_tag=$stage3_run_tag"
    run_stage3 "$stage3_run_tag"

    local eval_json
    eval_json=$(python3 openlane_cmp/scripts/core_flow_p4_targeted_matrix.py evaluate-trial --run-tag "$stage3_run_tag")
    echo "$eval_json"

    local valid clean
    valid=$(python3 -c 'import json,sys; print(json.loads(sys.stdin.read())["valid_variable_recognition"])' <<<"$eval_json")
    clean=$(python3 -c 'import json,sys; print(json.loads(sys.stdin.read())["clean"])' <<<"$eval_json")
    if [[ "$valid" != "true" ]]; then
      echo "[stop] key closure variables were not recognized/consumed for run_tag=$stage3_run_tag"
      return 1
    fi
    if [[ "$clean" == "true" ]]; then
      local final_stage4_tag="clean_core_flow_p4_targeted_final_stage4_$(date -u +%Y%m%dT%H%M%SZ)"
      echo "[clean] running final Stage4 only for clean Stage3 run_tag=$stage3_run_tag"
      run_stage4 "$final_stage4_tag"
      python3 openlane_cmp/scripts/core_flow_p4_targeted_matrix.py verify-stage4 --source-run-tag "$stage3_run_tag"
      return 0
    fi

    trial=$((trial + 1))
  done

  echo "[stop] reached max_trials=$max_trials without finding a fully clean Stage3"
  return 1
}

cd "$ROOT"
case "${1:-}" in
  inspect)
    inspect
    ;;
  analyze)
    shift
    analyze "${1:-}"
    ;;
  diagnose-tail)
    diagnose_tail
    ;;
  show-overlay)
    show_overlay
    ;;
  closure-status)
    closure_status
    ;;
  stage3)
    shift
    run_stage3 "${1:-}"
    ;;
  stage4)
    shift
    run_stage4 "${1:-}"
    ;;
  targeted-matrix)
    shift
    targeted_matrix "${1:-}" "${2:-}"
    ;;
  clock-bump)
    clock_bump
    ;;
  enable-postgrt-repair)
    enable_postgrt_repair
    ;;
  raise-antenna-margin)
    raise_antenna_margin
    ;;
  clean-loop)
    shift
    clean_loop "${1:-}"
    ;;
  *)
    usage
    exit 1
    ;;
esac
