/* supervisor: starts aiproxy and paneld as their users and restarts them if they exit
 * (S3, T-6.3). It never starts or restarts armgate, armsim or armwatch: after those stop,
 * the motor brakes and the operator decides (context/2 section 2). Runs as root, the one
 * exception in NFR-3, because it must start children as two different users.
 * A child that keeps dying within 1 s is restarted at most once a second. On SIGTERM it
 * stops its children and exits, so a redeploy never leaves two copies running. */
#define _QNX_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <grp.h>
#include <sched.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#include "users.h"

#define SUP_PRIO 12
#define DIR "/data/bridle"

typedef struct {
    const char *name;
    uid_t uid;
    int prio;
    pid_t pid;
    double started;
} child_t;

static child_t s_kids[] = {
    {"aiproxy", BRIDLE_UID_PLANNER, 10, -1, 0.0},
    {"paneld", BRIDLE_UID_OPERATOR, 15, -1, 0.0},
};
#define NKIDS (sizeof(s_kids) / sizeof(s_kids[0]))
static volatile sig_atomic_t s_stop;

static double now_s(void)
{
    struct timespec ts;
    (void)clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec + (double)ts.tv_nsec / 1e9;
}

static void on_term(int sig)
{
    (void)sig;
    s_stop = 1;
}

static void start(child_t *k)
{
    char path[64], log[64];
    (void)snprintf(path, sizeof(path), DIR "/%s", k->name);
    (void)snprintf(log, sizeof(log), "/tmp/%s.log", k->name);
    pid_t pid = fork();
    if (pid == 0) {
        struct sched_param sp = {.sched_priority = k->prio};
        gid_t gid = (gid_t)k->uid;
        int fd = open(log, O_WRONLY | O_CREAT | O_APPEND, 0644);
        if (fd != -1) {
            (void)dup2(fd, 1);
            (void)dup2(fd, 2);
            (void)close(fd);
        }
        (void)signal(SIGTERM, SIG_DFL);
        if (sched_setscheduler(0, SCHED_RR, &sp) == -1 || setgroups(1, &gid) != 0 ||
            setgid(gid) != 0 || setuid(k->uid) != 0 || chdir(DIR) != 0) {
            fprintf(stderr, "supervisor: cannot set up %s: %s\n", k->name, strerror(errno));
            _exit(127);
        }
        execl(path, k->name, (char *)NULL);
        fprintf(stderr, "supervisor: exec %s: %s\n", path, strerror(errno));
        _exit(127);
    }
    k->pid = pid;
    k->started = now_s();
    if (pid == -1) {
        printf("supervisor: fork for %s failed: %s\n", k->name, strerror(errno));
    }
}

int main(void)
{
    struct sched_param sp = {.sched_priority = SUP_PRIO};
    (void)sched_setscheduler(0, SCHED_RR, &sp);
    (void)signal(SIGTERM, on_term);
    (void)signal(SIGINT, on_term);
    for (size_t i = 0; i < NKIDS; i++) {
        start(&s_kids[i]);
        printf("supervisor: started %s pid %d as uid %d\n", s_kids[i].name, (int)s_kids[i].pid,
               (int)s_kids[i].uid);
    }
    (void)fflush(stdout);
    while (!s_stop) {
        int status;
        pid_t pid = waitpid(-1, &status, 0);
        if (pid == -1) {
            if (errno == EINTR) {
                continue;
            }
            (void)sleep(1);
            continue;
        }
        double died = now_s();
        for (size_t i = 0; i < NKIDS && !s_stop; i++) {
            child_t *k = &s_kids[i];
            if (k->pid != pid) {
                continue;
            }
            if (died - k->started < 1.0) {
                (void)sleep(1); /* crash loop: at most one restart a second */
            }
            start(k);
            printf("supervisor: %s exited (%s %d); restarted as pid %d in %.1f ms\n", k->name,
                   WIFSIGNALED(status) ? "signal" : "status",
                   WIFSIGNALED(status) ? WTERMSIG(status) : WEXITSTATUS(status), (int)k->pid,
                   (now_s() - died) * 1000.0);
            (void)fflush(stdout);
        }
    }
    for (size_t i = 0; i < NKIDS; i++) {
        if (s_kids[i].pid > 0) {
            (void)kill(s_kids[i].pid, SIGTERM);
        }
    }
    printf("supervisor: stopped aiproxy and paneld, exiting\n");
    return 0;
}
