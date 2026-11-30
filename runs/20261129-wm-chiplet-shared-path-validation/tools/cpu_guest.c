#include <stdint.h>

extern const float left_operand[];
extern const float right_operand[];
_Alignas(64) float region_output[16 * 101];

__attribute__((noipa)) static void broadcast_mul(void) {
    for (unsigned row = 0; row < 16; ++row) {
        for (unsigned col = 0; col < 101; ++col) {
            unsigned offset = row * 101 + col;
            float value = left_operand[offset], weight = right_operand[col];
            __asm__ volatile("mulss %1,%0" : "+x"(value) : "x"(weight));
            region_output[offset] = value;
        }
    }
}

void prepare_guest(void) {
    for (unsigned rep = 0; rep < WARM_CALLS; ++rep)
        broadcast_mul();
}

unsigned run_guest(void) {
    for (unsigned rep = 0; rep < REGION_CALLS; ++rep)
        broadcast_mul();
    return REGION_CALLS;
}
