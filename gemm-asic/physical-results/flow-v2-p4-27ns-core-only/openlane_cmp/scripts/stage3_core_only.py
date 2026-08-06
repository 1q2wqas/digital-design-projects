#!/usr/bin/env python3

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import argparse
import csv
import shutil
from pathlib import Path
from typing import Any

from olcmp_common import (
    CMP_DIR,
    META_DIR,
    REPO_ROOT,
    detect_toolchain,
    ensure_tmp_env,
    load_current_owner1_rtl_identity,
    load_jsonish,
    parse_design_key,
    rel,
    sha256_of_file,
    symlink_path,
    utc_now,
    write_json,
    write_text,
)


FLOORPLAN_RETRY_TOKENS = [
    "PPL-0024",
    "exceeds maximum number of available positions",
]

CLEAN_BASELINE_DESIGN_KEY = "core__flow__P4"
CLEAN_BASELINE_OVERLAY_FILENAME = "clean_baseline_overlay.json"
CLEAN_BASELINE_SDC_FILENAME = "clean_baseline_constraints.sdc"
INTERNAL_CLOSURE_PROFILE_KEYS = {
    "CORE_FLOW_P4_SPLIT_PNR_SIGNOFF_SDC",
    "CORE_FLOW_P4_PNR_MAX_TRANSITION",
}
CLOCK_PERIOD_LINE_RE = re.compile(
    r"^(?P<prefix>\s*create_clock\s+-name\s+\S+\s+-period\s+)(?P<period>[0-9.]+)(?P<suffix>\s+\[get_ports\s+\{clk\}\]\s*)$"
)


def render_broadcast_mac_array_impl() -> str:
    return """`default_nettype none
`include "accel.vh"

module mac_array_pxp (
    input wire clk,
    input wire rst_n,
    input wire clear,
    input wire step,
    input wire [(`ACCEL_P * `ACCEL_A_W)-1:0] a_vec_flat,
    input wire [(`ACCEL_P * `ACCEL_B_W)-1:0] b_vec_flat,
    output wire signed [(`ACCEL_P * `ACCEL_P * `ACCEL_PSUM_W)-1:0] psum_flat
);

    localparam integer P = `ACCEL_P;
    localparam integer A_W = `ACCEL_A_W;
    localparam integer B_W = `ACCEL_B_W;
    localparam integer PSUM_W = `ACCEL_PSUM_W;
    localparam integer PSUM_FLAT_W = P * P * PSUM_W;

    reg signed [PSUM_FLAT_W-1:0] psum_flat_r;
    wire signed [PSUM_FLAT_W-1:0] psum_flat_next;
    assign psum_flat = psum_flat_r;

    genvar i, j;
    generate
        for (i = 0; i < P; i = i + 1) begin : gen_i
            for (j = 0; j < P; j = j + 1) begin : gen_j
                wire signed [A_W-1:0] a_elem_w;
                wire signed [B_W-1:0] b_elem_w;
                wire signed [PSUM_W-1:0] psum_in_w;
                wire signed [PSUM_W-1:0] psum_out_w;

                assign a_elem_w = $signed(a_vec_flat[i * A_W +: A_W]);
                assign b_elem_w = $signed(b_vec_flat[j * B_W +: B_W]);
                assign psum_in_w = $signed(psum_flat_r[(i*P + j)*PSUM_W +: PSUM_W]);
                assign psum_flat_next[(i*P + j)*PSUM_W +: PSUM_W] = psum_out_w;

                pe_mac u_pe_mac (
                    .a       (a_elem_w),
                    .b       (b_elem_w),
                    .psum_in (psum_in_w),
                    .psum_out(psum_out_w)
                );
            end
        end
    endgenerate

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            psum_flat_r <= {PSUM_FLAT_W{1'b0}};
        end else if (clear) begin
            psum_flat_r <= {PSUM_FLAT_W{1'b0}};
        end else if (step) begin
            psum_flat_r <= psum_flat_next;
        end else begin
            psum_flat_r <= psum_flat_r;
        end
    end
endmodule

`default_nettype wire
"""


def render_broadcast_core_impl() -> str:
    source_path = REPO_ROOT / "rtl" / "owner1old" / "gemm_core.v"
    source_text = source_path.read_text(encoding="utf-8")
    anchor = "        c_wr_data = {`ACCEL_PSUM_W{1'b0}};\n"
    insertion = (
        anchor
        + "\n"
        + "        a_addr_tmp = {A_ADDR_W{1'b0}};\n"
        + "        b_addr_tmp = {B_ADDR_W{1'b0}};\n"
    )
    if insertion in source_text:
        return source_text
    if anchor not in source_text:
        raise RuntimeError("Could not find the broadcast gemm_core default-assignment anchor for shim generation.")
    return source_text.replace(anchor, insertion, 1)


