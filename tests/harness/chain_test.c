/* chain_test.c: NIST vectors for sha256.c and the chain_next() cases (U-21 step A). Host only. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "chain.h"
#include "sha256.h"

static int bad;

static void expect(const char *what, const char *got, const char *want)
{
    if (strcmp(got, want) != 0) {
        printf("FAIL %s\n  got  %s\n  want %s\n", what, got, want);
        bad++;
    } else {
        printf("ok   %s\n", what);
    }
}

static void sha_of(const void *d, size_t n, char hex[65])
{
    sha256_ctx_t c;
    uint8_t out[32];
    sha256_init(&c);
    sha256_update(&c, d, n);
    sha256_final(&c, out);
    sha256_hex(out, hex);
}

int main(void)
{
    char h[65];
    sha_of("", 0, h);
    expect("NIST empty string", h, "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
    sha_of("abc", 3, h);
    expect("NIST abc", h, "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
    const char *m448 = "abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq";
    sha_of(m448, strlen(m448), h);
    expect("NIST 448-bit message", h, "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1");

    char *mil = malloc(1000000);
    memset(mil, 'a', 1000000);
    sha_of(mil, 1000000, h);
    expect("NIST one million a", h, "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0");
    sha256_ctx_t c;
    uint8_t out[32];
    sha256_init(&c);
    for (size_t i = 0; i < 1000000; i += 7) {   /* odd chunks cross the 64-byte block edge */
        size_t n = 1000000 - i < 7 ? 1000000 - i : 7;
        sha256_update(&c, mil + i, n);
    }
    sha256_final(&c, out);
    sha256_hex(out, h);
    expect("one million a in 7-byte pieces", h, "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0");
    free(mil);

    /* 55, 56 and 64 byte messages: the padding edges */
    char buf[64];
    memset(buf, 'a', sizeof(buf));
    sha_of(buf, 55, h);
    expect("55 bytes", h, "9f4390f8d30c2dd92ec9f095b65e2b9ae9b0a925a5258e241c9f1e910f734318");
    sha_of(buf, 56, h);
    expect("56 bytes", h, "b35439a4ac6f0948b6d6f9e3c6af0f5f590ce20f1bde7090ef7970686ec6738a");
    sha_of(buf, 64, h);
    expect("64 bytes", h, "ffe054fe7ae0cb6dc65c3af9b61d5209f439851db43d0ba5997337df154668eb");

    /* chain_next = SHA-256(prev hex || text) */
    const char *text = "1 cmd OK - h | HB seq=1 | OK";
    char want[65], x[65];
    chain_next(CHAIN_ZERO, text, strlen(text), x);
    {
        char both[200];
        snprintf(both, sizeof(both), "%s%s", CHAIN_ZERO, text);
        sha_of(both, strlen(both), want);
    }
    expect("chain_next is SHA-256 of prev then text", x, want);
    expect("chain_next known value", x, "50083627bef8e3192fe13c550ac15cc0eddf8f3094130c9c65017e16dd24f06e");
    char y[65], z[65];
    chain_next(x, text, strlen(text), y);
    if (strcmp(x, y) == 0) { printf("FAIL next hash equals previous\n"); bad++; } else { printf("ok   a new previous gives a new hash\n"); }
    char t2[64];
    snprintf(t2, sizeof(t2), "%s", text);
    t2[5] ^= 1;   /* one flipped bit in the text */
    chain_next(CHAIN_ZERO, t2, strlen(t2), z);
    if (strcmp(x, z) == 0) { printf("FAIL flipped bit not seen\n"); bad++; } else { printf("ok   one flipped bit changes the hash\n"); }
    chain_next(CHAIN_ZERO, text, strlen(text) - 1, z);
    if (strcmp(x, z) == 0) { printf("FAIL shorter text not seen\n"); bad++; } else { printf("ok   a shorter text changes the hash\n"); }
    if (chain_is_hex(x) && !chain_is_hex("ABC") && !chain_is_hex(CHAIN_ZERO "0") &&
        !chain_is_hex("g000000000000000000000000000000000000000000000000000000000000000")) {
        printf("ok   chain_is_hex\n");
    } else { printf("FAIL chain_is_hex\n"); bad++; }

    printf(bad ? "chain_test: %d FAILED\n" : "chain_test: all passed\n", bad);
    return bad ? 1 : 0;
}
