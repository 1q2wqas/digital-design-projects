#include <stdint.h>

#define FFT_POINTS       1024 // Total number of fft points
#define TWIDDLE_SIZE     (FFT_POINTS / 2) // Number of twiddle factors used
#define TWIDDLE_SCALE    32767  // Q15 scaling factor for fixed point

// Structure for one complex twiddle coefficient in Q15 format
typedef struct
{
    int16_t real;  // Q15 cosine value
    int16_t imag;  // Q15 negative sine value
} Twiddle;

// Global twiddle factor table containing TWIDDLE_SIZE entries
extern Twiddle w[TWIDDLE_SIZE];

// Initialise twiddle factor table before fft calculation
void init_twiddle_factors(void);