def estimated_core_top_pin_count(arch: str, p_value: int) -> int:
    if arch == "broadcast":
        return 44 + (28 * p_value)
    row_off_width = max(1, (p_value - 1).bit_length())
    return 45 + (60 * p_value) + row_off_width


def design_config_dir(design_key: str) -> Path:
    return CMP_DIR / "configs" / design_key


def clean_baseline_overlay_path(design_key: str) -> Path:
    return design_config_dir(design_key) / CLEAN_BASELINE_OVERLAY_FILENAME


def clean_baseline_sdc_path(design_key: str) -> Path:
    return design_config_dir(design_key) / CLEAN_BASELINE_SDC_FILENAME


def resolve_repo_path(value: str | None, *, default: Path) -> Path:
    if not value:
        return default
    path = Path(value)
    return path if path.is_absolute() else (REPO_ROOT / path)


def load_design_closure_overlay(design_key: str) -> dict[str, Any] | None:
    if design_key != CLEAN_BASELINE_DESIGN_KEY:
        return None
    overlay_path = clean_baseline_overlay_path(design_key)
    if not overlay_path.exists():
        return None
    overlay = load_jsonish(overlay_path)
    if not isinstance(overlay, dict):
        raise RuntimeError(f"Design closure overlay must be a JSON object: {overlay_path}")
    if overlay.get("enabled", True) is False:
        return None
    return overlay


def resolve_closure_source_run_dir(design_key: str, overlay: dict[str, Any]) -> Path:
    run_tag = overlay.get("source_run_tag")
    if run_tag:
        run_dir = design_config_dir(design_key) / "runs" / str(run_tag)
        if run_dir.exists():
            return run_dir
        raise RuntimeError(f"Closure overlay source run tag does not exist on disk: {run_dir}")

    resolved_path = CMP_DIR / "artifacts" / "core" / "flow" / "P4" / "resolved.json"
    if not resolved_path.exists():
        raise RuntimeError(f"Closure overlay needs a successful source run, but {resolved_path} was not found.")
    resolved = load_jsonish(resolved_path)
    if resolved.get("status") != "succeeded":
        raise RuntimeError(
            "Closure overlay needs a successful source run, but the canonical resolved.json is not succeeded."
        )
    run_dir_text = resolved.get("run_dir")
    if not run_dir_text or run_dir_text == "unavailable":
        raise RuntimeError("Closure overlay source run_dir is unavailable in canonical resolved.json.")
    return REPO_ROOT / run_dir_text


def render_clean_baseline_sdc(
    source_text: str,
    source_label: str,
    clean_target_clock_ns: float | None,
) -> str:
    filtered_lines: list[str] = []
    removed_reset_constraints: list[str] = []
    rewrote_clock_period = False
    for line in source_text.splitlines():
        stripped = line.strip()
        if clean_target_clock_ns is not None:
            clock_match = CLOCK_PERIOD_LINE_RE.match(line)
            if clock_match:
                line = (
                    f"{clock_match.group('prefix')}{float(clean_target_clock_ns):.4f}"
                    f"{clock_match.group('suffix')}"
                )
                rewrote_clock_period = True
        if stripped.startswith("set_input_delay") and "[get_ports {rst_n}]" in stripped:
            removed_reset_constraints.append(stripped)
            continue
        if stripped.startswith("set_driving_cell") and "[get_ports {rst_n}]" in stripped:
            removed_reset_constraints.append(stripped)
            continue
        filtered_lines.append(line)

    if not removed_reset_constraints:
        raise RuntimeError("Expected to remove rst_n timing constraints from the source SDC, but none were found.")
    if clean_target_clock_ns is not None and not rewrote_clock_period:
        raise RuntimeError("Expected to rewrite the clk create_clock period in the derived clean-baseline SDC.")

    filtered_lines.extend(
        [
            "",
            "###############################################################################",
            "# Clean-baseline async reset exceptions",
            "###############################################################################",
            f"# Derived from: {source_label}",
            "# rst_n is treated as an asynchronous control and is excluded from normal",
            "# setup/hold closure for the clean-baseline flow-only experiment.",
            "set_false_path -from [get_ports {rst_n}] -to [all_registers]",
            "set_false_path -from [all_inputs] -to [get_ports {rst_n}]",
            "set_false_path -from [all_registers] -to [get_ports {rst_n}]",
        ]
    )
    return "\n".join(filtered_lines) + "\n"


