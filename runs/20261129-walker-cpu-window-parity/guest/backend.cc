// Fixed-shape CPU trace backend for the seed119 development window. x86-64/SSE2.
#include <stddef.h>
#include <stdint.h>

static __attribute__((noreturn)) void fail(unsigned ec) {
    __asm__ volatile("syscall" :: "a"(60), "D"((uint64_t)ec) : "rcx", "r11", "memory");
    __builtin_unreachable();
}
#define CHECK(ok, code) do { if (!(ok)) fail(code); } while (0)
static void emit(unsigned fd, const void* data, unsigned n) {
    auto p=(const char*)data;
    while(n) {
        long got;
        __asm__ volatile("syscall":"=a"(got):"0"(1L),"D"((long)fd),"S"(p),"d"((long)n):"rcx","r11","memory");
        CHECK(got>0,83); n-=(unsigned)got; p+=got;
    }
}
static bool sim, host;
static void receive(void* dst,unsigned n) {
    auto p=(char*)dst;
    while(n) {
        long got;
        __asm__ volatile("syscall":"=a"(got):"0"(0L),"D"(0L),"S"(p),"d"((long)n):"rcx","r11","memory");
        CHECK(got>0,110); n-=(unsigned)got; p+=got;
    }
}
static __attribute__((noipa)) void mark(unsigned id,bool end) {
    if(sim) {
        if(end) __asm__ volatile(".byte 0x0f,0x04; .word 0x5b" :: "D"((uint64_t)id),"S"(0UL):"rax","memory");
        else __asm__ volatile(".byte 0x0f,0x04; .word 0x5a" :: "D"((uint64_t)id),"S"(0UL):"rax","memory");
    } else {
        uint32_t lo,hi;
        __asm__ volatile("lfence; rdtsc; lfence":"=a"(lo),"=d"(hi)::"memory");
        uint64_t rec[]={id,end,(uint64_t)hi<<32|lo}; emit(2,rec,sizeof rec);
    }
}

static inline double root(double x) {
    double r;
    __asm__("sqrtsd %1,%0":"=x"(r):"x"(x));
    return r;
}
static inline double xp(double x) {
    if(x < -742.0) return 0;
    CHECK(x <= 700.0,84);
    double k=x*1.4426950408889634074;
    int e=(int)(k+(k<0 ? -0.5 : 0.5));
    double r=x-e*0.6931471805599453094;
    double p=1./40320+r/362880;
    p=1./5040+r*p;p=1./720+r*p;p=1./120+r*p;p=1./24+r*p;p=1./6+r*p;
    p=0.5+r*p;p=1+r*p;p=1+r*p;
    if(e < -1022) {
        union {uint64_t u; double d;} scale={(uint64_t)(e+1075)<<52};
        return p*scale.d*0x1p-52;
    }
    union {uint64_t u; double d;} scale={(uint64_t)(e+1023)<<52};
    return p*scale.d;
}
static inline double lg(double x) {
    CHECK(x>0,85);
    union {double d; uint64_t u;} z={x};
    int e=(int)((z.u>>52)&2047)-1023;
    z.u=(z.u&0xfffffffffffffULL)|0x3ff0000000000000ULL;
    if(z.d>1.4142135623730951) {z.d*=0.5; ++e;}
    double r=(z.d-1)/(z.d+1), q=r*r;
    return e*0.6931471805599453094+2*r*(1+q*(1./3+q*(1./5+q*(1./7+q*(1./9+q*(1./11+q/13))))));
}
static inline double tn(double x) {
    double e=xp(-2*(x<0 ? -x:x));
    double t=(1-e)/(1+e);
    return x<0 ? -t:t;
}
static inline float rng_log(float x) {return (float)lg(x);}
static inline float rng_sqrt(float x) {return (float)root(x);}
static inline float rng_fma(float a,float b,float c) {return (float)((double)a*b+c);}
static inline float rng_sin(float x) {
    const double half_pi=1.57079632679489661923;
    int quadrant=(int)(x/half_pi+0.5);
    double r=x-quadrant*half_pi, q=r*r;
    double s=r*(1+q*(-1./6+q*(1./120+q*(-1./5040+q*(1./362880-q/39916800)))));
    double c=1+q*(-0.5+q*(1./24+q*(-1./720+q*(1./40320-q/3628800))));
    switch(quadrant&3) {case 0:return (float)s;case 1:return (float)c;case 2:return (float)-s;default:return (float)-c;}
}
static inline float rng_cos(float x) {
    const double half_pi=1.57079632679489661923;
    int quadrant=(int)(x/half_pi+0.5);
    double r=x-quadrant*half_pi, q=r*r;
    double s=r*(1+q*(-1./6+q*(1./120+q*(-1./5040+q*(1./362880-q/39916800)))));
    double c=1+q*(-0.5+q*(1./24+q*(-1./720+q*(1./40320-q/3628800))));
    switch(quadrant&3) {case 0:return (float)c;case 1:return (float)-s;case 2:return (float)-c;default:return (float)s;}
}
#include "rng_guest.inc"

