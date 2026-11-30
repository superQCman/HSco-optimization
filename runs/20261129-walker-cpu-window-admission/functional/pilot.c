/* Contiguous seed-119 scalar x86-64/SSE2 development prefix; no ATen or glibc in guest. */
#include <stddef.h>
#include <stdint.h>
#include "payload.h"

struct View { const float *p; unsigned obj, rank, d[3], s[3], off; };
struct Req { struct View bias, x, w; unsigned output, n, m; };
static struct Req req[5];
static struct View out[35][3];
static unsigned nout[35];
static _Alignas(4096) float arena[100000];
static unsigned next;
static int sim;
static uint64_t stamps[13][2];
static volatile unsigned controller_step;
static const float *volatile previous_latent;
static unsigned branch, monitor_reset;

static __attribute__((noreturn)) void fail(unsigned code) {
    __asm__ volatile("syscall" :: "a"(60), "D"((uint64_t)code) : "rcx", "r11", "memory");
    __builtin_unreachable();
}
static void emit(int fd, const void *buf, size_t n) {
    const char *p = buf;
    while (n) {
        long got;
        __asm__ volatile("syscall" : "=a"(got) : "0"(1L), "D"((long)fd), "S"(p), "d"(n)
                         : "rcx", "r11", "memory");
        if (got <= 0) fail(83);
        p += got;
        n -= (size_t)got;
    }
}
static __attribute__((noipa)) void mark(unsigned id, unsigned end) {
    if (sim) {
        if (end)
            __asm__ volatile(".byte 0x0f,0x04; .word 0x5b" :: "D"((uint64_t)id), "S"(0UL) : "rax", "memory");
        else
            __asm__ volatile(".byte 0x0f,0x04; .word 0x5a" :: "D"((uint64_t)id), "S"(0UL) : "rax", "memory");
    } else {
        uint32_t lo, hi;
        __asm__ volatile("lfence; rdtsc; lfence" : "=a"(lo), "=d"(hi) :: "memory");
        stamps[id][end] = ((uint64_t)hi << 32) | lo;
    }
}
static struct View scalar(const float *p, unsigned obj) {
    return (struct View){.p=p,.obj=obj};
}
static struct View v1(const float *p, unsigned obj, unsigned n) {
    return (struct View){.p=p,.obj=obj,.rank=1,.d={n},.s={1}};
}
static struct View v2(const float *p, unsigned obj, unsigned n, unsigned m) {
    return (struct View){.p=p,.obj=obj,.rank=2,.d={n,m},.s={m,1}};
}
static struct View v3(const float *p, unsigned obj, unsigned n, unsigned m, unsigned k) {
    return (struct View){.p=p,.obj=obj,.rank=3,.d={n,m,k},.s={m*k,k,1}};
}
static float *alloc(unsigned n) {
    unsigned start = (next+15u) & ~15u;
    if (start+n > sizeof(arena)/sizeof(arena[0])) fail(81);
    next = start+n;
    return arena+start;
}
static void save(unsigned event, struct View v) {
    if (nout[event]>=3) fail(82);
    out[event][nout[event]++] = v;
}
static struct View transpose(struct View v) {
    unsigned d=v.d[0], s=v.s[0];
    v.d[0]=v.d[1]; v.d[1]=d;
    v.s[0]=v.s[1]; v.s[1]=s;
    return v;
}
static __attribute__((noipa)) void copy(float *d, const float *s, unsigned n) {
    for (unsigned i=0; i<n; ++i) d[i] = s[i];
}
static __attribute__((noipa)) void dispatch(unsigned idx, struct View bias, struct View x, struct View w, unsigned output) {
    if (bias.rank!=1 || x.rank!=2 || w.rank!=2 || w.d[0]!=x.d[1] || bias.d[0]!=w.d[1]) fail(86);
    req[idx] = (struct Req){bias,x,w,output,x.d[0],w.d[1]};
}
static __attribute__((noipa)) struct View receive(unsigned idx, const float *mailbox, unsigned count) {
    const struct Req *r=&req[idx];
    if (r->n*r->m!=count) fail(87);
    float *p=alloc(count);
    // External payload, exposed only in this mapping/visibility phase. No physical wait model.
    copy(p,mailbox,count);
    return v2(p,r->output,r->n,r->m);
}

