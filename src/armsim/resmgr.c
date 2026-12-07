/* resmgr.c: /dev/motor (devctl setpoint exchange, gate only) and
 * /dev/motor/state (one MS line per open, read-only). */
#define _QNX_SOURCE
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>

struct sim_ocb;
#define IOFUNC_OCB_T struct sim_ocb
#include <sys/iofunc.h> /* before dispatch.h so RESMGR_OCB_T is our OCB */
#include <sys/dispatch.h>

#include "armsim.h"
#include "motor_dcmd.h"
#include "privdrop.h"
#include "users.h"

#define OCB_POOL 8
#define SIM_STATE_MAX 320   /* also the /dev/simnoise status line (U-23) */

typedef struct sim_ocb {
    iofunc_ocb_t hdr; /* must be first */
    int in_use;
    size_t len;
    char buf[SIM_STATE_MAX];
} sim_ocb_t;

typedef enum { DEV_MOTOR, DEV_STATE, DEV_BRAKE, DEV_SIMCTL, DEV_SIMNOISE, DEV_COUNT } dev_id_t;

static armsim_t *s_sim;
static sim_ocb_t s_pool[OCB_POOL];
static iofunc_attr_t s_attr[DEV_COUNT];

/* Fixed OCB pool; the resource manager is single-threaded. */
static sim_ocb_t *ocb_calloc(resmgr_context_t *ctp, iofunc_attr_t *attr)
{
    (void)ctp;
    (void)attr;
    for (int i = 0; i < OCB_POOL; i++) {
        if (!s_pool[i].in_use) {
            memset(&s_pool[i], 0, sizeof(s_pool[i]));
            s_pool[i].in_use = 1;
            return &s_pool[i];
        }
    }
    errno = EMFILE;
    return NULL;
}

static void ocb_free(sim_ocb_t *ocb)
{
    ocb->in_use = 0;
}

static iofunc_funcs_t s_ocb_funcs = {_IOFUNC_NFUNCS, ocb_calloc, ocb_free, NULL, NULL, NULL};
static iofunc_mount_t s_mount = {.funcs = &s_ocb_funcs};

static int io_devctl(resmgr_context_t *ctp, io_devctl_t *msg, sim_ocb_t *ocb)
{
    int status = iofunc_devctl_default(ctp, msg, &ocb->hdr);
    if (status != _RESMGR_DEFAULT) {
        return status;
    }
    if (msg->i.dcmd != DCMD_MOTOR_XCHG && msg->i.dcmd != DCMD_MOTOR_QUERY) {
        return ENOSYS;
    }
    /* Only an open of /dev/motor with write access may drive the motor (D-32):
     * the 0600 mode then decides who that is. */
    if (ocb->hdr.attr != &s_attr[DEV_MOTOR] || (ocb->hdr.ioflag & _IO_FLAG_WR) == 0) {
        return EPERM;
    }
    if (msg->i.nbytes < sizeof(motor_msg_t)) {
        return EINVAL;
    }
    motor_msg_t *data = _DEVCTL_DATA(msg->i);
    motor_msg_t in;
    memcpy(&in, data, sizeof(in));
    motor_reply_t rep;
    if (msg->i.dcmd == DCMD_MOTOR_XCHG) {
        armsim_exchange(s_sim, &in.sp, &rep);
    } else {
        armsim_query(s_sim, &rep);
    }
    memset(&msg->o, 0, sizeof(msg->o));
    memcpy(_DEVCTL_DATA(msg->o), &rep, sizeof(rep));
    msg->o.ret_val = EOK;
    msg->o.nbytes = sizeof(motor_msg_t);
    return _RESMGR_PTR(ctp, &msg->o, sizeof(msg->o) + sizeof(motor_msg_t));
}