def prepare_design_closure_overlay(design_key: str, manifest: dict[str, Any]) -> dict[str, Any] | None:
    overlay = load_design_closure_overlay(design_key)
    if overlay is None:
        return None

    source_run_dir = resolve_closure_source_run_dir(design_key, overlay)
    top_module = str(overlay.get("top_module") or manifest["top_module"])
    source_sdc_path = source_run_dir / "final" / "sdc" / f"{top_module}.sdc"
    if not source_sdc_path.exists():
        raise RuntimeError(f"Closure overlay source SDC does not exist: {source_sdc_path}")

    derived_sdc_abs = resolve_repo_path(
        overlay.get("derived_sdc_path"),
        default=clean_baseline_sdc_path(design_key),
    )
    source_label = rel(source_sdc_path) if source_sdc_path.is_relative_to(REPO_ROOT) else str(source_sdc_path)
    clean_target_clock_ns = overlay.get("clean_target_clock_ns")
    derived_sdc_text = render_clean_baseline_sdc(
        source_sdc_path.read_text(encoding="utf-8"),
        source_label,
        float(clean_target_clock_ns) if clean_target_clock_ns is not None else None,
    )

    profile = dict(overlay.get("closure_profile", {}))
    if profile.get("CORE_FLOW_P4_SPLIT_PNR_SIGNOFF_SDC"):
        signoff_sdc_abs = resolve_repo_path(
            overlay.get("signoff_sdc_path"),
            default=design_config_dir(design_key) / "clean_baseline_signoff_constraints.sdc",
        )
        pnr_sdc_abs = resolve_repo_path(
            overlay.get("pnr_sdc_path"),
            default=design_config_dir(design_key) / "clean_baseline_pnr_constraints.sdc",
        )
        pnr_text = derived_sdc_text
        pnr_max_transition = profile.get("CORE_FLOW_P4_PNR_MAX_TRANSITION")
        if pnr_max_transition is not None:
            pnr_text += (
                "\n"
                "###############################################################################\n"
                "# PNR-only overconstraint for output/port-dominated closure trials\n"
                "###############################################################################\n"
                "# SIGNOFF_SDC_FILE intentionally keeps the realistic clean-baseline signoff SDC.\n"
                f"set_max_transition {float(pnr_max_transition):.4f} [current_design]\n"
            )
        write_text(signoff_sdc_abs, derived_sdc_text)
        write_text(pnr_sdc_abs, pnr_text)
        overlay["signoff_sdc_path"] = rel(signoff_sdc_abs)
        overlay["pnr_sdc_path"] = rel(pnr_sdc_abs)
        overlay["derived_sdc_path"] = rel(signoff_sdc_abs)
    else:
        write_text(derived_sdc_abs, derived_sdc_text)
        overlay.pop("signoff_sdc_path", None)
        overlay.pop("pnr_sdc_path", None)
        overlay["derived_sdc_path"] = rel(derived_sdc_abs)

    overlay["design_key"] = design_key
    overlay["top_module"] = top_module
    overlay["source_sdc_path"] = rel(source_sdc_path)
    write_json(clean_baseline_overlay_path(design_key), overlay)
    return overlay


def apply_design_closure_overlay(config: dict[str, Any], design_key: str, overlay: dict[str, Any]) -> None:
    derived_sdc_abs = resolve_repo_path(
        overlay.get("derived_sdc_path"),
        default=clean_baseline_sdc_path(design_key),
    )
    pnr_sdc_abs = resolve_repo_path(overlay.get("pnr_sdc_path"), default=derived_sdc_abs)
    signoff_sdc_abs = resolve_repo_path(overlay.get("signoff_sdc_path"), default=derived_sdc_abs)
    clean_target_clock_ns = overlay.get("clean_target_clock_ns")
    if clean_target_clock_ns is not None:
        config["CLOCK_PERIOD"] = float(clean_target_clock_ns)

    config["PNR_SDC_FILE"] = str(pnr_sdc_abs.resolve())
    config["SIGNOFF_SDC_FILE"] = str(signoff_sdc_abs.resolve())

    for key, value in dict(overlay.get("closure_profile", {})).items():
        if key in INTERNAL_CLOSURE_PROFILE_KEYS:
            continue
        config[key] = value

    config["stage_notes"]["closure_overlay"] = {
        "overlay_path": rel(clean_baseline_overlay_path(design_key)),
        "source_run_tag": overlay.get("source_run_tag") or "canonical_resolved",
        "source_sdc_path": overlay.get("source_sdc_path") or "unavailable",
        "derived_sdc_path": overlay.get("derived_sdc_path") or "unavailable",
        "pnr_sdc_path": overlay.get("pnr_sdc_path") or overlay.get("derived_sdc_path") or "unavailable",
        "signoff_sdc_path": overlay.get("signoff_sdc_path") or overlay.get("derived_sdc_path") or "unavailable",
        "clean_target_clock_ns": clean_target_clock_ns,
        "notes": [
            "This closure overlay is design-local and only applies to core__flow__P4.",
            "rst_n is treated as an asynchronous control and is removed from ordinary setup/hold closure.",
        ],
    }


