# GEMM ASIC Accelerator and Backend Optimisation

This project combines a Caravel-style signed-INT8 GEMM accelerator with an
AI-assisted OpenLane optimisation workflow. The hardware and backend are related
parts of the same team project, but they remain separate tools in this snapshot.

## Complete team system

The default logical operation is an 8 x 8 matrix multiplication:

```text
C[8x8] = A[8x8] x B[8x8]
```

Inputs are signed INT8 and each output accumulates in signed INT32. The physical
compute array is parameterised by `ACCEL_P`; tests cover `P = 1, 2, 4, 8` while
the controller traverses the full matrix in `P x P` output tiles.

```text
Wishbone interface
       |
stream loaders -> A/B buffers -> GEMM core -> P-wide result rows
       |                              |
       +------------------------------+
                                      v
result serialiser -> raw result memory -> requantisation/ReLU -> max-pooling
```

The companion backend runs an external OpenLane2 design, extracts physical and
sign-off metrics, builds an iteration history, requests structured configuration
changes from an LLM, validates the proposed patch, and applies approved changes
to the next run.

## My compute-core work

My main responsibility was the parameterised compute core in
[`frontend/rtl/`](frontend/rtl/):

- signed INT8 PE/MAC with signed INT32 partial sums;
- parameterised `P x P` array and `gemm_core` controller;
- Broadcast, Flow v1, and Flow v2 architecture variants;
- backend-aware comparison of routing, area, power, and timing behaviour;
- support for the later core-only closure investigation.

### Broadcast baseline

Broadcast uses a simple output-stationary outer-product array. During result
export it exposes all `P^2` accumulators, so the result boundary scales as
`32 x P^2` bits. This is easy to control but creates a wide interface and greater
routing pressure as `P` grows.

### Flow v1: systolic row drain

Flow v1 shifts partial sums downward during `UNLOAD` and exposes only the bottom
row each cycle. The boundary therefore scales as `32 x P` bits. At `P = 4`, the
interface falls from 512 to 128 bits and the report's estimated output storage
falls from 2,048 to 552 bits. Input-skew registers at the array boundary provide
lane alignment.

### Flow v2: scheduled pre-skew

Flow v2 removes the array-side skew-register chains. For lane `t`, the core
forms an effective index such as `k_eff = mac_t - t`, validates it, and uses
per-lane address steering/data gating to inject aligned operands. This reduces
clocked state and local wiring, but the extra address/compare/gating logic adds
combinational depth before the PE array and makes setup timing harder.

## Evidence-backed P=4 results

The figures below are from core-only architecture comparisons under a common
OpenLane/Sky130A methodology; they are not full-chip results.

| Metric | Broadcast | Flow v1 | Flow v2 |
| --- | ---: | ---: | ---: |
| Result boundary | 512 bits | 128 bits | 128 bits |
| Routed wirelength | 564,843 um | 490,741 um | — |
| Upper-metal share | 10.9% | 5.0% | — |
| Standard-cell area | 168,017 um^2 | 165,459 um^2 | 155,952 um^2 |
| Estimated power | — | 84.5 mW | 81.2 mW |

Flow v1 reduced P=4 routed wirelength by 13.1%. Flow v2 reduced area by about
5.7% and estimated power by about 3.9% relative to Flow v1, while introducing a
deeper setup path. In the historical common 10 ns experiment, Flow v1 and Flow
v2 setup WNS values were -4.37 ns and -7.31 ns respectively; both hold WNS
values were -0.23 ns. These timing points are historical comparison results, not
the later clean 27 ns baseline.

## 27 ns closure boundary

[`physical-results/flow-v2-p4-27ns-core-only/`](physical-results/flow-v2-p4-27ns-core-only/)
contains the recovered Flow v2, P=4 core-only runbook, configuration overlays,
SDC, trial table, logs, scripts, manifests, and tool metadata for the clean
27.0 ns result:

- setup WNS = 0 and hold WNS = 0;
- max capacitance, max slew, and antenna violations = 0;
- TritonRoute, Magic, and KLayout DRC = 0;
- LVS passed;
- the result was obtained through flow, SDC, configuration, and floorplan
  tuning without an RTL change.

This does **not** establish closure of the complete Caravel-integrated
accelerator. The explored full design did not demonstrate simultaneous clean
electrical and timing closure, so this repository makes no tapeout or full-chip
closure claim.

## Source map and reproduction

- [`frontend/`](frontend/) — Verilog RTL, Cocotb/NumPy verification, OpenLane
  configuration, and CI definition.
- [`backend-ai/`](backend-ai/) — AI-assisted OpenLane iteration tool.
- [`physical-results/`](physical-results/) — core-only closure evidence and
  reproduction scripts.

For RTL simulation, install the Python packages from
[`frontend/requirements.txt`](frontend/requirements.txt), install a supported
Verilog simulator, and run a Makefile under `frontend/sim/`. The complete team
build uses `frontend/sim/golden/Makefile`; the personal core test entry point is
`frontend/sim/owner1/Makefile`.

The backend expects a separately prepared OpenLane2 workspace and an
`OPENAI_API_KEY` environment variable. Read
[`backend-ai/Major-Project--main/README.md`](backend-ai/Major-Project--main/README.md)
before running it: an approved iteration modifies the external design's
`config.json`.

## Contribution boundary

The streaming loaders/buffers, result unloader, requantisation/ReLU,
max-pooling, Wishbone/top-level/wrapper integration, full Cocotb framework, and
AI-assisted backend were team contributions. I used the team verification and
implementation environment to develop and evaluate my compute-core variants; I
do not present those surrounding modules as independent work.

