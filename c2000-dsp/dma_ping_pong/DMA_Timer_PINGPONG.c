//#############################################################################
// File: DMD_Ping_Pong.c
// Author: Naim Dahnoun
// Chapter: DMA
// Code description: this code uses the Timer to trigger the DMA. The DMA is programmed to take 3 fixed locations,
// that can be mapped registers such as CMPSS Registers, and transfer the data to 3 memory locations.
// This example uses PING-PONG buffering, requiring 2* 3 blocks of memory.
// Testing: Open a graph and observe the memories:at location rData
// Open a graph window and import "rData_display.graphProp" to visualize the data.
//#############################################################################

#include "sysctl.h"
#include "driverlib.h"
#include "device.h"
#include <sys/types.h>
#include <time.h>
#include <stdio.h>


//---------------------------------------------------------------------------
// DMA data sections
//---------------------------------------------------------------------------
#pragma DATA_SECTION(sData, "ramgs0");   // Source buffer for DMA transfers
#pragma DATA_SECTION(rData, "ramgs1");   // Destination buffer with PING/PONG


//---------------------------------------------------------------------------
// DMA parameters
//---------------------------------------------------------------------------
#define BURST          3          // words per burst (3 words each time)
#define TRANSFER       152        // bursts per transfer

// Total number of words in one region: 3 words per burst × TRANSFER bursts
#define DMA_Transfer   (TRANSFER * BURST)

// PING and PONG
#define rData_length   (DMA_Transfer * 2)

// For plotting convenience.
#define SAMPLES        TRANSFER


//---------------------------------------------------------------------------
// Globals
//---------------------------------------------------------------------------

uint16_t sData[rData_length];
// Destination buffer: The first half as the PING region and the second half as the PONG region
uint16_t rData[rData_length];

// PING/PONG Flag:0 = PING, 1 = PONG
volatile uint16_t pingPongFlag = 0;

// Timer counters. Used to count the number of 
uint16_t cpuTimer0IntCount = 0;
uint16_t cpuTimer1IntCount = 0;

// Debug counter to track the number of completed DMA transfers (Ping/Pong switches).
volatile uint32_t dmaIsrCount = 0;

// System clock frequency
uint32_t sysClockFreq = 0;

const void *srcAddr;       // Pointer to sData[0]
const void *destAddr;      // Start address of the current region
const void *destAddrPing;  // rData PING Start address
const void *destAddrPong;  // rData PONG Start address


//---------------------------------------------------------------------------
// Function Prototypes
//---------------------------------------------------------------------------
void initDMA(void);   // DMA Initialization
void initCPUTimers(void);   // Initialize CPU Timers
void configCPUTimer(uint32_t cpuTimer, float freq, float period); // Configure CPU Timer
__interrupt void dmaCh1ISR(void);     // DMA Channel1 ISR
__interrupt void cpuTimer0ISR(void);  // CPU Timer 0 ISR
__interrupt void cpuTimer1ISR(void);  // CPU Timer 1 ISR


//---------------------------------------------------------------------------
// Main
//---------------------------------------------------------------------------
void main(void)
{
    int i;

    // Map global pointers: —— sData start at index 0
    srcAddr       = &sData[0];
    destAddrPing  = &rData[0];                 // PING
    destAddrPong  = &rData[DMA_Transfer];      // PONG
    destAddr      = destAddrPing;              // PING first

    // Initialize device
    Device_init();

    // Initialize DMA
    initDMA();

    // Initialize CPU Timers
    initCPUTimers();
    sysClockFreq = SysCtl_getClock(DEVICE_OSCSRC_FREQ);

    // Configure Timer
    configCPUTimer(CPUTIMER0_BASE, sysClockFreq, 125.0f);
    // configCPUTimer(CPUTIMER1_BASE, sysClockFreq, 2000.0f);

    // Initialize sData
    for (i = 0; i < rData_length; i++)
    {
        sData[i] = (uint16_t)i;
    }

    // Initialize rData
    for (i = 0; i < rData_length; i++)
    {
        rData[i] = 0x00AA;
    }

    // Initialize PIE & interrupt vector table
    Interrupt_initModule();
    Interrupt_initVectorTable();

    // Register DMA channel 1 ISR
    Interrupt_register(INT_DMA_CH1, &dmaCh1ISR);

    // Make sure that DMA can assess Peripheral Frame 2 bridge
    SysCtl_selectSecMaster(0, SYSCTL_SEC_MASTER_DMA);

    // Register CPU Timer ISRs
    Interrupt_register(INT_TIMER0, &cpuTimer0ISR);
    // Interrupt_register(INT_TIMER1, &cpuTimer1ISR);

    // Enable peripheral interrupts
    Interrupt_enable(INT_DMA_CH1);
    CPUTimer_enableInterrupt(CPUTIMER0_BASE);
    CPUTimer_enableInterrupt(CPUTIMER1_BASE);
    Interrupt_enable(INT_TIMER0);
    Interrupt_enable(INT_TIMER1);

    // Start CPU timers
    CPUTimer_startTimer(CPUTIMER0_BASE);
    CPUTimer_startTimer(CPUTIMER1_BASE);

    // Enable global interrupts
    EINT;
    ERTM;

    // Start DMA channel 1. Now, it will respond to the Timer0 trigger
    DMA_startChannel(DMA_CH1_BASE);

    while (1)
    {
        // Main loop: Application can add other tasks here
        // All DMA copy & ping-pong is implemented in the ISR
    }
}

