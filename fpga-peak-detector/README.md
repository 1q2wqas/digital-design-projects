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

\
