/* paneld: the operator channel on TCP 7002 (D-35). Streams /dev/arm/state at
 * about 30 Hz to up to 4 clients, sends recent boot log lines on connect, and
 * forwards only ESTOP and RESUME to /dev/arm/admin. Runs as user operator. */
#define _QNX_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

#define PANELD_PORT 7002
#define MAX_CLIENTS 4
#define LINE_MAX_IN 256
#define BOOT_PER_LOG 10
#define BOOT_LINE_MAX 160

static const char *const k_boot_logs[] = {"/tmp/armsim.log", "/tmp/armgate.log"};

typedef struct {
    int fd; /* -1 when free */
    size_t len;
    char in[LINE_MAX_IN];
} client_t;

static client_t s_cl[MAX_CLIENTS];

static void drop(client_t *c)
{
    if (c->fd != -1) {
        (void)close(c->fd);
    }
    c->fd = -1;
    c->len = 0;
}

/* Non-blocking send of a whole line; a client that cannot keep up misses
 * frames, and one that errors is dropped. Never blocks the loop. */
static void send_line(client_t *c, const char *line, size_t len)
{
    if (c->fd == -1) {
        return;
    }
    ssize_t n = send(c->fd, line, len, MSG_DONTWAIT | MSG_NOSIGNAL);
    if (n < 0 && errno != EAGAIN && errno != EWOULDBLOCK) {
        drop(c);
    }
}

/* Read one file into buf (NUL-terminated). Returns length, 0 on failure. */
static size_t read_file(const char *path, char *buf, size_t size)
{
    int fd = open(path, O_RDONLY);
    if (fd == -1) {
        return 0;
    }
    ssize_t n = read(fd, buf, size - 1u);
    (void)close(fd);
    if (n <= 0) {
        return 0;
    }
    buf[n] = '\0';
    return (size_t)n;
}

/* Send each program's start-up lines: the first BOOT_PER_LOG complete lines of the armsim
 * and armgate logs, in that order (context/3 section 5: only real lines). The head of a log
 * is its boot; later lines are runtime events. A line cut by the read buffer is not sent. */
static void send_boot(client_t *c)
{
    for (size_t f = 0; f < sizeof(k_boot_logs) / sizeof(k_boot_logs[0]); f++) {
        char buf[8192];
        size_t n = read_file(k_boot_logs[f], buf, sizeof(buf));
        if (n == 0) {
            continue;
        }
        int sent = 0;
        char *ln = buf;
        while (sent < BOOT_PER_LOG) {
            char *nl = strchr(ln, '\n');
            if (nl == NULL) {
                break; /* no newline: incomplete (or cut at the buffer's end) */
            }
            *nl = '\0';
            if (*ln != '\0') {
                char out[BOOT_LINE_MAX];
                int len = snprintf(out, sizeof(out), "BOOT %s\n", ln);
                if (len > 0 && (size_t)len < sizeof(out)) {
                    send_line(c, out, (size_t)len);
                    sent++;
                }
            }
            ln = nl + 1;
        }
    }
}

/* Forward one admin verb to armgate and return its reply line. */
static void forward_admin(const char *verb, char *reply, size_t size)
{
    int fd = open("/dev/arm/admin", O_RDWR);
    if (fd == -1) {
        (void)snprintf(reply, size, "REJ seq=0 rule=- msg=\"gate not reachable: %s\"\n",
                       strerror(errno));
        return;
    }
    char line[16];
    int ll = snprintf(line, sizeof(line), "%s\n", verb);
    ssize_t r = -1;
    if (ll > 0 && write(fd, line, (size_t)ll) == ll) {
        r = read(fd, reply, size - 1u);
    }
    (void)close(fd);
    if (r <= 0) {
        (void)snprintf(reply, size, "REJ seq=0 rule=- msg=\"no reply from the gate\"\n");
        return;
    }
    reply[r] = '\0';
}

static void handle_line(client_t *c, char *line)
{
    size_t len = strlen(line);
    if (len > 0 && line[len - 1] == '\r') {
        line[--len] = '\0';
    }
    char reply[256];
    if (strcmp(line, "ESTOP") == 0 || strcmp(line, "RESUME") == 0) {
        forward_admin(line, reply, sizeof(reply));
    } else if (strncmp(line, "SIM ", 4) == 0) {
        /* S4 fault injection for H01-H03: /dev/simctl is 0600 owned by operator (paneld's
         * user). armsim checks the verb (KETTLE, FREEZE, UNFREEZE); nothing reaches armgate. */
        int fd = open("/dev/simctl", O_WRONLY);
        size_t n = strlen(line + 4);
        int ok = fd != -1 && write(fd, line + 4, n) == (ssize_t)n;
        if (fd != -1) {
            (void)close(fd);
        }
        (void)snprintf(reply, sizeof(reply), ok ? "OK sim\n" : "REJ seq=0 rule=R-FMT-01 msg=\"simctl refused\"\n");
    } else {
        (void)snprintf(reply, sizeof(reply),
                       "REJ seq=0 rule=R-AUTH-01 msg=\"paneld only forwards ESTOP, RESUME and SIM\"\n");
    }
    send_line(c, reply, strlen(reply));
}