static uint32_t bits(float x) { union {float f; uint32_t u;} z={x}; return z.u; }
static uint32_t radix(uint32_t u) {return u ^ (u>>31 ? 0xffffffffu:0x80000000u);}
static void topk64(const float* x,float* values,uint64_t* indices,bool largest=true,bool sorted=true) {
    uint32_t keys[512], skeys[512];
    for(unsigned i=0;i<512;i++) {
        uint32_t u=bits(x[i]), a=u&0x7fffffffu;
        keys[i]=a>0x7f800000u ? 0xffffffffu:radix(u);
        skeys[i]=a==0 ? 0x80000000u:radix(u);
    }
    // Per-bit rank selection; avoids a host partition library and matches its cutoff.
    unsigned pos=largest ? 448:63;
    uint32_t cutoff=0,mask=0;
    for(uint32_t bit=0x80000000u; bit; bit>>=1) {
        unsigned lower=0;
        for(auto key:keys) lower+=(key&(mask|bit))==cutoff;
        if(pos>=lower) {cutoff|=bit;pos-=lower;}
        mask|=bit;
    }
    unsigned n=0;
    for(unsigned i=0;i<512;i++) if(largest ? keys[i]>cutoff:keys[i]<cutoff) indices[n++]=i;
    for(unsigned i=0;i<512 && n<64;i++) if(keys[i]==cutoff) indices[n++]=i;
    CHECK(n==64,86);
    if(sorted) for(unsigned i=1;i<64;i++) {
        uint64_t v=indices[i]; uint32_t key=skeys[v]; unsigned j=i;
        while(j&&(largest ? key>skeys[indices[j-1]]:key<skeys[indices[j-1]])) {indices[j]=indices[j-1];--j;}
        indices[j]=v;
    }
    for(unsigned i=0;i<64;i++) values[i]=x[indices[i]];
}

struct V {unsigned obj,r,d[3],s[3],off;};
struct Init {unsigned obj; const float* data; unsigned n;};
struct Qual {unsigned event,kind,n,before; const float* score; bool largest,sorted;};
enum Op { OBS,BEGIN,RETIRE,BRANCH,VIEW,ALLOC,FILL,COPY,REPEAT,CAT,GEMM,LN,SOFTMAX,SUM,NORM,
          ADD,SUB,MUL,DIV,RSUB,MISH,TANH,POW,RELU,EXP,LOG,NEG,CLAMP,LINSPACE,SIGN,ABS };
struct Step {unsigned e; Op op; V a,b,c,x,y,z; float s,t; const float* mailbox; bool snapshot;};
#include "payload.inc"

