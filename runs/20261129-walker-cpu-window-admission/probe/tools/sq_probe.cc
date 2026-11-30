#include <cstdint>
#include <memory>
#include <unordered_map>
#include <zlib.h>

#include "cpu/o3/cpu.hh"
#include "cpu/o3/dyn_inst.hh"
#include "mem/cache/cache_probe_arg.hh"
#include "sim/cur_tick.hh"
#include "sim/eventq.hh"
#include "sim/probe/probe.hh"
#include "sim/sim_object.hh"

namespace {
using namespace gem5;
using o3::CPU;
using o3::DynInstPtr;

struct Access : CPU {
    static auto iewPtr() { return &Access::iew; }
    static auto robPtr() { return &Access::rob; }
};

struct Row {
    uint64_t tick, seq, address, request;
    uint32_t bytes;
    uint16_t sq;
    uint8_t aux;
    char kind;
};
static_assert(sizeof(Row)==40);

struct Trace {
    CPU &cpu;
    gzFile fp;
    uint64_t count=0, maximum, next_request=1;
    bool invalid=false;
    std::unordered_map<const Request*,uint64_t> waiting;

    auto &lsq() { return (cpu.*Access::iewPtr()).ldstQueue; }
    auto &rob() { return cpu.*Access::robPtr(); }

    void log(char kind, uint64_t seq=0, uint64_t address=0,
             uint64_t req=0, uint32_t bytes=0, uint8_t aux=0) {
        if (invalid) return;
        const int sq=lsq().numStores(0);
        if (sq<0 || sq>255 || count>=maximum) { invalid=true; return; }
        Row event{curTick(),seq,address,req,bytes,uint16_t(sq),aux,kind};
        if (gzwrite(fp,&event,sizeof(event))!=sizeof(event)) invalid=true;
        ++count;
    }
};

class Inst : public ProbeListenerArgBase<DynInstPtr> {
    Trace &t;
    char kind;
  public:
    Inst(ProbeManager *p,const char *name,Trace &t,char kind)
      : ProbeListenerArgBase(p,name),t(t),kind(kind) {}
    void notify(const DynInstPtr &inst) override {
        if (inst->threadNumber!=0) { t.invalid=true; return; }
        if (kind=='C' || inst->isStore())
            t.log(kind=='C' && !inst->isStore() ? 'R' : kind,
                  inst->seqNum, inst->pcState().instAddr(), 0,
                  inst->pcState().microPC(), uint8_t(inst->isSquashed()));
    }
};

class Cache : public ProbeListenerArgBase<CacheAccessProbeArg> {
    Trace &t;
    char kind;
  public:
    Cache(ProbeManager *p,const char *name,Trace &t,char kind)
      : ProbeListenerArgBase(p,name),t(t),kind(kind) {}
    void notify(const CacheAccessProbeArg &arg) override {
        auto pkt=arg.pkt;
        if (!pkt->isWrite() || !pkt->isRequest() || !pkt->needsResponse()) return;
        auto *r=dynamic_cast<o3::LSQ::LSQRequest *>(pkt->senderState);
        if (!r || !r->instruction()->isStore()) return;
        const auto *key=pkt->req.get();
        auto pos=t.waiting.try_emplace(key,t.next_request);
        if (!pos.second) { t.invalid=true; return; }
        ++t.next_request;
        const auto &inst=r->instruction();
        t.log(kind,inst->seqNum,pkt->getAddr(),pos.first->second,pkt->getSize(),
              uint8_t(inst->isSquashed()));
    }
};

using Response=std::pair<DynInstPtr,PacketPtr>;
class Ack : public ProbeListenerArgBase<Response> {
    Trace &t;
  public:
    Ack(ProbeManager *p,Trace &t):ProbeListenerArgBase(p,"DataAccessComplete"),t(t) {}
    void notify(const Response &arg) override {
        const auto &inst=arg.first;
        auto pkt=arg.second;
        if (!inst->isStore() || !pkt->isWrite() || !pkt->isResponse()) return;
        auto found=t.waiting.find(pkt->req.get());
        uint64_t req=0;
        if (found!=t.waiting.end()) {
            req=found->second;
            t.waiting.erase(found);
        }
        t.log('A',inst->seqNum,pkt->getAddr(),req,pkt->getSize(),uint8_t(inst->isSquashed()));
    }
};

class Sample : public Event {
    Trace &t;
  public:
    explicit Sample(Trace &t):Event(CPU_Tick_Pri+1),t(t) {}
    void snapshot(char tag) {
        const int eligible=t.lsq().numStoresToWB(0);
        if (eligible<0 || eligible>255) { t.invalid=true; return; }
        const auto entries=t.rob().getThreadEntries(0);
        uint64_t seq=0, pc=0, flags=t.lsq().cacheBlocked() ? 2 : 0;
        if (entries) {
            const auto &head=t.rob().readHeadInst(0);
            seq=head->seqNum;
            pc=head->pcState().instAddr();
            if (head->readyToCommit()) flags|=1;
            if (head->isSquashed()) flags|=4;
            if (head->isLoad()) flags|=8;
            if (head->isStore()) flags|=16;
        }
        t.log(tag,seq,pc,flags,entries,uint8_t(eligible));
    }
    void process() override {
        snapshot('Q');
        if (!t.invalid) t.cpu.schedule(*this,curTick()+t.cpu.clockPeriod());
    }
    const char *description() const override { return "O3 store queue observation"; }
};

struct Observer {
    Trace trace;
    Inst rename,dispatch,commit;
    Cache hit,miss;
    Ack ack;
    Sample sample;
    Observer(CPU &cpu,SimObject &cache,gzFile fp,uint64_t max)
        : trace{cpu,fp,0,max}, rename(cpu.getProbeManager(),"Rename",trace,'N'),
          dispatch(cpu.getProbeManager(),"Dispatch",trace,'I'),
          commit(cpu.getProbeManager(),"Commit",trace,'C'),
          hit(cache.getProbeManager(),"Hit",trace,'H'),
          miss(cache.getProbeManager(),"Miss",trace,'M'),
          ack(cpu.getProbeManager(),trace), sample(trace) {}
};
}

extern "C" void *attach_sq(const char *cpu_name,const char *cache_name,const char *file,uint64_t maximum) {
    auto *cpu=dynamic_cast<CPU*>(SimObject::find(cpu_name));
    auto *cache=SimObject::find(cache_name);
    if (!cpu || !cache || cpu->thread.size()!=1 || maximum==0) return nullptr;
    auto fp=gzopen(file,"wb3");
    if (!fp) return nullptr;
    return new Observer(*cpu,*cache,fp,maximum);
}
extern "C" void sample_sq(void *handle,bool active) {
    auto &obs=*static_cast<Observer*>(handle);
    if (active) {
        obs.sample.snapshot('B');
        obs.trace.cpu.schedule(obs.sample,curTick()+obs.trace.cpu.clockPeriod());
    } else if (obs.sample.scheduled()) obs.trace.cpu.deschedule(obs.sample);
}
extern "C" int64_t finish_sq(void *handle) {
    std::unique_ptr<Observer> obs(static_cast<Observer*>(handle));
    if (obs->sample.scheduled()) obs->trace.cpu.deschedule(obs->sample);
    int status=gzclose(obs->trace.fp);
    return obs->trace.invalid || status!=Z_OK ? -1 : int64_t(obs->trace.count);
}

