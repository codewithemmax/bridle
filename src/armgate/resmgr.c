/* resmgr.c: the /dev/arm resource manager. cmd and admin take one command per
 * write() and return that client's reply on read(); state returns one ST line. */
#define _QNX_SOURCE
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>

struct gate_ocb;
#define IOFUNC_OCB_T struct gate_ocb
#include <sys/iofunc.h> /* before dispatch.h so RESMGR_OCB_T is our OCB */
#include <sys/dispatch.h>

#include "armgate.h"
#include "privdrop.h"
#include "users.h"

#define OCB_POOL 16
/* line, optional CR, LF. A PLAN line (D-72) may be longer than a command line; every other
 * line is still refused by validate.c past PROTO_LINE_MAX. */
#define WRITE_MAX (PROTO_PLAN_LINE_MAX + 2)

typedef struct gate_ocb {
    iofunc_ocb_t hdr; /* must be first */
    int in_use;
    size_t len;
    unsigned seen_gen;           /* C1: the state generation this reader last read */
    char buf[ARMGATE_STATE_MAX]; /* this client's reply, or its state snapshot */
} gate_ocb_t;

typedef enum { DEV_CMD, DEV_STATE, DEV_ADMIN, DEV_COUNT } dev_id_t;

static armgate_t *s_gate;
/* C1 (T-6.7): readers of /dev/arm/state can arm a notification (ionotify, or select()),
 * and the tick thread fires them by a pulse to this thread about 33 times a second. */
static iofunc_notify_t s_notify[3];
static volatile int s_state_coid = -1;
static unsigned s_state_gen;     /* bumped by each state pulse (resmgr thread only) */
static int s_state_code = -1;
static gate_ocb_t s_pool[OCB_POOL];
static iofunc_attr_t s_attr[DEV_COUNT];

/* Fixed OCB pool: no allocation after start-up (context/4 C rule 6). The
 * resource manager is single-threaded, so the pool needs no lock. */
static gate_ocb_t *ocb_calloc(resmgr_context_t *ctp, iofunc_attr_t *attr)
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

static void ocb_free(gate_ocb_t *ocb)
{
    ocb->in_use = 0;
}

static iofunc_funcs_t s_ocb_funcs = {_IOFUNC_NFUNCS, ocb_calloc, ocb_free, NULL, NULL, NULL};
static iofunc_mount_t s_mount = {.funcs = &s_ocb_funcs};

static dev_id_t dev_of(const gate_ocb_t *ocb)
{
    for (int d = 0; d < DEV_COUNT; d++) {
        if (ocb->hdr.attr == &s_attr[d]) {
            return (dev_id_t)d;
        }
    }
    return DEV_COUNT;
}

