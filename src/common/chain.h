/* chain.h: the hash chain over gate.log records (U-21, D-74). Pure.
 *
 * Each record carries h=<64 hex> just before its first " | ", where
 *   h = SHA-256( previous h (the 64 hex characters) + the record text without its " h=<hex>" )
 * and the text is the whole line without its newline. The first record ever uses CHAIN_ZERO as
 * its previous h. This is tamper-EVIDENT: a changed, removed or inserted record breaks the chain
 * from there on. Someone who can rewrite the file from that point can recompute it, and a cut
 * tail is invisible unless the latest hash was saved elsewhere. */
#ifndef BRIDLE_CHAIN_H
#define BRIDLE_CHAIN_H

#include <stddef.h>

#define CHAIN_HEX 64
#define CHAIN_ZERO "0000000000000000000000000000000000000000000000000000000000000000"

/* out gets 64 hex characters and a NUL (65 bytes). prev must be 64 hex characters. */
void chain_next(const char prev[CHAIN_HEX + 1], const char *text, size_t len, char out[CHAIN_HEX + 1]);

/* Does s hold exactly CHAIN_HEX lowercase hex characters? */
int chain_is_hex(const char *s);

#endif