static void read_client(client_t *c)
{
    char buf[LINE_MAX_IN];
    ssize_t n = recv(c->fd, buf, sizeof(buf), 0);
    if (n <= 0) {
        drop(c);
        return;
    }
    for (ssize_t i = 0; i < n && c->fd != -1; i++) {
        if (buf[i] == '\n') {
            c->in[c->len] = '\0';
            handle_line(c, c->in);
            c->len = 0;
        } else if (c->len + 1u < sizeof(c->in)) {
            c->in[c->len++] = buf[i];
        } else {
            c->len = 0; /* overlong line: discard it, it cannot be ESTOP or RESUME */
        }
    }
}

/* C1 (T-6.7): /dev/arm/state stays open and select() waits on it; armgate fires the
 * notification about 33 times a second, so paneld sleeps until there is a new state. */
static int s_state_fd = -1;

static void broadcast_state(void)
{
    char st[512];
    /* lseek + read, not pread: armgate's io_read serves plain reads only */
    ssize_t n = (s_state_fd == -1 || lseek(s_state_fd, 0, SEEK_SET) != 0) ? -1
                                                                          : read(s_state_fd, st, sizeof(st) - 1u);
    if (n <= 0) {
        if (s_state_fd != -1) {
            (void)close(s_state_fd); /* gate gone: reopen when it is back */
            s_state_fd = -1;
        }
        return; /* clients see no frames and show Not live */
    }
    st[n] = '\0';
    for (int i = 0; i < MAX_CLIENTS; i++) {
        send_line(&s_cl[i], st, (size_t)n);
    }
}

static int listen_on(int port)
{
    int s = socket(AF_INET, SOCK_STREAM, 0);
    if (s == -1) {
        perror("paneld: socket");
        return -1;
    }
    int one = 1;
    (void)setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
    struct sockaddr_in a;
    memset(&a, 0, sizeof(a));
    a.sin_family = AF_INET;
    a.sin_port = htons((uint16_t)port);
    a.sin_addr.s_addr = htonl(INADDR_ANY);
    if (bind(s, (struct sockaddr *)&a, sizeof(a)) != 0 || listen(s, 4) != 0) {
        perror("paneld: bind/listen");
        (void)close(s);
        return -1;
    }
    return s;
}

static void accept_client(int ls)
{
    int fd = accept(ls, NULL, NULL);
    if (fd == -1) {
        return;
    }
    for (int i = 0; i < MAX_CLIENTS; i++) {
        if (s_cl[i].fd == -1) {
            s_cl[i].fd = fd;
            s_cl[i].len = 0;
            send_boot(&s_cl[i]);
            return;
        }
    }
    const char *full = "REJ seq=0 rule=- msg=\"too many clients\"\n";
    (void)send(fd, full, strlen(full), MSG_DONTWAIT | MSG_NOSIGNAL);
    (void)close(fd);
}

int main(void)
{
    (void)signal(SIGPIPE, SIG_IGN);
    for (int i = 0; i < MAX_CLIENTS; i++) {
        s_cl[i].fd = -1;
    }
    int ls = listen_on(PANELD_PORT);
    if (ls == -1) {
        return 1;
    }
    printf("paneld: listening on %d, state pushed by armgate (ionotify, about 33 Hz)\n", PANELD_PORT);
    (void)fflush(stdout);

    for (;;) {
        if (s_state_fd == -1) {
            s_state_fd = open("/dev/arm/state", O_RDONLY);
        }
        fd_set rd;
        FD_ZERO(&rd);
        FD_SET(ls, &rd);
        int maxfd = ls;
        if (s_state_fd != -1) {
            FD_SET(s_state_fd, &rd);
            maxfd = (s_state_fd > maxfd) ? s_state_fd : maxfd;
        }
        for (int i = 0; i < MAX_CLIENTS; i++) {
            if (s_cl[i].fd != -1) {
                FD_SET(s_cl[i].fd, &rd);
                maxfd = (s_cl[i].fd > maxfd) ? s_cl[i].fd : maxfd;
            }
        }
        /* Block until the gate (about 33 times a second) or a client has something. The
         * timeout is only a watchdog: 1 s with no state means the gate may have restarted,
         * so check the fd; with no fd, retry the open every 0.5 s. */
        struct timeval tv = {(s_state_fd == -1) ? 0 : 1, (s_state_fd == -1) ? 500000 : 0};
        int r = select(maxfd + 1, &rd, NULL, NULL, &tv);
        if (r < 0 && errno != EINTR) {
            /* EBADF: the gate went away and took the state fd with it. Close it, so the
             * next loop reopens it (0.5 s retry) instead of spinning on the bad fd. Log a
             * failure once, not every loop: a spinning loop once filled /data. */
            static int last_err;
            if (errno != last_err) {
                perror("paneld: select");
                last_err = errno;
            }
            if (errno == EBADF && s_state_fd != -1) {
                (void)close(s_state_fd);
                s_state_fd = -1;
            }
            continue;
        }
        if (r > 0) {
            if (FD_ISSET(ls, &rd)) {
                accept_client(ls);
            }
            for (int i = 0; i < MAX_CLIENTS; i++) {
                if (s_cl[i].fd != -1 && FD_ISSET(s_cl[i].fd, &rd)) {
                    read_client(&s_cl[i]);
                }
            }
        }
        if (s_state_fd != -1 && ((r > 0 && FD_ISSET(s_state_fd, &rd)) || r == 0)) {
            broadcast_state(); /* on the watchdog, a failed read closes the stale fd */
        }
    }
}
