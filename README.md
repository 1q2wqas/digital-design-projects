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
