// Separate mechanism smoke, not a rerun of the continuous Walker process.
#include <stdint.h>

static inline float guest_unsigned_float(uint32_t u) {
    // Gem5 24.1 CVTSI2SS decoder fixes Ed even for REX.W. Construct exact FP64
    // from two signed 16-bit-sized parts, then round once to FP32 as CUDA does.
    int hi=u>>16,lo=u&65535;
    double a,b;
    __asm__("cvtsi2sdl %1,%0":"=x"(a):"r"(hi));
    __asm__("cvtsi2sdl %1,%0":"=x"(b):"r"(lo));
    double x=a*65536.0+b; float f;
    __asm__("cvtsd2ss %1,%0":"=x"(f):"x"(x));
    return f;
}
static inline float legacy(uint32_t u) {
    int64_t x=u;float f;
    __asm__("cvtsi2ssq %1,%0":"=x"(f):"r"(x));
    return f;
}
#define run_pilot unused_continuous_driver
#include "../backend.cc"
#undef run_pilot

static void anchor(unsigned e) {
    const Step& s=trace[e]; CHECK(s.e==e&&s.mailbox,120);
    float* dst=allocate(s.x); unsigned n=num(s.x);
    for(unsigned i=0;i<n;i++)dst[i]=s.mailbox[i];
}
static void apply(unsigned e,bool snap=false) {
    CHECK(trace[e].e==e,121);
    Step s=trace[e];s.snapshot=snap;run_step(s);
}

extern "C" int run_pilot(long argc,char** argv) {
    CHECK(argc==2&&(argv[1][0]=='g'||argv[1][0]=='n'),80);
    sim=argv[1][0]=='g';
    for(auto init:initial){objects[init.obj]=init.data;sizes[init.obj]=init.n;readonly_object[init.obj]=true;}
    const uint32_t words[]={0u,1u,0x7fffffffu,0x80000000u,0xf1234567u,0xffffffffu};
    float got[12];
    mark(9900,false);
    for(unsigned i=0;i<6;i++) {got[i]=legacy(words[i]);got[6+i]=guest_unsigned_float(words[i]);}
    mark(9900,true);
    packet(9,0,0,12,0,0,0,got,sizeof got);

    mark(9000,false);
    anchor(9);anchor(28); // only external archived NPU return tensors, never CPU sample/activation.
    start_cpu(10);
    for(unsigned e=10;e<=13;e++)apply(e);
    apply(17);apply(18);   // regenerate latent repetition on the guest from actual LN/softmax.
    for(unsigned e=29;e<=68;e++)apply(e,e==35||e==46);
    const Step& req=trace[69];
    CHECK(req.op==GEMM&&req.a.d[0]==req.c.d[1]&&req.b.d[1]==req.c.d[0],122);
    (void)ptr(req.a);(void)ptr(req.b);(void)ptr(req.c);
    finish_cpu();snapshot(1,69,req.b,req.a.obj,req.c.obj,req.x.obj);
    mark(9000,true);

    diagnostics();    // exact real topk scores and isolated permutation/exponential beside the chain.
    mark(9187,false);
    const V v=trace[187].x;float* x=allocate(v);unsigned n=num(v);
    unsigned next=12+(unsigned)walker_fill(x,n,119,12,912,false,1.f);
    mark(9187,true);
    snapshot(2,187,v,0,0,0,12,next);
    packet(7,69,0,used,0,0,0,nullptr,0,0,offset);
    return 0;
}
