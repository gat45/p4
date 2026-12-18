#include "orbe_text.h"
#include <stdio.h>
#include <string.h>

static int check(const int *ids, int n, size_t cap, const char *expected)
{
    char out[256];
    size_t got = orbe_detokenize(ids, n, out, cap);
    if (expected == NULL) {
        if (got != (size_t)-1) {
            printf("expected error, got %zu\n", got);
            return 1;
        }
        return 0;
    }
    if (got != strlen(expected) || strcmp(out, expected) != 0) {
        printf("mismatch: got %zu '%s', expected '%s'\n", got, out, expected);
        return 1;
    }
    return 0;
}

int main(void)
{
    const int prompt[] = {527, 374, 795};
    const int gen[] = {305, 402, 286, 108, 346, 46, 10, 10, 290,
                       305, 312, 411, 44, 323, 431, 354};
    int full[19];
    memcpy(full, prompt, sizeof(prompt));
    memcpy(full + 3, gen, sizeof(gen));
    const char *expected =
        "Le petit chat était très flée.\n\nIl était une fois, il y avait";

    int rc = 0;
    rc |= check(prompt, 3, 256, "Le petit chat");
    rc |= check(full, 19, 256, expected);
    rc |= check(gen, 16, 256, " était très flée.\n\nIl était une fois, il y avait");
    rc |= check(prompt, 0, 256, "");
    rc |= check(prompt, 3, 4, NULL);
    const int bad[] = {527, 1024};
    rc |= check(bad, 2, 256, NULL);
    const int neg[] = {-1};
    rc |= check(neg, 1, 256, NULL);
    if (rc == 0) {
        puts("orbe_text C ok");
    }
    return rc;
}
