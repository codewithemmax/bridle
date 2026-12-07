/* sha256.h: SHA-256 (FIPS 180-4), written fresh, no OpenSSL. Pure: no allocation, no I/O. */
#ifndef BRIDLE_SHA256_H
#define BRIDLE_SHA256_H

#include <stddef.h>
#include <stdint.h>

typedef struct {
    uint32_t h[8];
    uint8_t buf[64];
    uint64_t total;   /* bytes fed so far */
    size_t used;      /* bytes waiting in buf */
} sha256_ctx_t;

void sha256_init(sha256_ctx_t *c);
void sha256_update(sha256_ctx_t *c, const void *data, size_t len);
void sha256_final(sha256_ctx_t *c, uint8_t out[32]);
/* Hex of out: 64 lowercase characters and a NUL. */
void sha256_hex(const uint8_t digest[32], char out[65]);

#endif