alignas(4096) static float arena[ARENA_WORDS];
static unsigned used;
static const float* objects[OBJECTS];
static unsigned sizes[OBJECTS];
static bool readonly_object[OBJECTS];
static unsigned offset;
static unsigned cpu_mark;
static bool reset_branch, monitor_task, plan_task;
static unsigned num(V v) {unsigned n=1;for(unsigned i=0;i<v.r;i++)n*=v.d[i];return n;}
static bool contiguous(V v) {
    unsigned s=1;
    for(unsigned i=v.r;i;i--) {if(v.d[i-1]>1 && v.s[i-1]!=s)return false;s*=v.d[i-1];}
    return true;
}
static const float* ptr(V v) {
    CHECK(v.obj<OBJECTS && objects[v.obj],87);
    unsigned last=v.off;
    for(unsigned i=0;i<v.r;i++) if(v.d[i]) last+=(v.d[i]-1)*v.s[i];
    CHECK(last<sizes[v.obj],88);
    return objects[v.obj]+v.off;
}
static float* allocate(V v) {
    unsigned n=num(v); used=(used+15u)&~15u;
    CHECK(v.obj<OBJECTS && !objects[v.obj] && !v.off && contiguous(v) && used+n<=ARENA_WORDS,89);
    float* p=arena+used; used+=n; objects[v.obj]=p;sizes[v.obj]=n;return p;
}
static float* mutate(V v) {
    const float* p=ptr(v); CHECK(!readonly_object[v.obj],90); return const_cast<float*>(p);
}
static unsigned flat(V v,unsigned i) {
    unsigned at=0;
    for(unsigned k=v.r;k;k--) {const unsigned d=v.d[k-1];at+=(i%d)*v.s[k-1];i/=d;}
    return at;
}
static void copy_view(V dst,V src,float* p,const float* a) {
    CHECK(num(dst)==num(src),91);
    const unsigned n=num(dst);
    if(contiguous(dst)&&contiguous(src)) {for(unsigned i=0;i<n;i++) p[i]=a[i];}
    else for(unsigned i=0;i<n;i++) p[flat(dst,i)]=a[flat(src,i)];
}
static V broadcast(V v,V out) {
    CHECK(v.r<=out.r,92);
    V b=out;
    for(unsigned i=0;i<out.r;i++) {
        int j=(int)i-(int)(out.r-v.r);
        if(j<0) b.s[i]=0;
        else {
            CHECK(v.d[j]==1||v.d[j]==out.d[i],93);
            b.s[i]=v.d[j]==1 ? 0:v.s[j];
        }
    }
    return b;
}
static inline float elem(Op op,float a,float b,float hi) {
    switch(op) {
        case ADD:return a+b; case SUB:return a-b; case MUL:return a*b; case DIV:return a/b;
        case RSUB:return b-a; case TANH:return (float)tn(a); case POW:return a*a;
        case RELU:return a>0?a:0; case EXP:return (float)xp(a); case LOG:return (float)lg(a);
        case NEG:return -a; case CLAMP:return a<b ? b:a>hi ? hi:a;
        case SIGN:return float((a>0)-(a<0)); case ABS:return a<0 ? -a:a;
        default:fail(94);
    }
}
static __attribute__((noipa)) void mish(float* dst,const float* a,unsigned n) {
    // Exact algebraic rewrite of x*tanh(log1p(exp(x))), before rounding.
    for(unsigned i=0;i<n;i++) {
        double q=a[i], t=xp(q), u=t*(t+2.0);
        dst[i]=(float)(q*(u/(u+2.0)));
    }
}
static __attribute__((noipa)) void map(const Step& s) {
    const float* a=ptr(s.a);float* x=allocate(s.x);
    const unsigned n=num(s.x);
    if(s.op==MISH) {CHECK(contiguous(s.a)&&num(s.a)==n,95);mish(x,a,n);return;}
    const bool bi=s.b.obj!=NONE;
    const float* b=bi ? ptr(s.b):nullptr;
    if(contiguous(s.a)&&num(s.a)==n && (!bi || (contiguous(s.b)&&num(s.b)==n))) {
        for(unsigned i=0;i<n;i++) x[i]=elem(s.op,a[i],bi ? b[i]:s.s,s.t);
    } else {
        V va=broadcast(s.a,s.x), vb=bi ? broadcast(s.b,s.x):V{};
        for(unsigned i=0;i<n;i++) x[i]=elem(s.op,a[flat(va,i)],bi ? b[flat(vb,i)]:s.s,s.t);
    }
}
static __attribute__((noipa)) void ln(const Step& s) {
    const float *a=ptr(s.a),*w=ptr(s.b),*b=ptr(s.c);
    float *x=allocate(s.x),*y=allocate(s.y),*z=allocate(s.z);
    CHECK(s.a.r==2&&contiguous(s.a),96);
    const unsigned rows=s.a.d[0], cols=s.a.d[1];
    for(unsigned i=0;i<rows;i++) {
        const float* p=a+i*cols; double sum=0,var=0;
        for(unsigned j=0;j<cols;j++) sum+=p[j];
        double mean=sum/cols;
        for(unsigned j=0;j<cols;j++) {double t=p[j]-mean;var+=t*t;}
        double inv=1/root(var/cols+s.s); y[i]=(float)mean; z[i]=(float)inv;
        for(unsigned j=0;j<cols;j++) x[i*cols+j]=(float)((p[j]-mean)*inv*w[j]+b[j]);
    }
}
static __attribute__((noipa)) void softmax(const Step& s) {
    const float* a=ptr(s.a);float* x=allocate(s.x);
    CHECK(s.a.r&&contiguous(s.a),97);
    const unsigned cols=s.a.d[s.a.r-1],rows=num(s.a)/cols;
    CHECK(cols<=512,98);
    double tmp[512];
    for(unsigned i=0;i<rows;i++,a+=cols,x+=cols) {
        double max=a[0],sum=0;
        for(unsigned j=1;j<cols;j++) if(a[j]>max)max=a[j];
        for(unsigned j=0;j<cols;j++) {tmp[j]=xp(a[j]-max);sum+=tmp[j];}
        double inv=1/sum;
        for(unsigned j=0;j<cols;j++) x[j]=(float)(tmp[j]*inv);
    }
}

