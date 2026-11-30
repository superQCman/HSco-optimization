#include <cstdint>
#include <memory>
#include <utility>
#include <vector>
#include <zlib.h>
#include "arch/x86/pcstate.hh"
#include "cpu/simple/base.hh"
#include "cpu/simple_thread.hh"
#include "cpu/static_inst.hh"
#include "mem/page_table.hh"
#include "sim/process.hh"
#include "sim/probe/mem.hh"
#include "sim/probe/probe.hh"
#include "sim/sim_object.hh"

namespace {
using namespace gem5;
using Commit=std::pair<SimpleThread*, const StaticInstPtr>;
struct State { gzFile out; unsigned maximum,ordinal=0,packets=0; bool ok=true; };
class DataRequest : public ProbeListenerArgBase<probing::PacketInfo> {
    State &s;
  public:
    DataRequest(ProbeManager* m,State& state):ProbeListenerArgBase(m,"PktRequest"),s(state) {}
    void notify(const probing::PacketInfo& p) override {
        bool read=p.cmd.isRead(),write=p.cmd.isWrite();
        if (++s.packets>s.maximum || (!read && !write) ||
            gzprintf(s.out,"D %u %llu %llu %u %d %d\n",s.ordinal,(unsigned long long)p.pc,
                     (unsigned long long)p.addr,p.size,int(read),int(write))<=0) s.ok=false;
    }
};
class Instruction : public ProbeListenerArgBase<Commit> {
    State &s;
  public:
    Instruction(ProbeManager* m,State& state):ProbeListenerArgBase(m,"Commit"),s(state) {}
    void notify(const Commit& a) override {
        const auto& inst=a.second;
        const auto& pc=a.first->pcState().as<X86ISA::PCState>();
        unsigned flags=inst->isNonSpeculative() | (inst->isSerializeBefore()<<1) |
            (inst->isSerializeAfter()<<2) | (inst->isReadBarrier()<<3) |
            (inst->isWriteBarrier()<<4) | (inst->isSquashAfter()<<5);
        if (gzprintf(s.out,"U %u %llu %u %u %u\n",s.ordinal++,(unsigned long long)pc.instAddr(),
                     unsigned(pc.microPC()),unsigned(pc.size()),flags)<=0) s.ok=false;
    }
};
struct Observer {
    State state;BaseSimpleCPU* cpu;DataRequest data;Instruction inst;
    Observer(gzFile file, unsigned max,BaseSimpleCPU* c,SimObject* m):
        state{file,max},cpu(c),data(m->getProbeManager(),state),inst(c->getProbeManager(),state) {}
};
}
extern "C" void* access_start(const char* cpu,const char* monitor,const char* dest,unsigned cap) {
    auto* c=dynamic_cast<gem5::BaseSimpleCPU*>(gem5::SimObject::find(cpu));
    auto* m=gem5::SimObject::find(monitor);
    if (!c || !m || !cap) return nullptr;
    auto file=gzopen(dest,"wb5");
    return file ? new Observer(file,cap,c,m) : nullptr;
}
extern "C" int access_end(void *handle) {
    auto* obs=static_cast<Observer*>(handle);if(!obs) return -1;
    auto& s=obs->state;
    std::vector<std::pair<gem5::Addr,gem5::Addr>> pages;
    obs->cpu->getContext(0)->getProcessPtr()->pTable->getMappings(&pages);
    for (auto [v,p]:pages) {
        if(gzprintf(s.out,"P %llu %llu\n",(unsigned long long)v,(unsigned long long)p)<=0) s.ok=false;
    }
    bool ok=gzclose(s.out)==Z_OK && s.ok;int count=s.packets;delete obs;
    return ok ? count : -1;
}

