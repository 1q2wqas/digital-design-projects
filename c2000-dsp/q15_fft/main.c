#include "i_cmplx.h"      // Complex type definition
#include "Twiddle1024.h"  // FFT length

#include <stdio.h>
#include <math.h>
#include <stdint.h>

#define SAMPLING_RATE 8000   // Sampling rate
#define FREQ1         600    // Frequency of the first sine wave
#define FREQ2         200    // Frequency of the second sine wave

#define NUM_SAMPLES   1024   // FFT length
#define AMPLITUDE     32767  // Maximum amplitude for 16 bit signed integer

#define PI 3.14159265358979323846

#define WDCR_ADDR  0x00007029  // Watchdog Control Register address

extern void fft(Complex *Y, int N);
extern int  magnitude(int real, int imag);

#pragma DATA_SECTION(signal, "ramgs0");       // Place time domain data in RAMGS0
#pragma DATA_SECTION(mag_spectrum, "ramgs1"); // Place magnitude data in RAMGS1

static Complex signal[NUM_SAMPLES];         // Time domain samples array
static int     mag_spectrum[NUM_SAMPLES/2]; // Magnitude spectrum array

int main(void)
{
    int n, k;

    // Pointer to watchdog control register
    volatile unsigned int *pWDCR = (volatile unsigned int *)WDCR_ADDR;

    // Enable write to protected registers
    __asm(" EALLOW"); 

    // Disable watchdog timer
    *pWDCR = 0x0068; 

    // Disable write to protected registers
    __asm(" EDIS");

    // Generate signal
    for (n = 0; n < NUM_SAMPLES; n++)
    {
        double t = (double)n / (double)SAMPLING_RATE;  // Time index in seconds

        double s1 = sin(2.0 * PI * (double)FREQ1 * t);  // First sine wave for 600Hz
        double s2 = sin(2.0 * PI * (double)FREQ2 * t);  // Second sine wave for 200Hz

        double sample = 0.5 * (double)AMPLITUDE * (s1 + s2);  // Composite sample value

        int val = (int)(sample); // Convert to integer sample

        // Saturate to 16 bit signed range
        if (val > 32767)  val = 32767;
        if (val < -32768) val = -32768;

        signal[n].real = val;   // Real part in Q15 format
        signal[n].imag = 0;     // Imaginary part set to zero
    }


    // Perform 1024 point FFT
    fft(signal, NUM_SAMPLES);

    // Compute magnitude spectrum for bins 0 to N/2 minus 1
    for (k = 0; k < NUM_SAMPLES/2; k++)
    {
        mag_spectrum[k] = magnitude(signal[k].real, signal[k].imag);
    }


    // Infinite loop for real time observation
    while (1)
    {
        // Idle loop
    }

    // Not reached
}
