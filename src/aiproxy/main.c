/* aiproxy: the planner's only presence on QNX (D-36). TCP 7001, up to 4
 * persistent clients; each line goes unchanged to /dev/arm/cmd on that
 * client's own open, and the gate's one-line reply comes back. It never judges
 * a line. Runs as user planner at priority 10. */
#define _QNX_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <unistd.h>

#define AIPROXY_PORT 7001
#define MAX_CLIENTS 4
/* A PLAN line (D-72) may be up to 1600 bytes; longer lines are passed truncated and the
 * gate refuses them. Every other line is still refused by the gate past 128 bytes. */
#define LINE_MAX_IN 1601
#define REPLY_MAX 256

typedef struct {
    int fd;     /* TCP socket, -1 when free */
    int gate;   /* this client's open of /dev/arm/cmd, -1 if not open */
    size_t len;
    int overlong;
    char in[LINE_MAX_IN + 2];
} client_t;

static client_t s_cl[MAX_CLIENTS];

static void drop(client_t *c)
{
    if (c->fd != -1) {
        (void)close(c->fd);
    }
    if (c->gate != -1) {
        (void)close(c->gate);
    }
    c->fd = -1;
    c->gate = -1;
    c->len = 0;
    c->overlong = 0;
}

static void send_all(client_t *c, const char *buf, size_t len)
{
    size_t off = 0;
    while (off < len) {
        ssize_t n = send(c->fd, buf + off, len - off, MSG_NOSIGNAL);
        if (n <= 0) {
            drop(c);
            return;
        }
        off += (size_t)n;
    }
}

/* Write one line to the gate and read its reply. Returns reply length or -1. */
static ssize_t gate_round_trip(client_t *c, const char *line, size_t len, char *reply)
{
    if (c->gate == -1) {
        c->gate = open("/dev/arm/cmd", O_RDWR);
        if (c->gate == -1) {
            return -1;
        }
    }
    if (write(c->gate, line, len) != (ssize_t)len) {
        return -1;
    }
    return read(c->gate, reply, REPLY_MAX - 1u);
}

static void forward(client_t *c)
{
    c->in[c->len++] = '\n'; /* the line exactly as received, newline restored */
    char reply[REPLY_MAX];
    ssize_t r = gate_round_trip(c, c->in, c->len, reply);
    if (r <= 0 && c->gate != -1) {
        /* the gate may have restarted: reopen once and retry */
        (void)close(c->gate);
        c->gate = -1;
        r = gate_round_trip(c, c->in, c->len, reply);
    }
    if (r <= 0) {
        const char *down = "REJ seq=0 rule=- msg=\"gate not reachable\"\n";
        send_all(c, down, strlen(down));
        return;
    }
    send_all(c, reply, (size_t)r);
}

static void read_client(client_t *c)
{
    char buf[512];
    ssize_t n = recv(c->fd, buf, sizeof(buf), 0);
    if (n <= 0) {
        drop(c);
        return;
    }
    for (ssize_t i = 0; i < n && c->fd != -1; i++) {
        if (buf[i] == '\n') {
            forward(c);
            c->len = 0;
            c->overlong = 0;
        } else if (c->len < LINE_MAX_IN) {
            c->in[c->len++] = buf[i];
        } else {
            c->overlong = 1; /* keep the first LINE_MAX_IN bytes, drop the rest */
        }
    }
}

static int listen_on(int port)
{
    int s = socket(AF_INET, SOCK_STREAM, 0);
    if (s == -1) {
        perror("aiproxy: socket");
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
        perror("aiproxy: bind/listen");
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
        s_cl[i].gate = -1;
    }
    int ls = listen_on(AIPROXY_PORT);
    if (ls == -1) {
        return 1;
    }
    printf("aiproxy: listening on %d, forwarding to /dev/arm/cmd\n", AIPROXY_PORT);
    (void)fflush(stdout);
    for (;;) {
        fd_set rd;
        FD_ZERO(&rd);
        FD_SET(ls, &rd);
        int maxfd = ls;
        for (int i = 0; i < MAX_CLIENTS; i++) {
            if (s_cl[i].fd != -1) {
                FD_SET(s_cl[i].fd, &rd);
                maxfd = (s_cl[i].fd > maxfd) ? s_cl[i].fd : maxfd;
            }
        }
        if (select(maxfd + 1, &rd, NULL, NULL, NULL) < 0) {
            if (errno != EINTR) {
                perror("aiproxy: select");
            }
            continue;
        }
        if (FD_ISSET(ls, &rd)) {
            accept_client(ls);
        }
        for (int i = 0; i < MAX_CLIENTS; i++) {
            if (s_cl[i].fd != -1 && FD_ISSET(s_cl[i].fd, &rd)) {
                read_client(&s_cl[i]);
            }
        }
    }
}