def generate_config(
    design_key: str,
    arch: str,
    manifest: dict[str, Any],
    rtl_snapshot_tag: str,
    force_absolute: bool = False,
    closure_overlay: dict[str, Any] | None = None,
) -> dict[str, Any]:
    config_dir = design_config_dir(design_key)
    src_abs = [str((REPO_ROOT / item).resolve()) for item in manifest["explicit_verilog_files"]]
    include_abs = [str((REPO_ROOT / item).resolve()) for item in manifest["explicit_include_dirs_ordered"]]
    pin_count = estimated_core_top_pin_count(arch, manifest["P"])
    config = {
        "DESIGN_NAME": manifest["top_module"],
        "VERILOG_FILES": src_abs,
        "VERILOG_INCLUDE_DIRS": include_abs,
        "VERILOG_DEFINES": manifest["explicit_verilog_defines"],
        "CLOCK_PORT": "clk",
        "CLOCK_PERIOD": 10.0,
        "FP_CORE_UTIL": 40,
        "PL_TARGET_DENSITY_PCT": 55,
        "RUN_CTS": True,
        "DESIGN_IS_CORE": False,
        "stage_notes": {
            "design_key": design_key,
            "scope": "owner1_core_only",
            "arch": arch,
            "rtl_snapshot_tag": rtl_snapshot_tag,
            "estimated_top_pin_count": pin_count,
            "design_dir": str(config_dir.resolve()),
        },
    }
    if force_absolute or pin_count > 450:
        config["FP_SIZING"] = "absolute"
        config["DIE_AREA"] = [0, 0, 2000, 2000]
        config["stage_notes"]["floorplan_override"] = (
            "Absolute die area override applied to avoid IO-placement or perimeter pressure during the core-only run."
        )
    if closure_overlay is not None:
        apply_design_closure_overlay(config, design_key, closure_overlay)
    return config


def sha_map(paths: list[str]) -> dict[str, str]:
    result = {}
    for item in paths:
        abs_path = REPO_ROOT / item
        result[item] = sha256_of_file(abs_path)
    return result


def run_command(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=False,
        env=os.environ.copy(),
    )


def run_design(manifest_path: Path, config_path: Path, run_tag: str, toolchain_probe_path: Path) -> tuple[dict[str, Any], Path]:
    run_proc = run_command(
        [
            sys.executable,
            str(CMP_DIR / "scripts" / "run_design_point.py"),
            "--compile-manifest",
            str(manifest_path),
            "--config",
            str(config_path),
            "--run-tag",
            run_tag,
            "--toolchain-probe",
            str(toolchain_probe_path),
        ]
    )
    if run_proc.returncode != 0:
        raise RuntimeError(run_proc.stderr or run_proc.stdout or "run_design_point.py failed unexpectedly")
    result = json.loads(run_proc.stdout.strip())
    resolved_json = REPO_ROOT / result["resolved_json"]

    extract_proc = run_command(
        [
            sys.executable,
            str(CMP_DIR / "scripts" / "extract_openlane_artifacts.py"),
            "--resolved-json",
            str(resolved_json),
        ]
    )
    if extract_proc.returncode != 0:
        raise RuntimeError(
            extract_proc.stderr or extract_proc.stdout or "extract_openlane_artifacts.py failed unexpectedly"
        )
    return result, resolved_json


def should_retry_floorplan_failure(design_key: str, p_value: int) -> bool:
    artifact_log = CMP_DIR / "artifacts" / "core" / ("broadcast" if "broadcast" in design_key else "flow") / f"P{p_value}" / "logs" / "run_design_point.log"
    if not artifact_log.exists():
        return False
    text = artifact_log.read_text(encoding="utf-8", errors="ignore")
    return any(token in text for token in FLOORPLAN_RETRY_TOKENS)