static inline double root(double f) {
    double result;
    __asm__("sqrtsd %1,%0" : "=x"(result) : "x"(f));
    return result;
}
static __attribute__((noipa)) double exp_small(double x) {
    // Range reduction then degree-13 Taylor on [-ln(2)/2,ln(2)/2]. Domain bounded for this pilot.
    if (x < -64.0 || x > 64.0) fail(88);
    double k=x*1.4426950408889634074;
    int n=(int)(k + (k<0.0 ? -0.5 : 0.5));
    double r=x-n*0.6931471805599453094;
    double p=1.0;
    for (int j=13; j>0; --j) p=1.0+r*p/(double)j;
    union { uint64_t u; double f; } power={.u=(uint64_t)(n+1023)<<52};
    return p*power.f;
}
static __attribute__((noipa)) double log_one_plus(double y) {
    // Use atanh series with exponent range reduction to avoid a libc/libm ISA dependency.
    union { uint64_t u; double f; } m={.f=1.0+y};
    int n=(int)(m.u>>52)-1023;
    m.u=(m.u & 0x000fffffffffffffULL) | 0x3ff0000000000000ULL;
    double r=(m.f-1.0)/(m.f+1.0), rr=r*r, p=0.0;
    for (int j=25; j>=1; j-=2) p=1.0/(double)j+rr*p;
    return n*0.6931471805599453094 + 2.0*r*p;
}
static double tanh_small(double x) {
    double u=exp_small(-2.0*(x<0.0 ? -x : x));
    double f=(1.0-u)/(1.0+u);
    return x<0.0 ? -f : f;
}
static __attribute__((noipa)) struct View ln(unsigned event, struct View x, const float *w, const float *b, unsigned obj) {
    const unsigned rows=x.d[0], cols=x.d[1];
    float *p=alloc(rows*cols), *means=alloc(rows), *inv=alloc(rows);
    for (unsigned i=0; i<rows; ++i) {
        const float *q=x.p+i*cols;
        double sum=0.0, v=0.0;
        for (unsigned j=0; j<cols; ++j) sum+=q[j];
        double mean=sum/(double)cols;
        for (unsigned j=0; j<cols; ++j) { double d=q[j]-mean; v+=d*d; }
        double a=1.0/root(v/(double)cols+0.00001);
        means[i]=(float)mean; inv[i]=(float)a;
        for (unsigned j=0; j<cols; ++j) p[i*cols+j]=(float)((q[j]-mean)*a*w[j]+b[j]);
    }
    struct View v=v2(p,obj,rows,cols);
    save(event,v); save(event,v2(means,obj+1,rows,1)); save(event,v2(inv,obj+2,rows,1));
    return v;
}
static __attribute__((noipa)) struct View mish(struct View x, unsigned obj) {
    unsigned n=x.d[0]*x.d[1];
    float *p=alloc(n);
    for (unsigned i=0; i<n; ++i) {
        double q=x.p[i];
        p[i]=(float)(q*tanh_small(log_one_plus(exp_small(q))));
    }
    return v2(p,obj,x.d[0],x.d[1]);
}
static __attribute__((noipa)) struct View softmax(struct View x, unsigned obj) {
    float *p=alloc(x.d[0]*x.d[1]*x.d[2]);
    for (unsigned i=0; i<x.d[0]*x.d[1]; ++i) {
        const float *q=x.p+i*x.d[2];
        double max=q[0], sum=0.0, tmp[8];
        if (x.d[2]!=8) fail(89);
        for (unsigned j=1; j<x.d[2]; ++j) if (q[j]>max) max=q[j];
        for (unsigned j=0; j<x.d[2]; ++j) { tmp[j]=exp_small(q[j]-max); sum+=tmp[j]; }
        for (unsigned j=0; j<x.d[2]; ++j) p[i*x.d[2]+j]=(float)(tmp[j]/sum);
    }
    return v3(p,obj,x.d[0],x.d[1],x.d[2]);
}
static __attribute__((noipa)) struct View transform(struct View x, unsigned obj, unsigned kind, float constant) {
    const unsigned rows=x.d[0], cols=x.d[1];
    float *p=alloc(rows*cols);
    for (unsigned i=0;i<rows;++i) for (unsigned j=0;j<cols;++j) {
        float val=x.p[x.off+i*x.s[0]+j*x.s[1]];
        if (kind==0) val=(float)tanh_small(val);
        else if (kind==1) val=val+constant;
        else val=val*constant;
        p[i*cols+j]=val;
    }
    return v2(p,obj,rows,cols);
}
static void emit_view(unsigned fd, unsigned event, unsigned idx, struct View v, int values) {
    uint32_t n=1;
    for (unsigned i=0;i<v.rank;++i) n*=v.d[i];
    uint32_t h[]={event,idx,v.obj,v.rank,v.d[0],v.d[1],v.d[2],v.s[0],v.s[1],v.s[2],v.off,values ? n : 0};
    emit((int)fd,h,sizeof(h));
    if (!values) return;
    if (v.rank<2 || v.s[0]==n/v.d[0]) emit((int)fd,v.p+v.off,4UL*n);
    else for (unsigned i=0;i<v.d[0];++i) emit((int)fd,v.p+v.off+i*v.s[0],4UL*v.d[1]);
}

