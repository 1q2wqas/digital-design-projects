# TI C2000 DMA and Fixed-Point DSP

This coursework contains two related implementations on the TI C2000 platform:
a Timer0-triggered DMA ping-pong data path and a 1024-point Q15 FFT. The device
names in the reports and recovered `.ccxml` files are inconsistent, so the
repository deliberately avoids asserting one unique C2000 part number.

## DMA ping-pong dataflow

The main source is
[`dma_ping_pong/DMA_Timer_PINGPONG.c`](dma_ping_pong/DMA_Timer_PINGPONG.c).

```text
CPU Timer0 @ 8 kHz (125 us)
          |
          v
DMA Channel 1: 3-word burst per trigger
          |
          +--> ping[456 words]
          +--> pong[456 words]
                    |
            transfer-complete ISR
             toggles destination
```

The DMA selects source values equivalent to `sData[0]`, `sData[30]`, and
`sData[60]`, then writes them contiguously. `BURST = 3` and `TRANSFER = 152`
produce 456 16-bit words per half-buffer and 912 words in the complete `rData`
array. The transfer-complete ISR toggles `pingPongFlag`, reconfigures the next
destination, clears the interrupt, and restarts the channel. The recovered CCS
graph showed the expected repeating `[0, 30, 60]` pattern.

The design illustrates why ping-pong buffering matters: while one region is
being consumed, the DMA can fill the other. Correct ownership and overrun
handling are the key real-time constraints; this coursework did not record a
measured CPU-load or worst-case ISR-latency result.

## 1024-point Q15 FFT

The final FFT sources are under [`q15_fft/`](q15_fft/).

- sample rate: 8,000 Hz;
- transform length: 1,024 points;
- radix-2 decimation in time: 10 stages;
- twiddle table: 512 complex Q15 entries;
- frequency resolution: `8000 / 1024 = 7.8125 Hz`;
- 200 Hz and 600 Hz tones appear near bins 26 and 77.

Each Q15 complex multiplication produces Q30 intermediate values in 32-bit
storage and shifts them back to Q15. Every butterfly stage also divides by two,
giving an overall `1/1024` scale after 10 stages. This limits overflow at the
cost of signal-to-quantisation-noise ratio. Because 200/600 Hz correspond to
non-integer bins 25.6/76.8, leakage and unequal peak heights are expected.

The debugging record is also important: an early bit-reversal error moved the
peaks to incorrect locations. Printing intermediate arrays and checking the
radix-2 equations stage by stage isolated the indexing problem.

Only the FFT butterfly core is fixed-point. The test program still uses
`sin/cos` for data/twiddle generation and `sqrt(double)` for magnitude, so this
is not presented as a completely floating-point-free application.

## Build structure

- [`dma_ping_pong/`](dma_ping_pong/) — CCS project, DMA source, linker command
  files, target configuration, device support, and TI driverlib.
- [`q15_fft/`](q15_fft/) — CCS project, FFT source, Q15 complex type, twiddle
  header, linker command file, and target configuration.

Import the appropriate `.project` into Code Composer Studio, confirm the actual
board/target configuration, then rebuild. `Debug/`, index, and generated object
files are excluded. TI device-support/driverlib files retain their original
headers and are dependencies rather than personal contributions.

## Contribution boundary

My recorded individual work covers the DMA dataflow, channel configuration,
buffer management, Timer0 trigger, ISR switching/termination, and the Q15 FFT
implementation/scaling. Other coursework parts are not included as personal
claims.