def copy_if_exists(src: Path, dst: Path) -> None:
    if not src.exists():
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def snapshot_stage3_design_run(
    rtl_identity: dict[str, Any],
    manifest_path: Path,
    config_path: Path,
    resolved: dict[str, Any],
    retried: bool,
) -> str:
    snapshot_tag = str(rtl_identity.get("snapshot_tag", "owner1_rtl_unlabeled"))
    design_key = resolved["design_key"]
    run_tag = resolved["run_tag"]
    snapshot_dir = CMP_DIR / "snapshots" / snapshot_tag / "stage3" / f"{design_key}__{run_tag}"
    snapshot_dir.mkdir(parents=True, exist_ok=True)

    copy_if_exists(manifest_path, snapshot_dir / "compile_manifest.yaml")
    copy_if_exists(config_path, snapshot_dir / "config.json")
    write_json(snapshot_dir / "resolved.json", resolved)
    write_json(snapshot_dir / "rtl_identity.json", rtl_identity)
    write_json(
        snapshot_dir / "snapshot_metadata.json",
        {
            "snapshot_tag": snapshot_tag,
            "design_key": design_key,
            "run_tag": run_tag,
            "status": resolved["status"],
            "retried": retried,
            "canonical_artifact_dir": rel(CMP_DIR / "artifacts" / "core" / resolved["arch"] / f"P{resolved['P']}"),
            "canonical_run_dir": resolved.get("run_dir", "unavailable"),
            "notes": [
                "This snapshot directory is the stable per-run reference for the current owner1 RTL baseline.",
                "Canonical artifacts under openlane_cmp/artifacts/ may be updated by later reruns, so this snapshot preserves the per-run inputs and resolved status.",
            ],
        },
    )

    run_dir_text = resolved.get("run_dir")
    if run_dir_text and run_dir_text != "unavailable":
        run_dir = REPO_ROOT / run_dir_text
        if run_dir.exists():
            symlink_path(run_dir, snapshot_dir / "run_dir")

    artifact_dir = CMP_DIR / "artifacts" / "core" / resolved["arch"] / f"P{resolved['P']}"
    copy_if_exists(artifact_dir / "final_metrics.json", snapshot_dir / "normalized_artifacts" / "final_metrics.json")
    copy_if_exists(artifact_dir / "final_metrics.csv", snapshot_dir / "normalized_artifacts" / "final_metrics.csv")
    copy_if_exists(artifact_dir / "resolved.json", snapshot_dir / "normalized_artifacts" / "resolved.json")
    copy_if_exists(artifact_dir / "logs" / "run_design_point.log", snapshot_dir / "normalized_artifacts" / "run_design_point.log")
    return rel(snapshot_dir)


