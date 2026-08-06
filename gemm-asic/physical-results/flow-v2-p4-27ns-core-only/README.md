# core__flow__P4 Clean Baseline Repro Package

This package contains the non-RTL support files needed to reproduce the clean
`core__flow__P4` baseline.

Clean Stage3 run:

```text
clean_core_flow_p4_targeted_t12_27p0_20260427T103419Z
```

Clean closure knobs:

```text
CLOCK_PERIOD = 27.0 ns
PL_TARGET_DENSITY_PCT = 42
PL/GRT hold margin = 0.65
PL/GRT hold max buffer pct = 100
GRT wire length = 60
GRT slew pct = 50
GRT cap pct = 20
PL/GRT allow setup violations = false
```

## What Is Included

- Source-set and compile-manifest isolation for `core__flow__P4`.
- The design-local clean-baseline SDC with async `rst_n` exception.
- OpenLane config/overlay files for the clean run.
- Stage3/Stage4/runbook scripts.
- Toolchain/version snapshot files.
- Trial log and clean-run variable-recognition evidence.
- `openlane_cmp/frozen_includes/flow/accel.vh`, required by the compile manifest.

## What You Still Need

Place this package on top of a repo/workspace containing the RTL files expected
by `openlane_cmp/meta/compile_manifests/core__flow__P4.yaml`:

```text
rtl/owner1_flow_v2/pe_mac.v
rtl/owner1_flow_v2/mac_array_pxp.v
rtl/owner1_flow_v2/gemm_core.v
```

You also need OpenLane2 and the sky130 PDK/volare installation. The runbook
defaults match the original WSL layout:

```text
/home/haoyu/my_designs/liudong
/home/haoyu/openlane2
/home/haoyu/.volare/volare/sky130/versions
```

If your paths differ, edit `openlane_cmp/handoff/core_flow_p4_runbook.sh` or set
the corresponding environment variables before running.

## How To Use

From the target repo root, unpack the zip so the `openlane_cmp/...` paths land
at the repo root:

```bash
unzip core_flow_p4_clean_repro_package_20260427T105356Z.zip
```

Then run:

```bash
cd /home/haoyu/my_designs/liudong
bash openlane_cmp/handoff/core_flow_p4_runbook.sh inspect
bash openlane_cmp/handoff/core_flow_p4_runbook.sh stage3 clean_core_flow_p4_repro_$(date -u +%Y%m%dT%H%M%SZ)
```

After Stage3 succeeds, run Stage4 only for that exact clean Stage3 source run:

```bash
bash openlane_cmp/handoff/core_flow_p4_runbook.sh stage4 core_flow_p4_repro_stage4_$(date -u +%Y%m%dT%H%M%SZ)
```

## Expected Clean Criteria

The clean Stage3 baseline should satisfy:

```text
status = succeeded
setup_wns >= 0
hold_wns >= 0
max_cap_violations = 0
max_slew_violations = 0
antenna_count = 0
tr_drc_count = 0
magic_drc_count = 0
klayout_drc_count = 0
lvs_pass = true
```

The reference clean run also had no `rst_n`/`RESET_B` hits in post-PNR
`violator_list.rpt`.

## Notes

- Do not modify RTL for this reproduction.
- Do not run Stage5/Stage6.
- Do not weaken signoff constraints.
- `rst_n` is treated as async reset only; do not false-path unrelated signals.
