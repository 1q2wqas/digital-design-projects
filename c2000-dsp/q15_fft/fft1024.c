#include "i_cmplx.h"         
#include "Twiddle1024.h"    

#include <math.h>           
#include <stdint.h>

#define PI 3.14159265358979323846


// Global twiddle factor table used by fft
Twiddle w[TWIDDLE_SIZE];

// Flag that shows if twiddle table is already initialised
static int twiddle_initialized = 0;

// Initialise twiddle factor table with complex exponential valuesvoid init_twiddle_factors(void)
void init_twiddle_factors(void)
{
    int n;
    for (n = 0; n < TWIDDLE_SIZE; n++)
    {
        double angle = 2.0 * PI * (double)n / (double)FFT_POINTS;
        double c = cos(angle);
        double s = sin(angle);

        w[n].real = (int16_t)(TWIDDLE_SCALE * c);
        w[n].imag = (int16_t)(-TWIDDLE_SCALE * s);
    }

    twiddle_initialized = 1;
}

// Compute magnitude of complex value from real part and imaginary part
int magnitude(int real, int imag)
{
    long r = (long)real;
    long i = (long)imag;

    double mag = sqrt((double)(r * r + i * i));
    if (mag > 32767.0)
        mag = 32767.0;

    return (int)(mag + 0.5);   // Return magnitude rounded to nearest integer
}

// In place radix two fft for array Y with length N equal to FFT_POINTS
void fft(Complex *Y, int N)
{
    int i, j, k;
    int le, le2;
    int step;
    long ur, ui, xr, xi, yr, yi;
    long tr, ti;
    int16_t wr, wi;

    if (!twiddle_initialized)
    {
        init_twiddle_factors();
    }

    // Perform bit reversal permutation on input data
    j = 0;
    for (i = 0; i < N; i++)
    {
        if (i < j)
        {
            Complex temp = Y[i];
            Y[i] = Y[j];
            Y[j] = temp;
        }

        k = N >> 1;
        while (k > 0 && (j & k))
        {
            j ^= k;
            k >>= 1;
        }
        j |= k;
    }

    // Perform fft butterfly stages on data array
    for (le = 2; le <= N; le <<= 1)
    {
        le2 = le >> 1;           // Half of current group size
        step = N / le;           // Step between twiddle indices

        for (j = 0; j < le2; j++)
        {
            int tw_idx = j * step;
            wr = w[tw_idx].real;
            wi = w[tw_idx].imag;

            for (i = j; i < N; i += le)
            {
                int ip = i + le2;

                // Complex multiply twiddle and sample at index ip in Q15 format
                tr = (long)wr * (long)Y[ip].real - (long)wi * (long)Y[ip].imag;
                ti = (long)wr * (long)Y[ip].imag + (long)wi * (long)Y[ip].real;

                tr >>= 15;   // Convert product back to Q15 format
                ti >>= 15;

                ur = (long)Y[i].real;
                ui = (long)Y[i].imag;

                // Butterfly combine upper branch and lower branch
                xr = ur + tr;
                xi = ui + ti;
                yr = ur - tr;
                yi = ui - ti;

                // Scale by two to limit risk of overflow in Q15 format
                xr >>= 1;
                xi >>= 1;
                yr >>= 1;
                yi >>= 1;

                // This part will not be used for this coursework, but still here for versatility
                // // Saturate to 16 bit signed range
                // if (xr > 32767)  xr = 32767;
                // if (xr < -32768) xr = -32768;
                // if (xi > 32767)  xi = 32767;
                // if (xi < -32768) xi = -32768;

                // if (yr > 32767)  yr = 32767;
                // if (yr < -32768) yr = -32768;
                // if (yi > 32767)  yi = 32767;
                // if (yi < -32768) yi = -32768;

                Y[i].real  = (int)xr;
                Y[i].imag  = (int)xi;
                Y[ip].real = (int)yr;
                Y[ip].imag = (int)yi;
            }
        }
    }
}
