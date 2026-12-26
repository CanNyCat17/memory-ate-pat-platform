#include <stdio.h>

int main(void) {
    unsigned x = 0x13u, back = 0;
    char bits[9];
    for (int i = 0; i < 8; ++i)
        bits[i] = '0' + ((x >> (7 - i)) & 1u);
    bits[8] = '\0';
    for (int i = 0; i < 8; ++i)
        back = (back << 1) | (unsigned)(bits[i] - '0');
    printf("%s -> %02X\n", bits, back);
    return back != x;
}
