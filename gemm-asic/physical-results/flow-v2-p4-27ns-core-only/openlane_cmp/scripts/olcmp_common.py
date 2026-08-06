#!/usr/bin/env python3

from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
CMP_DIR = REPO_ROOT / "openlane_cmp"
META_DIR = CMP_DIR / "meta"
TMP_DIR = CMP_DIR / "tmp"
CURRENT_OWNER1_RTL_IDENTITY_PATH = META_DIR / "current_owner1_rtl_identity.json"


def ensure_tmp_env() -> None:
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    for key in ("TMPDIR", "TEMP", "TMP"):
        os.environ[key] = str(TMP_DIR)


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def rel(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def load_jsonish(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_current_owner1_rtl_identity() -> dict[str, Any]:
    if CURRENT_OWNER1_RTL_IDENTITY_PATH.exists():
        data = load_jsonish(CURRENT_OWNER1_RTL_IDENTITY_PATH)
        if isinstance(data, dict) and data.get("snapshot_tag"):
            return data
    return {
        "generated_at_utc": utc_now(),
        "snapshot_tag": "owner1_rtl_unlabeled",
        "active_scope": "owner1_core_only",
        "owner1_rtl_hashes": {},
        "notes": [
            "No current_owner1_rtl_identity.json file was present, so the workflow fell back to an unlabeled owner1 RTL identity.",
            "Create or refresh openlane_cmp/meta/current_owner1_rtl_identity.json before STAGE3 when old residual artifacts must be kept clearly separated.",
        ],
    }


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=False) + "\n", encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=False) + "\n")


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def sha256_of_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def flatten_metrics(obj: Any, prefix: str = "") -> dict[str, Any]:
    flat: dict[str, Any] = {}
    if isinstance(obj, dict):
        for key, value in obj.items():
            next_prefix = f"{prefix}.{key}" if prefix else str(key)
            flat.update(flatten_metrics(value, next_prefix))
    elif isinstance(obj, list):
        for idx, value in enumerate(obj):
            next_prefix = f"{prefix}[{idx}]"
            flat.update(flatten_metrics(value, next_prefix))
    else:
        flat[prefix] = obj
    return flat


def parse_design_key(design_key: str) -> tuple[str, str, int]:
    stage, arch, p_text = design_key.split("__")
    return stage, arch, int(p_text[1:])


def find_openlane2_root() -> Path | None:
    candidates = []
    if env_root := os.environ.get("OPENLANE2_ROOT"):
        candidates.append(Path(env_root))
    candidates.append(Path("/home/haoyu/openlane2"))
    for candidate in candidates:
        if (candidate / "openlane" / "__main__.py").exists():
            return candidate
    return None


