/* log.c: append-only decision log, one line per command (D-26):
 *   <ms> <cmd|admin> <OK|REJ> <rule or -> | <line as sent> | <reply>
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
#define LOG_LINE_MAX 1024

static int s_fd = -1;
static uint32_t s_fail;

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
    return 0;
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

void armgate_log_decision(uint64_t now_ms, gate_path_t path, int ok, const char *rule,
                          const char *line, const char *reply)
{
    if (s_fd == -1) {
        s_fail++;
        return;
    }
    char esc[PROTO_LINE_MAX * 4 + 16];
    (void)escape_line(line, esc, sizeof(esc));
    char buf[LOG_LINE_MAX];
    int n = snprintf(buf, sizeof(buf), "%llu %s %s %s | %s | %s\n", (unsigned long long)now_ms,
                     path == PATH_ADMIN ? "admin" : "cmd", ok ? "OK" : "REJ",
                     (rule != NULL && rule[0] != '\0') ? rule : "-", esc, reply);
    if (n <= 0) {
        s_fail++;
        return;
    }
    size_t len = ((size_t)n < sizeof(buf)) ? (size_t)n : sizeof(buf) - 1u;
    if (len == sizeof(buf) - 1u) {
        buf[len - 1u] = '\n'; /* truncated line still ends the record */
    }
    ssize_t w = write(s_fd, buf, len);
    if (w != (ssize_t)len) {
        if (s_fail == 0u) {
            fprintf(stderr, "armgate: write %s failed (%s); counting failures\n", LOG_PATH,
                    w < 0 ? strerror(errno) : "short write");
        }
        s_fail++;
    }
}