// Binary packet kinds: 1 request (with object/shape fields), 2 CPU snapshot, 3 return,
// 4 independent topk values, 5 independent topk indices, 6 independent RNG, 7 completion.
static void packet(unsigned k,unsigned e,unsigned obj,unsigned n,unsigned m,unsigned cols,
                   unsigned extra,const void* data,unsigned bytes,unsigned offset_before=0,unsigned offset_after=0) {
    uint32_t hdr[]={0x574b3139,k,e,obj,n,m,cols,extra,bytes,offset_before,offset_after};
    emit(1,hdr,sizeof hdr); if(bytes)emit(1,data,bytes);
}
static void snapshot(unsigned k,unsigned e,V v,unsigned req_bias=0,unsigned req_weight=0,unsigned req_return=0,
                     unsigned before=0,unsigned after=0) {
    const float* a=ptr(v); const unsigned n=num(v);
    if(e==65 && k==1) {
        CHECK(contiguous(v),99);
        packet(k,e,v.obj,n,req_bias,req_weight,req_return,a,4*n,before,after); return;
    }
    float vals[256]; unsigned count=n<256 ? n:256;
    for(unsigned i=0;i<count;i++) {
        const unsigned at=count>1 ? (unsigned)((uint64_t)i*(n-1)/(count-1)):0;
        vals[i]=a[flat(v,at)];
    }
    packet(k,e,v.obj,n,req_bias,req_weight,req_return,vals,4*count,before,after);
}
static void diagnostics() {
    for(auto q:quals) {
        float values[64]; uint64_t indices[64]; unsigned after=q.before;
        mark(5000+q.event,false);
        if(q.kind==0) topk64(q.score,values,indices,q.largest,q.sorted);
        else if(q.kind==1) {walker_randperm5((int64_t*)indices,119,q.before);after+=12;}
        else if(q.kind==2) after+=walker_fill(values,q.n,119,q.before,912,true,1.0f);
        else fail(100);
        mark(5000+q.event,true);
        if(q.kind==0) {
            packet(4,q.event,0,64,0,0,0,values,4*64);
            packet(5,q.event,0,64,0,0,0,indices,8*64);
        } else if(q.kind==1) packet(6,q.event,0,q.n,0,0,1,indices,8*q.n,q.before,after);
        else packet(6,q.event,0,q.n,0,0,2,values,4*q.n,q.before,after);
    }
}
static void finish_cpu(){mark(cpu_mark,true);}
static void start_cpu(unsigned e){cpu_mark=1000+e;mark(cpu_mark,false);}
static void run_step(const Step& s) {
    const unsigned before=offset;
    switch(s.op) {
    case OBS: CHECK(s.x.obj==63 && num(s.x)==24 && ptr(s.x),101); break;
    case BEGIN: if(!monitor_task) monitor_task=true; else {CHECK(reset_branch&&!plan_task,102);plan_task=true;}break;
    case RETIRE: break; // Source capture lifetime annotation, not a tensor operation.
    case BRANCH: CHECK(monitor_task&&!plan_task,103); reset_branch=true; break;
    case VIEW: (void)ptr(s.a); (void)ptr(s.x);break;
    case ALLOC: (void)allocate(s.x); break;
    case FILL:{float* x=allocate(s.x);for(unsigned i=0;i<num(s.x);i++)x[i]=s.s;break;}
    case COPY:{float* x=s.a.obj==s.x.obj ? mutate(s.x):allocate(s.x);
        V src=s.b.obj==NONE ? s.a:s.b;copy_view(s.x,src,x,ptr(src));break;}
    case REPEAT:{const float* a=ptr(s.a);float* x=allocate(s.x);
        CHECK(s.a.r==2&&s.a.d[0]==1&&contiguous(s.a)&&s.x.d[1]==s.a.d[1],104);
        unsigned cols=s.a.d[1];for(unsigned i=0;i<s.x.d[0];i++)for(unsigned j=0;j<cols;j++)x[i*cols+j]=a[j];break;}
    case CAT:{const float* a=ptr(s.a);const float* b=ptr(s.b);float* x=allocate(s.x);
        CHECK(s.a.r==2&&s.b.r==2&&s.x.r==2&&s.a.d[0]==s.b.d[0]&&s.a.s[1]==1&&s.b.s[1]==1,105);
        for(unsigned i=0;i<s.x.d[0];i++) {
            for(unsigned j=0;j<s.a.d[1];j++)x[j]=a[i*s.a.s[0]+j];
            for(unsigned j=0;j<s.b.d[1];j++)x[s.a.d[1]+j]=b[i*s.b.s[0]+j];
            x+=s.x.d[1];
        }break;}
    case GEMM:{
        CHECK(s.a.r==1&&s.b.r==2&&s.c.r==2&&s.a.d[0]==s.c.d[1]&&s.b.d[1]==s.c.d[0],106);
        (void)ptr(s.a);(void)ptr(s.b);(void)ptr(s.c);
        finish_cpu();
        snapshot(1,s.e,s.b,s.a.obj,s.c.obj,s.x.obj);
        if(host&&!s.mailbox) {
            CHECK(contiguous(s.b),111);
            unsigned n=num(s.b);
            packet(8,s.e,s.b.obj,n,s.a.obj,s.c.obj,s.x.obj,ptr(s.b),4*n);
        }
        mark(2000+s.e,false);
        float* x=allocate(s.x); unsigned n=num(s.x);
        CHECK(n==s.b.d[0]*s.c.d[1],107);
        if(s.mailbox) for(unsigned i=0;i<n;i++)x[i]=s.mailbox[i];
        else {
            uint32_t header[2];receive(header,sizeof header);
            CHECK(header[0]==s.e&&header[1]==n,112);
            receive(x,4*n);
        }
        mark(2000+s.e,true);
        snapshot(3,s.e,s.x);
        if(s.e!=LAST_EVENT) start_cpu(s.e+1);
        return;}
    case LN:ln(s);break;
    case SOFTMAX:softmax(s);break;
    case SUM:{const float* a=ptr(s.a);float* x=allocate(s.x);
        unsigned cols=s.a.d[s.a.r-1],rows=num(s.a)/cols;
        CHECK(s.a.r&&contiguous(s.a)&&rows==num(s.x),108);
        for(unsigned i=0;i<rows;i++) {float v=0; for(unsigned j=0;j<cols;j++)v+=a[i*cols+j];x[i]=v;}break;}
    case NORM:{float* x=allocate(s.x);
        CHECK(s.a.obj==NONE||num(s.a)==num(s.x),109);
        if(s.a.obj!=NONE)(void)ptr(s.a);
        offset+=(unsigned)walker_fill(x,num(s.x),119,offset,912,false,1.0f);break;}
    case LINSPACE:{float* x=allocate(s.x);unsigned n=num(s.x);
        float delta=(s.t-s.s)/(n-1);
        for(unsigned i=0;i<n;i++) x[i]=i<n/2 ? s.s+i*delta:s.t-(n-1-i)*delta;
        break;}
    default:map(s);break;
    }
    if(s.snapshot) {
        // Suspend CPU accounting for observability; timeline continues in the same O3 process.
        finish_cpu();snapshot(2,s.e,s.x,0,0,0,before,offset);start_cpu(s.e+1);
    }
}
extern "C" int run_pilot(long argc,char** argv) {
    CHECK(argc==2&&(argv[1][0]=='g'||argv[1][0]=='n'||argv[1][0]=='h'),80);
    sim=argv[1][0]=='g';host=argv[1][0]=='h';
    for(auto init:initial) {objects[init.obj]=init.data;sizes[init.obj]=init.n;readonly_object[init.obj]=true;}
    diagnostics();
    mark(0,false);start_cpu(0);
    for(const Step& s:trace) run_step(s);
    mark(0,true);
    packet(7,LAST_EVENT,0,used,0,0,0,nullptr,0,0,offset);
    return 0;
}
