/* log.c: append-only decision log, one line per command (D-26, inputs added by D-60):
 *   <ms> <cmd|admin|plan> <OK|REJ> <rule or -> in=<state> len=<n> | <line as sent> | <reply>
 * plan marks a dry-run (D-72): ms and in= are the scratch start given to gate_plan(), and
 * nothing was decided for real.
 * in= is the gate state gate_check() was given: j0,j1,j2,j3,grip,last_seq,tokens,last_ms,
 * last_hb_ms,hb_seen,mode (floats as %.9g, which round-trips a float exactly), so
 * tools/replay.py can call validate.c with the same (state, line, ms) and compare.
 * len= is the line's length before escaping; if the escaped copy was cut, replay can tell.
 * The line is escaped (\xNN for bytes outside printable ASCII, \\ for a
 * backslash) so tools/replay.py can rebuild the exact bytes. Parse a record
 * by splitting on the first and the last " | ": the prefix and our replies never
 * contain one, so a '|' inside the command stays unambiguous. Called only from
 * the resource manager thread, never from the tick. */
#define _QNX_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include "armgate.h"

#define LOG_DIR_PARENT "/data/var/log"
#define LOG_DIR "/data/var/log/bridle"
#define LOG_PATH LOG_DIR "/gate.log"
#define LOG_LINE_MAX 2048
/* Rotate at 4 MB, keeping one old file: with D-60 inputs and 10 heartbeats a second the log
 * grows about 7 MB an hour, and /data is a 63 MB partition. */
#define LOG_ROTATE_BYTES (4u * 1024u * 1024u)
#define LOG_OLD_PATH LOG_DIR "/gate.log.1"

static int s_fd = -1;
static uint32_t s_fail;
static off_t s_bytes;

static void make_dir(const char *path, mode_t mode)
{
    if (mkdir(path, mode) != 0 && errno != EEXIST) {
        fprintf(stderr, "armgate: mkdir %s: %s\n", path, strerror(errno));
    }
}

int armgate_log_open(void)
{
    make_dir(LOG_DIR_PARENT, 0755);
    make_dir(LOG_DIR, 0750);
    s_fd = open(LOG_PATH, O_WRONLY | O_CREAT | O_APPEND, 0640);
    if (s_fd == -1) {
        fprintf(stderr, "armgate: open %s: %s (decisions will not be logged)\n", LOG_PATH,
                strerror(errno));
        return -1;
    }
    s_bytes = lseek(s_fd, 0, SEEK_END);
    if (s_bytes < 0) {
        s_bytes = 0;
    }
    return 0;
}

/* Keep the newest 4 MB in gate.log and the 4 MB before it in gate.log.1. */
static void rotate_if_full(void)
{
    if (s_bytes < (off_t)LOG_ROTATE_BYTES) {
        return;
    }
    (void)close(s_fd);
    (void)rename(LOG_PATH, LOG_OLD_PATH);
    s_fd = open(LOG_PATH, O_WRONLY | O_CREAT | O_APPEND | O_TRUNC, 0640);
    s_bytes = 0;
}

uint32_t armgate_log_failures(void)
{
    return s_fail;
}

/* Escape the command line into out; drops one trailing LF or CRLF. */
static size_t escape_line(const char *line, char *out, size_t size)
{
    size_t len = strlen(line);
    if (len > 0 && line[len - 1] == '\n') {
        len--;
        if (len > 0 && line[len - 1] == '\r') {
            len--;
        }
    }
    size_t o = 0;
    for (size_t i = 0; i < len && o + 5 < size; i++) {
        unsigned char c = (unsigned char)line[i];
        if (c == '\\') {
            out[o++] = '\\';
            out[o++] = '\\';
        } else if (c < 0x20u || c > 0x7Eu) {
            int n = snprintf(out + o, size - o, "\\x%02X", c);
            o += (n > 0) ? (size_t)n : 0u;
        } else {
            out[o++] = (char)c;
        }
    }
    out[o] = '\0';
    return o;
}

static void log_record(uint64_t now_ms, const char *label, const gate_state_t *in, int ok,
                       const char *rule, const char *line, const char *reply)
{
    if (s_fd == -1) {
        s_fail++;
        return;
    }
    static char esc[PROTO_PLAN_LINE_MAX * 4 + 16]; /* resource manager thread only */
    (void)escape_line(line, esc, sizeof(esc));
    static char buf[LOG_LINE_MAX];
    size_t line_len = strlen(line);   /* counted as escape_line does: one LF or CRLF dropped */
    if (line_len > 0 && line[line_len - 1] == '\n') {
        line_len--;
        if (line_len > 0 && line[line_len - 1] == '\r') {
            line_len--;
        }
    }
    int n = snprintf(buf, sizeof(buf),
                     "%llu %s %s %s in=%.9g,%.9g,%.9g,%.9g,%.9g,%lu,%.9g,%llu,%llu,%d,%d,%d,%d,%.9g,%.9g,%.9g,%.9g,%.9g len=%zu | %s | %s\n",
                     (unsigned long long)now_ms, label, ok ? "OK" : "REJ",
                     (rule != NULL && rule[0] != '\0') ? rule : "-",
                     (double)in->j[0], (double)in->j[1], (double)in->j[2], (double)in->j[3],
                     (double)in->grip, (unsigned long)in->last_seq, (double)in->tokens,
                     (unsigned long long)in->last_ms, (unsigned long long)in->last_hb_ms, in->hb_seen,
                     (int)in->mode, in->sns_bad, in->zone_on, (double)in->zone[0], (double)in->zone[1],
                     (double)in->zone[2], (double)in->zone[3], (double)in->temp_c, line_len, esc, reply);
    if (n <= 0) {
        s_fail++;
        return;
    }
    size_t len = ((size_t)n < sizeof(buf)) ? (size_t)n : sizeof(buf) - 1u;
    if (len == sizeof(buf) - 1u) {
        buf[len - 1u] = '\n'; /* truncated line still ends the record */
    }
    rotate_if_full();
    if (s_fd == -1) {
        s_fail++;
        return;
    }
    ssize_t w = write(s_fd, buf, len);
    if (w > 0) {
        s_bytes += w;
    }
    if (w != (ssize_t)len) {
        if (s_fail == 0u) {
            fprintf(stderr, "armgate: write %s failed (%s); counting failures\n", LOG_PATH,
                    w < 0 ? strerror(errno) : "short write");
        }
        s_fail++;
    }
}

void armgate_log_decision(uint64_t now_ms, gate_path_t path, const gate_state_t *in, int ok,
                          const char *rule, const char *line, const char *reply)
{
    log_record(now_ms, path == PATH_ADMIN ? "admin" : "cmd", in, ok, rule, line, reply);
}

void armgate_log_plan(uint64_t now_ms, const gate_state_t *in, int ok, const char *rule,
                      const char *line, const char *reply)
{
    log_record(now_ms, "plan", in, ok, rule, line, reply);
}
