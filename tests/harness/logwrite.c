/* logwrite.c: host harness for src/armgate/log.c (U-21 step B). Built with -DLOG_DIR="<dir>" so it
 * never touches /data. usage: logwrite <count> [start_ms]   opens the log, writes <count> records
 * (every 10th a refusal, every 25th a PLAN), exits. Host-only test tool. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "armgate.h"

int main(int argc, char **argv)
{
    int count = argc > 1 ? atoi(argv[1]) : 1;
    unsigned long long ms = argc > 2 ? strtoull(argv[2], NULL, 10) : 1000;
    if (armgate_log_open() != 0) {
        return 2;
    }
    gate_state_t st;
    memset(&st, 0, sizeof(st));
    for (int i = 0; i < count; i++, ms += 100) {
        char line[96], reply[64];
        snprintf(line, sizeof(line), "HB seq=%llu | x\\y\n", ms);
        int rej = (i % 10) == 9;
        snprintf(reply, sizeof(reply), rej ? "REJ rule=R-SEQ-01" : "OK seq=1");
        if (i % 25 == 24) {
            armgate_log_plan(ms, &st, 1, "", line, reply);
        } else {
            armgate_log_decision(ms, PATH_CMD, &st, !rej, rej ? "R-SEQ-01" : "", line, reply);
        }
    }
    return 0;
}
