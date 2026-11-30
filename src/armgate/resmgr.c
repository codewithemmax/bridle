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
#define WRITE_MAX (PROTO_LINE_MAX + 2) /* line, optional CR, LF */

typedef struct gate_ocb {
    iofunc_ocb_t hdr; /* must be first */
    int in_use;
    size_t len;
    char buf[ARMGATE_STATE_MAX]; /* this client's reply, or its state snapshot */
} gate_ocb_t;

typedef enum { DEV_CMD, DEV_STATE, DEV_ADMIN, DEV_COUNT } dev_id_t;

static armgate_t *s_gate;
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
    armgate_command(s_gate, dev == DEV_ADMIN ? PATH_ADMIN : PATH_CMD, line, ocb->buf,
                    sizeof(ocb->buf) - 1u);
    ocb->len = strlen(ocb->buf);
    ocb->buf[ocb->len++] = '\n';
    ocb->hdr.offset = 0; /* the next read returns this reply */
    _IO_SET_WRITE_NBYTES(ctp, (ssize_t)n);
    return EOK;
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
    resmgr_context_t *ctp = resmgr_context_alloc(dpp);
    if (ctp == NULL) {
        fprintf(stderr, "armgate: resmgr_context_alloc: %s\n", strerror(errno));
        return -1;
    }
    /* Paths are attached and the tick thread runs at 70: root is no longer needed. */
    if (bridle_drop_to("armgate", BRIDLE_UID_GATE) != 0) {
        return -1;
    }
    printf("armgate: /dev/arm/cmd, /dev/arm/state, /dev/arm/admin ready (HOLD)\n");
    (void)fflush(stdout);
    for (;;) {
        if (resmgr_block(ctp) == NULL) {
            fprintf(stderr, "armgate: resmgr_block: %s\n", strerror(errno));
            continue;
        }
        (void)resmgr_handler(ctp);
    }
}
