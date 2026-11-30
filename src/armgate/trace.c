/* trace.c: user events for the kernel trace (context/4 C rule 13).
 * 100 tick start (tick), 101 tick end (tick, work in us), 102 decision
 * (seq, 1 = OK / 0 = REJ). Cheap when no tracelogger is running. */
#define _QNX_SOURCE
#include <sys/trace.h>

#include "armgate.h"

static uint32_t s_fail; /* trace_logi failures; counted, never fatal */

static void emit(int code, unsigned d1, unsigned d2)
{
    if (trace_logi(code, d1, d2) == -1) {
        s_fail++;
    }
}

void armgate_trace_tick_start(uint32_t tick)
{
    emit(ARMGATE_EV_TICK_START, tick, 0u);
}

void armgate_trace_tick_end(uint32_t tick, uint32_t work_us)
{
    emit(ARMGATE_EV_TICK_END, tick, work_us);
}

void armgate_trace_decision(uint32_t seq, int ok)
{
    emit(ARMGATE_EV_DECISION, seq, ok ? 1u : 0u);
}

uint32_t armgate_trace_failures(void)
{
    return s_fail;
}
