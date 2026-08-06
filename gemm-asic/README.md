# GEMM ASIC Accelerator and Backend Optimisation

This project combines a Caravel-style signed-INT8 GEMM accelerator with an
AI-assisted OpenLane optimisation workflow.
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

