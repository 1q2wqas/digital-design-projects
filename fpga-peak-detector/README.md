# FPGA/VHDL UART Peak-Detector System

This team project implements a UART-controlled real-time peak detector on a
Xilinx Artix-7 Cmod A7 (`XC7A35T-CPG236`). A 12 MHz board clock is converted to
100 MHz for the internal design, and the host link uses 9600-baud 8N1 UART.

## System behaviour

```text
PC terminal
    |
course UART RX -> Command Processor -> Data Processor / peak detector
    ^                    |                         |
    |                    +---- control/status ----+
    +-- course UART TX <- formatted replies / echo
```

The command protocol supports:

- `ANNN`: accept and process an `NNN`-byte sequence;
- `P`: report the peak value and decimal index;
- `L`: report the peak and the three bytes before and after it;
- upper/lower-case commands, character echo, CR/LF handling, and invalid-input
  feedback.

## My Command Processor work

My primary responsibility was the UART-connected command-processing FSM in
[`final_submission/Command Processor.vhd`](final_submission/Command%20Processor.vhd).
The collaborative final module contains about 37 states covering:

- ASCII command parsing and three-digit length collection;
- format/range validation and error feedback;
- character echo and CR/LF sequencing;
- `rxnow/rxdone` and `txnow/txdone` handshakes;
- control/status exchange with the Data Processor;
- output sequencing for `P` and `L` responses.

The large state count reflects a direct representation of protocol phases and
serial-output steps. A useful future refactor would split parsing, datapath
control, and output formatting into smaller FSMs while preserving handshake
behaviour.

## Integration and verification

The team used staged verification: submodule tests, behavioural full-system
simulation, synthesized module tests on the board, Data/Command Processor
integration, and final system testing. The report records seven test categories,
including legal `A037` input, `P`, `L`, upper/lower case, invalid `Ba950`, and the
`A000` boundary case.

The final bitstream is
[`final_submission/top.bit`](final_submission/top.bit). The recovered development
project includes the Vivado `.xpr`, imported VHDL, and synthesized `.dcp`. No
standalone `.xdc` file was present in the recovered coursework archive, so this
repository does not invent or reconstruct one.

## Source map

- [`final_submission/`](final_submission/) — collaborative final Command
  Processor, Data Processor source, and `top.bit`.
- [`vivado_project/project_3.xpr`](vivado_project/project_3.xpr) — recovered
  Vivado project entry point.
- [`vivado_project/project_3.srcs/`](vivado_project/project_3.srcs/) — imported
  team/course VHDL and synthesized checkpoint.

Open `project_3.xpr` in a compatible Vivado release to inspect the project. The
final bitstream metadata points to Vivado 2024.2, but generated caches and large
simulation/build folders are intentionally excluded.

## Contribution and source boundary

The UART RX/TX controller files were supplied by the course. The Data Processor,
sliding-window buffer, and peak-detection datapath were primarily implemented by
teammates. They are included to preserve the system context and build graph; my
independent claim is the command-processing FSM work, error/echo behaviour, and
integration/testing described above.

