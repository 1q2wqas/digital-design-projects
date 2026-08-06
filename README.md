# Digital Design Projects — Yu Hao

This repository collects three academic digital-hardware projects across ASIC,
FPGA, and embedded-DSP platforms. It is a technical portfolio: each project
directory contains the recovered source/configuration files, explains the
dataflow and implementation method, reports only evidence-backed results, and
states the boundary between my work and the complete team system.

## Project map

| Project | Platform and tools | Main technical ideas | My primary contribution |
| --- | --- | --- | --- |
| [GEMM ASIC](gemm-asic/) | Verilog, Cocotb, OpenLane2, Sky130A | Signed INT8 MAC array, tiled GEMM, output-stationary dataflow, physical-design-aware architecture | Parameterised GEMM compute core, PE/MAC, `P x P` array, Broadcast/Flow v1/Flow v2, and architecture/PPA analysis |
| [FPGA peak detector](fpga-peak-detector/) | VHDL, Vivado, Artix-7 Cmod A7 | UART command protocol, FSM control, handshakes, real-time peak reporting | UART-connected Command Processor FSM: parsing, validation, error paths, echo, state logic, and integration |
| [TI C2000 DSP](c2000-dsp/) | C, CCS, TI driverlib | Timer-triggered DMA ping-pong buffering and a 1024-point Q15 FFT | DMA dataflow/configuration/buffer switching and the fixed-point FFT butterfly implementation |

## Common engineering method

The three projects use the same implementation loop:

1. Define the end-to-end dataflow and interfaces.
2. Partition control, storage, and arithmetic.
3. Implement parameterised or state-driven hardware/software modules.
4. Verify modules before system integration.
5. Use implementation evidence—not functional simulation alone—to locate the
   next bottleneck.

The platforms expose different constraints. The ASIC work emphasises routing,
timing, area, and power; the FPGA work emphasises protocol sequencing and
hardware handshakes; the C2000 work emphasises deterministic data movement,
fixed-point range, and spectral correctness.

## Scope and attribution

The directories preserve team and course-provided files when they are needed to
understand or rebuild the complete systems. Their original copyright or licence
headers are retained. Inclusion in this portfolio does not imply that I wrote
every file:

- GEMM wrapper/Wishbone integration, streaming/post-processing blocks, the full
  verification framework, and the AI-assisted backend were team work.
- The FPGA UART RX/TX controllers were course-provided. The Data Processor and
  peak-detection datapath were primarily implemented by teammates.
- TI device-support and driverlib files are vendor dependencies, not personal
  source-code contributions.

No common repository licence is added because the tree contains files from
different origins. Consult the headers in individual source files before reuse.

## Repository hygiene

Generated caches, simulator output, IDE build folders, API credentials, and
AI-agent run-state files are excluded. The presentation used for the related
meeting is intentionally kept outside this repository.

