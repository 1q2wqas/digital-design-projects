#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from olcmp_common import (
    CMP_DIR,
    META_DIR,
    append_jsonl,
    detect_toolchain,
    ensure_tmp_env,
    load_jsonish,
    rel,
    symlink_path,
    utc_now,
    write_json,
    write_text,
)


def load_toolchain_probe(path: Path | None) -> dict:
    if path is None:
        return detect_toolchain()
    return load_jsonish(path)


def build_openlane_command(toolchain_probe: dict, config_path: Path, run_tag: str) -> tuple[list[str], dict[str, str]]:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    ensure_tmp_env()

    if toolchain_probe.get("openlane2_root"):
        existing = env.get("PYTHONPATH")
        env["PYTHONPATH"] = toolchain_probe["openlane2_root"] + (os.pathsep + existing if existing else "")

    config = load_jsonish(config_path)
    if toolchain_probe.get("recommended_variant") == "openlane_cli" and toolchain_probe.get("openlane_cli"):
        command = [toolchain_probe["openlane_cli"]]
    else:
        command = [sys.executable, "-B", "-m", "openlane"]
    command.extend(["--design-dir", str(config_path.parent)])
    command.extend(["--run-tag", run_tag, "--overwrite"])
    if pdk_root := toolchain_probe["env"].get("PDK_ROOT"):
        command.extend(["--pdk-root", pdk_root])
    if pdk := toolchain_probe["env"].get("PDK"):
        command.extend(["--pdk", pdk])
    if scl := toolchain_probe["env"].get("STD_CELL_LIBRARY"):
        command.extend(["--scl", scl])
    command.append(str(config_path))
    return command, env


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--compile-manifest", required=True)
    parser.add_argument("--config", required=True)
    parser.add_argument("--run-tag", required=True)
    parser.add_argument("--toolchain-probe", default=None)
    args = parser.parse_args()

    ensure_tmp_env()
    compile_manifest_path = Path(args.compile_manifest).resolve()
    config_path = Path(args.config).resolve()
    compile_manifest = load_jsonish(compile_manifest_path)
    toolchain_probe = load_toolchain_probe(Path(args.toolchain_probe) if args.toolchain_probe else None)

    design_key = compile_manifest["design_key"]
    stage = compile_manifest["stage"]
    arch = compile_manifest["arch"]
    p_value = compile_manifest["P"]

    artifact_dir = CMP_DIR / "artifacts" / stage / arch / f"P{p_value}"
    logs_dir = artifact_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    run_log = logs_dir / "run_design_point.log"

    started_at_utc = utc_now()
    resolved = {
        "timestamp_utc": started_at_utc,
        "started_at_utc": started_at_utc,
        "design_key": design_key,
        "stage": stage,
        "arch": arch,
        "P": p_value,
        "run_tag": args.run_tag,
        "compile_manifest": rel(compile_manifest_path),
        "config_path": rel(config_path),
        "wrapper_module": compile_manifest["wrapper_module"],
        "top_module": compile_manifest["top_module"],
        "source_files": compile_manifest["explicit_verilog_files"],
        "include_dirs": compile_manifest["explicit_include_dirs_ordered"],
        "defines": compile_manifest["explicit_verilog_defines"],
        "planned_run_dir": rel(config_path.parent / "runs" / args.run_tag),
        "toolchain_probe": toolchain_probe,
    }

    if not toolchain_probe["available"]:
        write_text(run_log, "\n".join(toolchain_probe["blocking_reasons"]) + "\n")
        resolved["status"] = "blocked"
        resolved["finished_at_utc"] = utc_now()
        resolved["notes"] = [
            "OpenLane run not attempted because the toolchain probe failed.",
            "Preparation artifacts are still valid and reusable for later reruns.",
        ]
        resolved["run_dir"] = "unavailable"
        write_json(artifact_dir / "resolved.json", resolved)
        write_json(
            artifact_dir / "final_metrics.json",
            {
                "design_key": design_key,
                "run_tag": args.run_tag,
                "status": "blocked",
                "reason": toolchain_probe["blocking_reasons"],
            },
        )
        write_text(
            artifact_dir / "final_metrics.csv",
            "metric_key,metric_value\nstatus,blocked\n",
        )
        append_jsonl(
            META_DIR / "failure_log.jsonl",
            {
                "timestamp_utc": utc_now(),
                "design_key": design_key,
                "stage": stage,
                "arch": arch,
                "P": p_value,
                "failure_phase": "toolchain_check",
                "command": "toolchain probe before OpenLane run",
                "source_files": compile_manifest["explicit_verilog_files"],
                "include_dirs": compile_manifest["explicit_include_dirs_ordered"],
                "defines": compile_manifest["explicit_verilog_defines"],
                "run_tag": args.run_tag,
                "short_error": toolchain_probe["blocking_reasons"][0],
                "suspected_cause": "; ".join(toolchain_probe["blocking_reasons"]),
                "retryable": True,
                "notes": "This attempt ran without a prepared native OpenLane shell or equivalent toolchain wrapper.",
            },
        )
        print(json.dumps({"status": "blocked", "resolved_json": rel(artifact_dir / "resolved.json")}))
        return 0

    command, env = build_openlane_command(toolchain_probe, config_path, args.run_tag)
    start = time.time()
    proc = subprocess.run(
        command,
        cwd=config_path.parent,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    elapsed = time.time() - start
    write_text(run_log, proc.stdout + proc.stderr)

    run_dir = config_path.parent / "runs" / args.run_tag
    resolved["command"] = command
    resolved["run_dir"] = rel(run_dir) if run_dir.exists() else "unavailable"
    resolved["runtime_sec"] = round(elapsed, 3)
    resolved["finished_at_utc"] = utc_now()
    if toolchain_probe.get("warnings"):
        resolved.setdefault("notes", []).extend(toolchain_probe["warnings"])

    if proc.returncode == 0 and run_dir.exists():
        resolved["status"] = "succeeded"
        resolved["notes"] = resolved.get("notes", []) + ["OpenLane completed successfully."]
        symlink_path(run_dir, CMP_DIR / "raw_runs" / f"{design_key}__{args.run_tag}")
    else:
        resolved["status"] = "failed"
        resolved["notes"] = resolved.get("notes", []) + ["OpenLane returned a non-zero exit code or no run directory was produced."]
        append_jsonl(
            META_DIR / "failure_log.jsonl",
            {
                "timestamp_utc": utc_now(),
                "design_key": design_key,
                "stage": stage,
                "arch": arch,
                "P": p_value,
                "failure_phase": "openlane_run",
                "command": " ".join(command),
                "source_files": compile_manifest["explicit_verilog_files"],
                "include_dirs": compile_manifest["explicit_include_dirs_ordered"],
                "defines": compile_manifest["explicit_verilog_defines"],
                "run_tag": args.run_tag,
                "short_error": (proc.stderr.strip().splitlines() or ["OpenLane run failed"])[0],
                "suspected_cause": "See artifact log for the full OpenLane stderr/stdout output.",
                "retryable": True,
                "notes": "Run command executed but did not complete successfully.",
            },
        )

    write_json(artifact_dir / "resolved.json", resolved)
    print(json.dumps({"status": resolved["status"], "resolved_json": rel(artifact_dir / "resolved.json")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
