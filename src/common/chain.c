/* chain.c: see chain.h. */
#include "chain.h"

#include "sha256.h"

void chain_next(const char prev[CHAIN_HEX + 1], const char *text, size_t len, char out[CHAIN_HEX + 1])
{
    sha256_ctx_t c;
    uint8_t d[32];
    sha256_init(&c);
    sha256_update(&c, prev, CHAIN_HEX);
    sha256_update(&c, text, len);
    sha256_final(&c, d);
    sha256_hex(d, out);
}

int chain_is_hex(const char *s)
{
    for (int i = 0; i < CHAIN_HEX; i++) {
        char ch = s[i];
        if (!((ch >= '0' && ch <= '9') || (ch >= 'a' && ch <= 'f'))) {
            return 0;
        }
    }
    return s[CHAIN_HEX] == '\0';
}