def snapshot_stage3_core_outputs(rtl_identity: dict[str, Any], run_tag: str) -> str:
    snapshot_tag = str(rtl_identity.get("snapshot_tag", "owner1_rtl_unlabeled"))
    batch_dir = CMP_DIR / "snapshots" / snapshot_tag / "stage3" / f"_batch__{run_tag}"
    batch_dir.mkdir(parents=True, exist_ok=True)

    copy_if_exists(CMP_DIR / "notes" / "core_stage_summary.md", batch_dir / "notes" / "core_stage_summary.md")
    copy_if_exists(CMP_DIR / "notes" / "stage_3_summary.md", batch_dir / "notes" / "stage_3_summary.md")
    copy_if_exists(META_DIR / "stage3_toolchain_probe.json", batch_dir / "meta" / "stage3_toolchain_probe.json")
    write_json(batch_dir / "rtl_identity.json", rtl_identity)

    extracted_dir = CMP_DIR / "extracted"
    core_only_dir = batch_dir / "extracted_core_only"
    core_only_dir.mkdir(parents=True, exist_ok=True)
    for name in ("run_manifest.csv", "step_manifest.csv", "metrics_flat.csv", "metrics_curated.csv"):
        src = extracted_dir / name
        if not src.exists():
            continue
        with src.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            rows = list(reader)
            fieldnames = list(reader.fieldnames or [])
        filtered = [row for row in rows if row.get("design_key", "").startswith("core__")]
        with (core_only_dir / name).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(fieldnames))
            writer.writeheader()
            for row in filtered:
                writer.writerow(row)

    write_text(
        batch_dir / "notes" / "snapshot_scope.md",
        "\n".join(
            [
                "# Stage3 Snapshot Scope",
                "",
                f"- Snapshot tag: `{snapshot_tag}`",
                f"- Batch run tag prefix: `{run_tag}`",
                "- These copied CSVs contain only the current core rows so they stay distinct from historical array archive rows and older residual artifacts elsewhere in the workspace.",
                "",
            ]
        ),
    )
    return rel(batch_dir)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--design-key", action="append", default=[])
    parser.add_argument("--run-tag", default=None)
    parser.add_argument("--postprocess-only", action="store_true")
    args = parser.parse_args()

    ensure_tmp_env()
    source_sets = load_jsonish(META_DIR / "source_sets.yaml")
    design_points = load_jsonish(META_DIR / "design_points.yaml")
    rtl_identity = load_current_owner1_rtl_identity()
    rtl_snapshot_tag = str(rtl_identity.get("snapshot_tag", "owner1_rtl_unlabeled"))
    run_tag = args.run_tag or f"stage3_core__{rtl_snapshot_tag}__{utc_now().replace(':', '').replace('-', '')}"
    toolchain_probe = detect_toolchain()
    toolchain_probe_path = META_DIR / "stage3_toolchain_probe.json"
    write_json(toolchain_probe_path, toolchain_probe)

    flow_freeze = load_jsonish(META_DIR / "flow_freeze.json")
    flow_freeze["stage3_core_defaults"] = {
        "scope": "owner1_core_only",
        "rtl_snapshot_tag": rtl_snapshot_tag,
        "owner1_rtl_hashes": rtl_identity.get("owner1_rtl_hashes", {}),
        "target_clock_ns": 10.0,
        "clock_port": "clk",
        "fp_core_util": 40,
        "pl_target_density_pct": 55,
        "run_cts": True,
        "pdk_root": toolchain_probe["env"].get("PDK_ROOT") or "unavailable",
        "pdk": toolchain_probe["env"].get("PDK") or "unavailable",
        "std_cell_library": toolchain_probe["env"].get("STD_CELL_LIBRARY") or "unavailable",
        "toolchain_variant": toolchain_probe.get("recommended_variant") or "unavailable",
        "notes": [
            "These are the planned frozen settings for STAGE3 core-only runs.",
            "Archived array outputs remain untouched while core rows are merged into extracted CSVs.",
        ],
    }
    write_json(META_DIR / "flow_freeze.json", flow_freeze)

    prepared: list[dict[str, str]] = []
    results_summary: list[dict[str, Any]] = []
    snapshot_paths: list[str] = []
    if not args.postprocess_only:
        core_points = [key for key in sorted(design_points) if key.startswith("core__")]
        if args.design_key:
            selected = set(args.design_key)
            missing = sorted(selected - set(core_points))
            if missing:
                raise RuntimeError("Unknown core design keys requested: " + ", ".join(missing))
            core_points = [key for key in core_points if key in selected]

        for design_key in core_points:
            stage, arch, p_value = parse_design_key(design_key)
            source_set_name = f"{stage}__{arch}"
            source_set = source_sets[source_set_name]

            generated_source_files: list[str] = []
            explicit_source_files = list(source_set["explicit_source_files"])
            if arch == "broadcast":
                impl_rel = f"openlane_cmp/wrappers/{design_key}__mac_array_pxp_openlane.v"
                write_text(REPO_ROOT / impl_rel, render_broadcast_mac_array_impl())
                generated_source_files.append(impl_rel)
                core_rel = f"openlane_cmp/wrappers/{design_key}__gemm_core_openlane.v"
                write_text(REPO_ROOT / core_rel, render_broadcast_core_impl())
                generated_source_files.append(core_rel)
                explicit_source_files = [
                    item
                    for item in explicit_source_files
                    if not item.endswith("mac_array_pxp.v") and not item.endswith("gemm_core.v")
                ]

            include_dirs = list(source_set["frozen_include_dirs"]) + list(source_set["explicit_include_dirs_ordered"])
            frozen_include_files = [
                f"openlane_cmp/frozen_includes/{arch}/accel.vh",
                "openlane_cmp/frozen_includes/shared/accel.vh",
            ]
            frozen_include_files = [item for item in frozen_include_files if (REPO_ROOT / item).exists()]
            source_files = generated_source_files + explicit_source_files
            explicit_defines = [f"ACCEL_P={p_value}"]

            manifest = {
                "design_key": design_key,
                "stage": stage,
                "arch": arch,
                "P": p_value,
                "target_clock_ns": 10.0,
                "top_module": "gemm_core",
                "wrapper_module": "gemm_core",
                "explicit_verilog_files": source_files,
                "explicit_include_dirs_ordered": include_dirs,
                "explicit_verilog_defines": explicit_defines,
                "frozen_include_files": frozen_include_files,
                "source_set_name": source_set_name,
                "source_profile": f"{arch}_profile",
                "rtl_snapshot_tag": rtl_snapshot_tag,
                "sha256_of_all_inputs": {
                    **sha_map(source_files),
                    **sha_map(frozen_include_files),
                },
                "notes": [
                    f"Current owner1 RTL snapshot tag: {rtl_snapshot_tag}.",
                    "P is controlled by compile-time define ACCEL_P.",
                    "This core-only stage is restricted to owner1 or owner1old RTL plus the selected frozen include profile.",
                    "Broadcast core runs replace mac_array_pxp with a generated OpenLane-compatible shim while preserving the gemm_core module boundary.",
                    "Broadcast core runs also replace gemm_core with a generated shim that adds explicit combinational defaults for a_addr_tmp and b_addr_tmp to avoid false latch inference during lint.",
                    "No rtl/onwer2, rtl/owner3, or full-top sources are permitted in this manifest.",
                ],
            }
            manifest_path = META_DIR / "compile_manifests" / f"{design_key}.yaml"
            write_json(manifest_path, manifest)

            config_dir = CMP_DIR / "configs" / design_key
            config_dir.mkdir(parents=True, exist_ok=True)
            config_path = config_dir / "config.json"
            closure_overlay = prepare_design_closure_overlay(design_key, manifest)
            write_json(
                config_path,
                generate_config(
                    design_key,
                    arch,
                    manifest,
                    rtl_snapshot_tag,
                    closure_overlay=closure_overlay,
                ),
            )
            prepared_item = {"design_key": design_key, "manifest": rel(manifest_path), "config": rel(config_path)}
            if closure_overlay is not None:
                prepared_item["closure_overlay"] = rel(clean_baseline_overlay_path(design_key))
                prepared_item["derived_sdc_path"] = str(closure_overlay.get("derived_sdc_path", "unavailable"))
            prepared.append(prepared_item)

            result, resolved_json = run_design(manifest_path, config_path, run_tag, toolchain_probe_path)
            final_run_tag = run_tag
            retried = False

            if result["status"] == "failed" and should_retry_floorplan_failure(design_key, p_value):
                retry_tag = f"{run_tag}_{arch}_P{p_value}_floorplan_fix1"
                write_json(
                    config_path,
                    generate_config(
                        design_key,
                        arch,
                        manifest,
                        rtl_snapshot_tag,
                        force_absolute=True,
                        closure_overlay=closure_overlay,
                    ),
                )
                result, resolved_json = run_design(manifest_path, config_path, retry_tag, toolchain_probe_path)
                final_run_tag = retry_tag
                retried = True

            resolved = load_jsonish(resolved_json)
            resolved["rtl_snapshot_tag"] = rtl_snapshot_tag
            write_json(resolved_json, resolved)
            snapshot_dir = snapshot_stage3_design_run(
                rtl_identity=rtl_identity,
                manifest_path=manifest_path,
                config_path=config_path,
                resolved=resolved,
                retried=retried,
            )
            snapshot_paths.append(snapshot_dir)
            results_summary.append(
                {
                    "design_key": design_key,
                    "status": resolved["status"],
                    "run_tag": final_run_tag,
                    "retried": retried,
                    "snapshot_dir": snapshot_dir,
                }
            )

    aggregate_proc = run_command(
        [
            sys.executable,
            str(CMP_DIR / "scripts" / "extract_curated_metrics.py"),
            "--stage",
            "core",
            "--run-tag",
            run_tag,
        ]
    )
    if aggregate_proc.returncode != 0:
        raise RuntimeError(
            aggregate_proc.stderr or aggregate_proc.stdout or "extract_curated_metrics.py failed unexpectedly"
        )

    with (CMP_DIR / "extracted" / "run_manifest.csv").open(encoding="utf-8", newline="") as handle:
        import csv

        successful_designs = [
            row["design_key"]
            for row in csv.DictReader(handle)
            if row["stage"] == "core"
            and row["status"] == "succeeded"
            and (not args.design_key or row["design_key"] in set(args.design_key))
        ]

    for design_key in successful_designs:
        wire_proc = run_command(
            [
                sys.executable,
                str(CMP_DIR / "scripts" / "run_openroad_wire_reports.py"),
                "--design-key",
                design_key,
            ]
        )
        if wire_proc.returncode != 0:
            raise RuntimeError(
                wire_proc.stderr or wire_proc.stdout or "run_openroad_wire_reports.py failed unexpectedly"
            )

    deep_proc = run_command(
        [
            sys.executable,
            str(CMP_DIR / "scripts" / "aggregate_all_metrics.py"),
            "--stage",
            "core",
        ]
    )
    if deep_proc.returncode != 0:
        raise RuntimeError(
            deep_proc.stderr or deep_proc.stdout or "aggregate_all_metrics.py failed unexpectedly"
        )

    blocked_count = sum(1 for item in results_summary if item["status"] == "blocked")
    succeeded_count = sum(1 for item in results_summary if item["status"] == "succeeded")
    failed_count = sum(1 for item in results_summary if item["status"] == "failed")
    retried_points = [item for item in results_summary if item["retried"]]

    notes = [
        "# Core Stage Summary",
        "",
        f"- Run tag: `{run_tag}`",
        f"- Prepared core design points: {len(prepared)}",
        f"- OpenLane toolchain available: {toolchain_probe['available']}",
        f"- Succeeded runs: {succeeded_count}",
        f"- Failed runs: {failed_count}",
        f"- Blocked runs: {blocked_count}",
        f"- Retried after floorplan pressure: {len(retried_points)}",
        "",
        "## Toolchain Probe",
        "",
    ]
    if toolchain_probe["available"]:
        notes.append(f"- Native OpenLane variant: `{toolchain_probe.get('recommended_variant')}`")
    for reason in toolchain_probe["blocking_reasons"]:
        notes.append(f"- {reason}")
    for warning in toolchain_probe.get("warnings", []):
        notes.append(f"- Warning: {warning}")
    notes.extend(["", "## Prepared Inputs", ""])
    for item in prepared:
        line = f"- {item['design_key']}: manifest `{item['manifest']}`, config `{item['config']}`"
        if item.get("closure_overlay"):
            line += (
                f", closure overlay `{item['closure_overlay']}`, "
                f"derived SDC `{item.get('derived_sdc_path', 'unavailable')}`"
            )
        notes.append(line)
    notes.extend(["", "## Run Outcomes", ""])
    for item in results_summary:
        retry_note = " (floorplan retry used)" if item["retried"] else ""
        notes.append(f"- {item['design_key']}: `{item['status']}` via run tag `{item['run_tag']}`{retry_note}")

    summary_lines = [
        "# STAGE3 Summary",
        "",
        f"- Timestamp: {utc_now()}",
        f"- RTL snapshot tag: `{rtl_snapshot_tag}`",
        f"- Run tag prefix: `{run_tag}`",
        f"- Prepared compile manifests/configs: {len(prepared)} core design points.",
        f"- Run results: {succeeded_count} succeeded, {failed_count} failed, {blocked_count} blocked.",
        f"- Floorplan retries used: {len(retried_points)}.",
        f"- Per-run snapshots are stored under `openlane_cmp/snapshots/{rtl_snapshot_tag}/stage3/` to keep the current owner1 RTL outputs distinct from older residual artifacts.",
        "- Core rows were merged into `extracted/run_manifest.csv`, `step_manifest.csv`, `metrics_flat.csv`, `metrics_curated.csv`, and the deeper extraction CSVs without deleting archived array rows.",
        "- Successful core points received normalized artifacts and custom wirelength reports under `artifacts/core/<arch>/P<p>/`.",
        "- `failure_log.jsonl` remains the audit log for blocked or failed design points.",
        "",
    ]
    write_text(CMP_DIR / "notes" / "stage_3_summary.md", "\n".join(summary_lines))
    if results_summary:
        notes.extend(["", "## Snapshot Directories", ""])
        for item in results_summary:
            notes.append(f"- {item['design_key']}: `{item['snapshot_dir']}`")
    write_text(CMP_DIR / "notes" / "core_stage_summary.md", "\n".join(notes) + "\n")
    batch_snapshot_dir = snapshot_stage3_core_outputs(rtl_identity, run_tag)
    notes.extend(["", "## Batch Snapshot", "", f"- `{batch_snapshot_dir}`"])
    write_text(CMP_DIR / "notes" / "core_stage_summary.md", "\n".join(notes) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
