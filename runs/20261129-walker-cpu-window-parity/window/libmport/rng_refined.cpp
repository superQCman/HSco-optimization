// CPU implementation of the pinned ATen CUDA/curand paths, restricted to Walker.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <limits>

extern "C" float __nv_logf(float);
extern "C" float walker_turn_sin(float);
extern "C" float walker_turn_cos(float);
namespace {
using Quad = std::array<uint32_t, 4>;

// curand_init(seed, thread_idx, offset): subsequences are 2^66 32-bit
// outputs apart and each low 64-bit counter unit represents four outputs.
Quad philox(uint64_t seed, uint64_t thread_idx, uint64_t offset) {
    const auto block = offset / 4;
    Quad c{uint32_t(block), uint32_t(block >> 32), uint32_t(thread_idx), uint32_t(thread_idx >> 32)};
    uint32_t k0 = uint32_t(seed), k1 = uint32_t(seed >> 32);
    for (int round = 0; round < 10; ++round) {
        uint64_t p0 = uint64_t(c[0]) * 0xD2511F53u;
        uint64_t p1 = uint64_t(c[2]) * 0xCD9E8D57u;
        c = {uint32_t(p1 >> 32) ^ c[1] ^ k0, uint32_t(p1),
             uint32_t(p0 >> 32) ^ c[3] ^ k1, uint32_t(p0)};
        k0 += 0x9E3779B9u;
        k1 += 0xBB67AE85u;
    }
    return c;
}

constexpr uint64_t block_size = 256;
constexpr float inv32 = 0x1p-32f;
constexpr float phase_scale = inv32 * 6.2831855f;
constexpr float half_epsilon = std::numeric_limits<float>::epsilon() / 2.f;

float uniform(uint32_t x) {
    return std::fma(float(x), inv32, inv32 / 2.f);
}

// curand_normal4 produces (sin,cos) for each adjacent pair, not (cos,sin).
// CPU libm substitutes for CUDA's logf/__sincosf/sqrtf hardware arithmetic;
// output is intended to match within tolerance, not necessarily bit-for-bit.
void normal_pair(uint32_t x, uint32_t y, float (&v)[4], int i) {
    float phase = std::fma(float(y), phase_scale, phase_scale / 2.f);
    float scale = std::sqrt(-2.f * __nv_logf(uniform(x)));
    v[i] = walker_turn_sin(phase) * scale;
    v[i + 1] = walker_turn_cos(phase) * scale;
}
}  // namespace

extern "C" {
// DistributionTemplates.h calc_execution_policy, FP32 unroll factor of four.
// Return offset consumption in 32-bit words (don't infer from sample count).
uint64_t walker_fill(float* dst, uint64_t n, uint64_t seed, uint64_t offset,
                     uint32_t max_blocks, bool exponential, float lambda) {
    if (!n) return 0;
    const uint64_t stride = block_size * std::min<uint64_t>((n + block_size - 1) / block_size, max_blocks);
    const uint64_t rounds = (n - 1) / (4 * stride) + 1;
    for (uint64_t r = 0; r < rounds; ++r) {
        for (uint64_t t = 0; t < stride && 4 * stride * r + t < n; ++t) {
            const auto x = philox(seed, t, offset + 4 * r);
            float v[4];
            if (exponential) {
                for (int j = 0; j < 4; ++j) {
                    float u = uniform(x[j]);
                    v[j] = (-1.f / lambda) * (u >= 1.f - half_epsilon ? -half_epsilon : __nv_logf(u));
                }
            } else {
                normal_pair(x[0], x[1], v, 0);
                normal_pair(x[2], x[3], v, 2);
            }
            for (int j = 0; j < 4; ++j) {
                const uint64_t i = 4 * stride * r + t + stride * j;
                if (i < n) dst[i] = v[j];
            }
        }
    }
    return 4 * rounds;
}

// Randperm.cu n=5 -> radix sort low 7 bits, with stable sorting. Key
// generation uses the non-FBCODE random_from_to path: range=2^32-1 selects
// the 64-bit route, even though the destination keys are int32.
uint32_t walker_randperm5(int64_t* dst, uint64_t seed, uint64_t offset) {
    constexpr int n = 5;
    struct KeyIndex { uint32_t key; int64_t index; };
    KeyIndex keys[n];
    for (int i = 0; i < n; ++i) {
        const auto x = philox(seed, i, offset);
        uint64_t bits = (uint64_t(x[0]) << 32) | x[1];
        uint32_t key = uint32_t(bits % 0xffffffffu) - 0x80000000u;
        keys[i] = {key & 0x7fu, i};
    }
    std::stable_sort(keys, keys + n, [](KeyIndex a, KeyIndex b) { return a.key < b.key; });
    for (int i = 0; i < n; ++i) dst[i] = keys[i].index;
    uint32_t shuffled_islands = 0;
    for (int first = 0, next; first < n; first = next) {
        for (next = first + 1; next < n && keys[next].key == keys[first].key; ++next) {}
        if (next - first < 2) continue;
        ++shuffled_islands;
        // A maximum of four scalar curand() calls, so only one block is read.
        const auto x = philox(seed, first, offset + 4);
        for (int i = next - first - 1, j = 0; i > 0; --i, ++j) {
            int at = x[j] % (i + 1);
            std::swap(dst[first + i], dst[first + at]);
        }
    }
    // Tie kernel reserves round_up(n,4)=8 offsets even when there are no ties;
    // Python advances those eight plus the four reserved for key generation.
    return shuffled_islands;
}
}
