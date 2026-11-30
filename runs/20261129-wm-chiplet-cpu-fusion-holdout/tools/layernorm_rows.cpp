extern "C" {
extern const float input_rows[], gamma[], beta[];
extern float region_output[];
void layernorm_row(const float*, const float*, const float*, float*, float*, float*);
}
alignas(64) float region_output[ROWS * 514];

__attribute__((noipa)) static void block() {
    for (unsigned row = 0; row < ROWS; ++row) {
        float* means = region_output + ROWS * 512;
        float* inv_stdev = means + ROWS;
        layernorm_row(input_rows + row * 512, gamma, beta, region_output + row * 512,
                      means + row, inv_stdev + row);
    }
}
extern "C" void prepare_guest() {
    for (unsigned i = 0; i < WARM_CALLS; ++i)
        block();
}
extern "C" unsigned run_guest() {
    for (unsigned i = 0; i < REGION_CALLS; ++i)
        block();
    return REGION_CALLS;
}