static int io_read(resmgr_context_t *ctp, io_read_t *msg, sim_ocb_t *ocb)
{
    int status = iofunc_read_verify(ctp, msg, &ocb->hdr, NULL);
    if (status != EOK) {
        return status;
    }
    if ((msg->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE) {
        return ENOSYS;
    }
    int noise = ocb->hdr.attr == &s_attr[DEV_SIMNOISE];
    if (ocb->hdr.attr != &s_attr[DEV_STATE] && !noise) {
        _IO_SET_READ_NBYTES(ctp, 0);
        return _RESMGR_NPARTS(0);
    }
    if (ocb->hdr.offset == 0) {
        if (noise) {
            if (pthread_mutex_lock(&s_sim->lock) != 0) {
                return EIO;
            }
            ocb->len = armsim_simnoise_status(s_sim, ocb->buf, sizeof(ocb->buf));
            (void)pthread_mutex_unlock(&s_sim->lock);
        } else {
            ocb->len = armsim_snapshot(s_sim, ocb->buf, sizeof(ocb->buf));
        }
    }
    size_t off = (ocb->hdr.offset < (off_t)ocb->len) ? (size_t)ocb->hdr.offset : ocb->len;
    size_t n = ocb->len - off;
    size_t want = (size_t)_IO_READ_GET_NBYTES(msg);
    if (n > want) {
        n = want;
    }
    ocb->hdr.offset += (off_t)n;
    _IO_SET_READ_NBYTES(ctp, (ssize_t)n);
    if (n == 0) {
        return _RESMGR_NPARTS(0);
    }
    SETIOV(ctp->iov, ocb->buf + off, n);
    return _RESMGR_NPARTS(1);
}

/* Only /dev/motor/brake takes writes (setpoints arrive by devctl): one line from armwatch,
 * "BRAKE reason=R-MON-01 joint=<n>". The 0600 monitor-owned mode decides who may write. */
static int io_write(resmgr_context_t *ctp, io_write_t *msg, sim_ocb_t *ocb)
{
    int status = iofunc_write_verify(ctp, msg, &ocb->hdr, NULL);
    if (status != EOK) {
        return status;
    }
    int simctl = ocb->hdr.attr == &s_attr[DEV_SIMCTL];
    int simnoise = ocb->hdr.attr == &s_attr[DEV_SIMNOISE];
    if ((!simctl && !simnoise && ocb->hdr.attr != &s_attr[DEV_BRAKE]) || (msg->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE) {
        return EBADF;
    }
    size_t n = (size_t)_IO_WRITE_GET_NBYTES(msg);
    char line[96];
    size_t take = (n < sizeof(line) - 1u) ? n : sizeof(line) - 1u;
    if (resmgr_msgread(ctp, line, take, sizeof(msg->i)) != (ssize_t)take) {
        return EIO;
    }
    line[take] = '\0';
    if (simnoise) { /* U-23 (D-77): sensor noise profile, root only (0600 root), never via paneld */
        if (pthread_mutex_lock(&s_sim->lock) != 0) {
            return EIO;
        }
        int rc = armsim_simnoise(s_sim, line);
        (void)pthread_mutex_unlock(&s_sim->lock);
        if (rc != 0) {
            return EINVAL;
        }
        line[strcspn(line, "\r\n")] = '\0';
        printf("armsim: simnoise %s\n", line);
        (void)fflush(stdout);
        _IO_SET_WRITE_NBYTES(ctp, (ssize_t)n);
        return EOK;
    }
    if (simctl) { /* S4 fault injection (operator only, 0600): KETTLE, FREEZE, UNFREEZE */
        if (pthread_mutex_lock(&s_sim->lock) != 0) {
            return EIO;
        }
        int rc = armsim_simctl(s_sim, line);
        (void)pthread_mutex_unlock(&s_sim->lock);
        if (rc != 0) {
            return EINVAL;
        }
        line[strcspn(line, "\r\n")] = '\0';
        printf("armsim: simctl %s\n", line);
        (void)fflush(stdout);
        _IO_SET_WRITE_NBYTES(ctp, (ssize_t)n);
        return EOK;
    }
    char reason[16];
    int joint = -1;
    if (sscanf(line, "BRAKE reason=%15s joint=%d", reason, &joint) < 1 || strcmp(reason, "R-MON-01") != 0) {
        return EINVAL;
    }
    armsim_monitor_brake(s_sim, reason, joint);
    _IO_SET_WRITE_NBYTES(ctp, (ssize_t)n);
    return EOK;
}

static int attach_one(dispatch_t *dpp, const char *path, dev_id_t d, mode_t mode, uid_t uid,
                      resmgr_connect_funcs_t *cf, resmgr_io_funcs_t *iof)
{
    iofunc_attr_init(&s_attr[d], S_IFNAM | mode, NULL, NULL);
    s_attr[d].uid = uid;
    s_attr[d].gid = (gid_t)uid;
    s_attr[d].mount = &s_mount;
    int id = resmgr_attach(dpp, NULL, path, _FTYPE_ANY, 0, cf, iof, &s_attr[d]);
    if (id == -1) {
        fprintf(stderr, "armsim: resmgr_attach %s: %s\n", path, strerror(errno));
    }
    return id;
}

int armsim_resmgr_run(armsim_t *m)
{
    static resmgr_connect_funcs_t cf;
    static resmgr_io_funcs_t iof;
    s_sim = m;

    dispatch_t *dpp = dispatch_create();
    if (dpp == NULL) {
        fprintf(stderr, "armsim: dispatch_create: %s\n", strerror(errno));
        return -1;
    }
    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &cf, _RESMGR_IO_NFUNCS, &iof);
    iof.devctl = io_devctl;
    iof.read = io_read;
    iof.write = io_write;

    /* /dev/motor belongs to the gate user, so only armgate can drive the motor
     * (D-32, D-34). Anyone may read /dev/motor/state. */
    if (attach_one(dpp, "/dev/motor", DEV_MOTOR, 0600, BRIDLE_UID_GATE, &cf, &iof) == -1 ||
        attach_one(dpp, "/dev/motor/state", DEV_STATE, 0444, BRIDLE_UID_MOTOR, &cf, &iof) == -1 ||
        attach_one(dpp, "/dev/motor/brake", DEV_BRAKE, 0600, BRIDLE_UID_MONITOR, &cf, &iof) == -1 ||
        attach_one(dpp, "/dev/simctl", DEV_SIMCTL, 0600, BRIDLE_UID_OPERATOR, &cf, &iof) == -1 ||
        /* U-23 (D-77): root only. paneld (operator) cannot open it, so nothing on the network
         * or the planner side can switch the noise; only an operator over ssh as root. */
        attach_one(dpp, "/dev/simnoise", DEV_SIMNOISE, 0600, 0, &cf, &iof) == -1) {
        return -1;
    }
    resmgr_context_t *ctp = resmgr_context_alloc(dpp);
    if (ctp == NULL) {
        fprintf(stderr, "armsim: resmgr_context_alloc: %s\n", strerror(errno));
        return -1;
    }
    if (bridle_drop_to("armsim", BRIDLE_UID_MOTOR) != 0) {
        return -1;
    }
    printf("armsim: /dev/motor, /dev/motor/state and /dev/motor/brake ready (braked at rest)\n");
    (void)fflush(stdout);
    for (;;) {
        if (resmgr_block(ctp) == NULL) {
            fprintf(stderr, "armsim: resmgr_block: %s\n", strerror(errno));
            continue;
        }
        (void)resmgr_handler(ctp);
    }
}