def run_command_capture(command: list[str], env: dict[str, str] | None = None, timeout: int = 60) -> dict[str, Any]:
    proc = subprocess.run(
        command,
        cwd=REPO_ROOT,
        env=env or os.environ.copy(),
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    return {
        "command": command,
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "combined": proc.stdout + proc.stderr,
    }


def detect_toolchain() -> dict[str, Any]:
    ensure_tmp_env()
    openlane2_root = find_openlane2_root()
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if openlane2_root is not None:
        env["PYTHONPATH"] = str(openlane2_root) + (
            os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
        )

    module_probe: dict[str, Any] | None = None
    if openlane2_root is not None:
        module_probe = run_command_capture(
            [sys.executable, "-B", "-m", "openlane", "--help"],
            env=env,
            timeout=30,
        )

    volare_root = Path("/home/haoyu/.volare/volare")
    available_pdks = sorted(path.name for path in volare_root.iterdir() if path.is_dir()) if volare_root.exists() else []

    blocking_reasons: list[str] = []
    warnings: list[str] = []
    runnable_python_module = module_probe is not None and module_probe["returncode"] == 0
    if not runnable_python_module:
        if module_probe is None:
            blocking_reasons.append("OpenLane2 Python module checkout was not found.")
        else:
            stderr = module_probe["combined"].strip().splitlines()
            detail = stderr[0] if stderr else "OpenLane Python module probe failed."
            blocking_reasons.append(f"OpenLane2 Python module is not runnable: {detail}")

    openlane_cli = shutil.which("openlane")
    openroad_cli = shutil.which("openroad")
    yosys_cli = shutil.which("yosys")
    docker_cli = shutil.which("docker")

    if openlane_cli is None and not runnable_python_module:
        blocking_reasons.append("No runnable OpenLane CLI is available in PATH.")
    native_flow_ready = openroad_cli is not None and yosys_cli is not None
    if openroad_cli is None:
        blocking_reasons.append("OpenROAD executable is not available in PATH.")
    if yosys_cli is None:
        blocking_reasons.append("Yosys executable is not available in PATH.")
    if docker_cli is None:
        if native_flow_ready:
            warnings.append("Docker executable is not available, but native OpenLane execution is available.")
        else:
            blocking_reasons.append("Docker executable is not available, so containerized OpenLane fallback is unavailable.")
    if not os.environ.get("PDK_ROOT") and not available_pdks:
        blocking_reasons.append("No PDK_ROOT environment variable or discoverable Volare PDK cache was found.")

    available = False
    variant = None
    if runnable_python_module and native_flow_ready:
        available = True
        variant = "openlane2_python_module"
    elif openlane_cli is not None and native_flow_ready:
        available = True
        variant = "openlane_cli"

    return {
        "detected_at_utc": utc_now(),
        "available": available,
        "recommended_variant": variant,
        "openlane_cli": openlane_cli,
        "openlane2_root": str(openlane2_root) if openlane2_root else None,
        "openroad_cli": openroad_cli,
        "yosys_cli": yosys_cli,
        "docker_cli": docker_cli,
        "python_executable": sys.executable,
        "module_probe": module_probe,
        "env": {
            "PDK_ROOT": os.environ.get("PDK_ROOT"),
            "PDK": os.environ.get("PDK"),
            "STD_CELL_LIBRARY": os.environ.get("STD_CELL_LIBRARY"),
            "TMPDIR": os.environ.get("TMPDIR"),
        },
        "volare_root": str(volare_root) if volare_root.exists() else None,
        "available_pdks": available_pdks,
        "blocking_reasons": blocking_reasons,
        "warnings": warnings,
    }


def symlink_path(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        dst.unlink()
    dst.symlink_to(src)


def metric_key_map() -> dict[str, dict[str, Any]]:
    return {
        "die_area": {
            "preferred_keys": ["design__die__area", "die_area"],
            "regex_hints": ["die.*area"],
        },
        "core_area": {
            "preferred_keys": ["design__core__area", "core_area"],
            "regex_hints": ["core.*area"],
        },
        "stdcell_area": {
            "preferred_keys": ["design__instance__area", "stdcell_area", "cell_area"],
            "regex_hints": ["std.*cell.*area", "instance.*area"],
        },
        "utilization": {
            "preferred_keys": ["design__instance__utilization", "utilization"],
            "regex_hints": ["util"],
        },
        "setup_wns": {
            "preferred_keys": ["timing__setup__wns", "setup__wns", "wns"],
            "regex_hints": ["setup.*wns"],
        },
        "setup_tns": {
            "preferred_keys": ["timing__setup__tns", "setup__tns", "tns"],
            "regex_hints": ["setup.*tns"],
        },
        "hold_wns": {
            "preferred_keys": ["timing__hold__wns", "hold__wns"],
            "regex_hints": ["hold.*wns"],
        },
        "hold_tns": {
            "preferred_keys": ["timing__hold__tns", "hold__tns"],
            "regex_hints": ["hold.*tns"],
        },
        "max_cap_violations": {
            "preferred_keys": ["design__max_cap__violations", "max_cap_violations"],
            "regex_hints": ["max.*cap.*viol"],
        },
        "max_slew_violations": {
            "preferred_keys": ["design__max_slew_violation__count", "design__max_slew__violations", "max_slew_violations"],
            "regex_hints": ["max.*slew.*viol"],
        },
        "setup_violations": {
            "preferred_keys": ["timing__setup_vio__count", "setup_violations"],
            "regex_hints": ["setup.*vio"],
        },
        "hold_violations": {
            "preferred_keys": ["timing__hold_vio__count", "hold_violations"],
            "regex_hints": ["hold.*vio"],
        },
        "total_wirelength_global": {
            "preferred_keys": ["route__wirelength__estimated", "total_wirelength_global"],
            "regex_hints": ["wirelength.*estimated", "global.*wirelength"],
        },
        "total_wirelength_detailed": {
            "preferred_keys": ["route__wirelength", "total_wirelength_detailed"],
            "regex_hints": ["wirelength"],
        },
        "antenna_count": {
            "preferred_keys": ["antenna__violating__nets", "antenna_count"],
            "regex_hints": ["antenna"],
        },
        "tr_drc_count": {
            "preferred_keys": ["route__drc_errors", "tr_drc_count"],
            "regex_hints": ["tr.*drc", "route.*drc"],
        },
        "magic_drc_count": {
            "preferred_keys": ["magic__drc_error__count", "magic_drc_count"],
            "regex_hints": ["magic.*drc"],
        },
        "klayout_drc_count": {
            "preferred_keys": ["klayout__drc_error__count", "klayout_drc_count"],
            "regex_hints": ["klayout.*drc"],
        },
        "worst_ir_drop": {
            "preferred_keys": ["design_powergrid__drop__worst", "ir__drop__worst", "worst_ir_drop"],
            "regex_hints": ["ir.*drop.*worst", "powergrid.*drop.*worst", "voltage.*worst"],
        },
    }


def empty_numeric() -> str:
    return "NaN"


def unavailable() -> str:
    return "unavailable"