int run_pilot(long argc, char **argv) {
    if (argc!=2 || (argv[1][0]!='g' && argv[1][0]!='n')) return 80;
    sim=argv[1][0]=='g';
    struct View x, w, y, main, logstd;
    float *p;
    mark(0,0);
    mark(1,0);
    save(0,v1(payload_obs,63,24));
    p=alloc(24); copy(p,payload_obs,24); save(1,v1(p,64,24));
    x=v2(p,64,1,24); save(2,x);
    w=transpose(v2(weight_5,0,256,24)); save(4,w);
    dispatch(0,v1(bias_5,1,256),x,w,65);
    mark(1,1);
    mark(2,0); x=receive(0,ret_5,256); save(5,x); mark(2,1);
    mark(3,0);
    x=ln(6,x,ln_w_6,ln_b_6,66);
    x=mish(x,69); save(7,x);
    w=transpose(v2(weight_9,4,512,256)); save(8,w);
    dispatch(1,v1(bias_9,5,512),x,w,70);
    mark(3,1);
    mark(4,0); x=receive(1,ret_9,512); save(9,x); mark(4,1);
    mark(5,0);
    x=ln(10,x,ln_w_10,ln_b_10,71);
    x=v3(x.p,x.obj,1,64,8); save(11,x);
    x=softmax(x,74); save(12,x);
    x=v2(x.p,x.obj,1,512); save(13,x);
    monitor_reset=previous_latent==NULL;
    branch=controller_step==0;
    if (!monitor_reset || !branch) return 84;  // Non-reset monitor/branch is not admitted.
    save(17,v3(alloc(3u*24u*6u),75,3,24,6));
    p=alloc(24u*512u);
    for (unsigned i=0;i<24;++i) copy(p+i*512u,x.p,512);
    x=v2(p,76,24,512); save(18,x);
    w=transpose(v2(weight_20,30,512,512)); save(19,w);
    dispatch(2,v1(bias_20,31,512),x,w,77);
    mark(5,1);
    mark(6,0); x=receive(2,ret_20,24u*512u); save(20,x); mark(6,1);
    mark(7,0);
    x=ln(21,x,ln_w_21,ln_b_21,78);
    x=mish(x,81); save(22,x);
    w=transpose(v2(weight_24,34,512,512)); save(23,w);
    dispatch(3,v1(bias_24,35,512),x,w,82);
    mark(7,1);
    mark(8,0); x=receive(3,ret_24,24u*512u); save(24,x); mark(8,1);
    mark(9,0);
    x=ln(25,x,ln_w_25,ln_b_25,83);
    x=mish(x,86); save(26,x);
    w=transpose(v2(weight_28,38,12,512)); save(27,w);
    dispatch(4,v1(bias_28,39,12),x,w,87);
    mark(9,1);
    mark(10,0); x=receive(4,ret_28,24u*12u); save(28,x); mark(10,1);
    mark(11,0);
    main=x; logstd=x; main.d[1]=logstd.d[1]=6; logstd.off=6;
    save(29,main); save(29,logstd);
    p=alloc(1); *p=scale_30[0]*0.5f; save(30,scalar(p,88));
    y=transform(logstd,89,0,0); save(31,y);
    y=transform(y,90,1,1); save(32,y);
    y=transform(y,91,2,*p); save(33,y);
    y=transform(y,92,1,bias_34[0]); save(34,y);
    mark(11,1);
    mark(0,1);
    mark(12,0); mark(12,1); // Marker-only control deliberately outside outer window, not a warm-up.
    uint32_t head[]={119,branch,monitor_reset,next};
    emit(1,head,sizeof(head));
    for (unsigned i=0;i<5;++i) {
        const struct Req *r=&req[i];
        uint32_t item[]={r->bias.obj,r->x.obj,r->w.obj,r->output,r->n,r->m,r->x.d[1]};
        emit(1,item,sizeof(item));
    }
    for (unsigned i=0;i<35;++i) for (unsigned j=0;j<nout[i];++j) {
        int values=i!=4 && i!=8 && i!=17 && i!=19 && i!=23 && i!=27;
        emit_view(1,i,j,out[i][j],values);
    }
    if (!sim) emit(2,stamps,sizeof(stamps));
    return 0;
}
