#include <stddef.h>
#include <stdint.h>
struct Region { const float *x, *w, *bias; unsigned rows, ln; };
extern const struct Region workload[];
extern void layernorm_row(const float*, const float*, const float*, float*, float*, float*);
extern int emit_bytes(const void*, unsigned long);
extern unsigned run_roi(unsigned);
static const struct Region *current;
_Alignas(4096) float region_output[512 * 514];

__attribute__((noipa)) static void broadcast(const struct Region *p) {
    for (unsigned row = 0; row < p->rows; ++row) {
        for (unsigned col = 0; col < 101; ++col) {
            unsigned offset = row * 101 + col;
            float x = p->x[offset], y = p->w[col];
            __asm__ volatile("mulss %1,%0" : "+x"(x) : "x"(y));
            region_output[offset] = x;
        }
    }
}
__attribute__((noipa)) static void evaluate(void) {
    const struct Region *p = current;
    if (!p->ln) { broadcast(p); return; }
    float *means = region_output + p->rows * 512;
    float *invdev = means + p->rows;
    for (unsigned i = 0; i < p->rows; ++i)
        layernorm_row(p->x + i * 512, p->w, p->bias, region_output + i * 512,
                      means + i, invdev + i);
}
unsigned run_guest(void) { evaluate(); evaluate(); return 2; }
int execute_window(unsigned mode) {
    for (const struct Region *r = workload; r->x; r++) {
        current = r;
        evaluate(); evaluate();
        if (run_roi(mode) != 2) return 90;
        size_t bytes = 4UL * r->rows * (r->ln ? 514 : 101);
        if (emit_bytes(region_output, bytes)) return 91;
    }
    return 0;
}