// DMA Channel1 ISR
__interrupt void dmaCh1ISR(void)
{
    // Switch destination region for PING and PONG
    if (pingPongFlag == 0)
    {
        destAddr     = destAddrPong;  // next write goes to PONG region
        pingPongFlag = 1;
    }
    else
    {
        destAddr     = destAddrPing;  // next write goes back to PING region
        pingPongFlag = 0;
    }

    dmaIsrCount++; // Count the number of DMA transfers

    // Update DMA
    DMA_configAddresses(DMA_CH1_BASE, destAddr, srcAddr);

    // Restart DMA channel 1
    DMA_startChannel(DMA_CH1_BASE);

    // Clear DMA error and interrupt flags
    DMA_clearErrorFlag(DMA_CH1_BASE);
    // Acknowledge PIE group 7
    Interrupt_clearACKGroup(INTERRUPT_ACK_GROUP7);
}



// DMA Initialization
// DMA Configuration:
//  - Burst: 3 words (sData[0], sData[30], sData[60])
//  - Transfer: TRANSFER bursts to fill a PING or PONG region
//  - Source address wraps back to sData[0] after each burst (always copies the same set of indices)
//  - Destination address increments by 3 words after each burst, sequentially filling rData PING/PONG
void initDMA(void)
{
    // Reset the DMA controller
    DMA_initController();

    // Initial source and destination addresses
    DMA_configAddresses(DMA_CH1_BASE, destAddr, srcAddr);

    DMA_configBurst(DMA_CH1_BASE,
                    BURST,      // 3 words per burst
                    30,      // srcStep per word: +30 (0,30,60)
                    1);     // destStep per word: +1

    DMA_configTransfer(DMA_CH1_BASE,
                       TRANSFER,      // bursts per transfer (per region)
                       -(30 * (BURST - 1)),// srcStep per burst
                       1);                // destStep per burst: +1 word

    DMA_configMode(DMA_CH1_BASE,
                DMA_TRIGGER_TINT0,
                DMA_CFG_ONESHOT_DISABLE |
                DMA_CFG_CONTINUOUS_DISABLE |
                DMA_CFG_SIZE_16BIT);


    // Generate DMA interrupt at the end of one region transfer
    DMA_setInterruptMode(DMA_CH1_BASE, DMA_INT_AT_END);

    // Enable channel 1 to respond to triggers and generate interrupts
    DMA_enableTrigger(DMA_CH1_BASE);
    DMA_enableInterrupt(DMA_CH1_BASE);
}


// Initialize CPU Timers
void initCPUTimers(void)
{
    // Initialize with maximum period
    CPUTimer_setPeriod(CPUTIMER0_BASE, 0xFFFFFFFF);
    CPUTimer_setPeriod(CPUTIMER1_BASE, 0xFFFFFFFF);

    // Prescaler timer clock = SYSCLK
    CPUTimer_setPreScaler(CPUTIMER0_BASE, 0);
    CPUTimer_setPreScaler(CPUTIMER1_BASE, 0);

    // Stop and reset counters
    CPUTimer_stopTimer(CPUTIMER0_BASE);
    CPUTimer_stopTimer(CPUTIMER1_BASE);
    CPUTimer_reloadTimerCounter(CPUTIMER0_BASE);
    CPUTimer_reloadTimerCounter(CPUTIMER1_BASE);
}


// Configure CPU Timer
void configCPUTimer(uint32_t cpuTimer, float freq, float period)
{
    uint32_t temp = (uint32_t)(freq / 1000000.0f * period);

    CPUTimer_setPeriod(cpuTimer, temp);
    CPUTimer_setPreScaler(cpuTimer, 0);
    CPUTimer_stopTimer(cpuTimer);
    CPUTimer_reloadTimerCounter(cpuTimer);

    // During emulation: stop after the next decrement
    CPUTimer_setEmulationMode(cpuTimer,
                              CPUTIMER_EMULATIONMODE_STOPAFTERNEXTDECREMENT);
}


// CPU Timer 0 ISR
__interrupt void cpuTimer0ISR(void)
{
    cpuTimer0IntCount++;
    Interrupt_clearACKGroup(INTERRUPT_ACK_GROUP1);
}

// CPU Timer 1 ISR
__interrupt void cpuTimer1ISR(void)
{
    cpuTimer1IntCount++;
    Interrupt_clearACKGroup(INTERRUPT_ACK_GROUP1);
}

//#############################################################################
// End of File
//#############################################################################