static int io_write(resmgr_context_t *ctp, io_write_t *msg, gate_ocb_t *ocb)
{
    int status = iofunc_write_verify(ctp, msg, &ocb->hdr, NULL);
    if (status != EOK) {
        return status;
    }
    if ((msg->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE) {
        return ENOSYS;
    }
    dev_id_t dev = dev_of(ocb);
    if (dev != DEV_CMD && dev != DEV_ADMIN) {
        return EBADF;
    }
    size_t n = (size_t)_IO_WRITE_GET_NBYTES(msg);
    char line[WRITE_MAX + 2];
    /* Read at most one byte past the limit; a longer write fails R-FMT-01. */
    size_t take = (n < WRITE_MAX + 1u) ? n : WRITE_MAX + 1u;
    ssize_t got = resmgr_msgread(ctp, line, take, sizeof(msg->i));
    if (got < 0) {
        return errno;
    }
    line[got] = '\0';
    for (ssize_t i = 0; i < got; i++) {
        if (line[i] == '\0') {
            line[i] = '\x01'; /* a NUL byte is a format error, not an end (D-28) */
        }
    }
    gate_path_t path = (dev == DEV_ADMIN) ? PATH_ADMIN : PATH_CMD;
    if (gate_is_plan(line)) { /* dry-run: on the admin path it is refused by R-AUTH-01 */
        armgate_plan(s_gate, path, line, ocb->buf, sizeof(ocb->buf) - 1u);
    } else {
        armgate_command(s_gate, path, line, ocb->buf, sizeof(ocb->buf) - 1u);
    }
    ocb->len = strlen(ocb->buf);
    ocb->buf[ocb->len++] = '\n';
    ocb->hdr.offset = 0; /* the next read returns this reply */
    _IO_SET_WRITE_NBYTES(ctp, (ssize_t)n);
    return EOK;
}

static int io_notify(resmgr_context_t *ctp, io_notify_t *msg, gate_ocb_t *ocb)
{
    if (dev_of(ocb) != DEV_STATE) {
        return ENOSYS;
    }
    /* Ready while a newer state exists than this reader last read: select() re-polls after
     * the event, and "never ready" would make it sleep again. */
    int trig = (ocb->seen_gen != s_state_gen) ? _NOTIFY_COND_INPUT : 0;
    return iofunc_notify(ctp, msg, s_notify, trig, NULL, NULL);
}

static int io_close_ocb(resmgr_context_t *ctp, void *reserved, gate_ocb_t *ocb)
{
    if (dev_of(ocb) == DEV_STATE) {
        iofunc_notify_remove(ctp, s_notify);
    }
    return iofunc_close_ocb_default(ctp, reserved, &ocb->hdr);
}

static int on_state_pulse(message_context_t *ctp, int code, unsigned flags, void *handle)
{
    (void)ctp;
    (void)code;
    (void)flags;
    (void)handle;
    s_state_gen++;
    iofunc_notify_trigger(s_notify, 1, IOFUNC_NOTIFY_INPUT);
    return 0;
}

void armgate_state_ready(void)
{
    int coid = s_state_coid;
    if (coid != -1) {
        (void)MsgSendPulse(coid, 15, s_state_code, 0); /* non-blocking; never stalls the tick */
    }
}

static int io_read(resmgr_context_t *ctp, io_read_t *msg, gate_ocb_t *ocb)
{
    int status = iofunc_read_verify(ctp, msg, &ocb->hdr, NULL);
    if (status != EOK) {
        return status;
    }
    if ((msg->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE) {
        return ENOSYS;
    }
    if (dev_of(ocb) == DEV_STATE && ocb->hdr.offset == 0) {
        ocb->len = armgate_snapshot(s_gate, ocb->buf, sizeof(ocb->buf));
        ocb->seen_gen = s_state_gen;
    }
    size_t off = (ocb->hdr.offset < (off_t)ocb->len) ? (size_t)ocb->hdr.offset : ocb->len;
    size_t want = (size_t)_IO_READ_GET_NBYTES(msg);
    size_t n = ocb->len - off;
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

static int attach_one(dispatch_t *dpp, const char *path, dev_id_t d, mode_t mode, uid_t uid,
                      gid_t gid, resmgr_connect_funcs_t *cf, resmgr_io_funcs_t *iof)
{
    iofunc_attr_init(&s_attr[d], S_IFNAM | mode, NULL, NULL);
    s_attr[d].uid = uid;
    s_attr[d].gid = gid;
    s_attr[d].mount = &s_mount;
    int id = resmgr_attach(dpp, NULL, path, _FTYPE_ANY, 0, cf, iof, &s_attr[d]);
    if (id == -1) {
        fprintf(stderr, "armgate: resmgr_attach %s: %s\n", path, strerror(errno));
    }
    return id;
}

int armgate_resmgr_run(armgate_t *g)
{
    static resmgr_connect_funcs_t cf;
    static resmgr_io_funcs_t iof;
    s_gate = g;

    dispatch_t *dpp = dispatch_create();
    if (dpp == NULL) {
        fprintf(stderr, "armgate: dispatch_create: %s\n", strerror(errno));
        return -1;
    }
    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &cf, _RESMGR_IO_NFUNCS, &iof);
    iof.read = io_read;
    iof.write = io_write;
    iof.notify = io_notify;
    iof.close_ocb = io_close_ocb;
    IOFUNC_NOTIFY_INIT(s_notify);

    /* cmd: the planner group may write; admin: the operator only; state: anyone
     * may read (D-28, D-34). */
    if (attach_one(dpp, "/dev/arm/cmd", DEV_CMD, 0660, BRIDLE_UID_GATE, BRIDLE_UID_PLANNER, &cf,
                   &iof) == -1 ||
        attach_one(dpp, "/dev/arm/state", DEV_STATE, 0444, BRIDLE_UID_GATE, BRIDLE_UID_GATE, &cf,
                   &iof) == -1 ||
        attach_one(dpp, "/dev/arm/admin", DEV_ADMIN, 0600, BRIDLE_UID_OPERATOR,
                   BRIDLE_UID_OPERATOR, &cf, &iof) == -1) {
        return -1;
    }
    s_state_code = pulse_attach(dpp, MSG_FLAG_ALLOC_PULSE, 0, on_state_pulse, NULL);
    int coid = (s_state_code == -1) ? -1 : message_connect(dpp, MSG_FLAG_SIDE_CHANNEL);
    if (coid == -1) {
        fprintf(stderr, "armgate: state notify setup: %s\n", strerror(errno));
        return -1;
    }
    dispatch_context_t *ctp = dispatch_context_alloc(dpp);
    if (ctp == NULL) {
        fprintf(stderr, "armgate: dispatch_context_alloc: %s\n", strerror(errno));
        return -1;
    }
    s_state_coid = coid;
    /* Paths are attached and the tick thread runs at 70: root is no longer needed. */
    if (bridle_drop_to("armgate", BRIDLE_UID_GATE) != 0) {
        return -1;
    }
    printf("armgate: /dev/arm/cmd, /dev/arm/state, /dev/arm/admin ready (HOLD)\n");
    (void)fflush(stdout);
    for (;;) {
        if (dispatch_block(ctp) == NULL) {
            fprintf(stderr, "armgate: dispatch_block: %s\n", strerror(errno));
            continue;
        }
        (void)dispatch_handler(ctp);
    }
}
