#include <memory>

#include "sq_stream.hh"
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

struct Feed {
    CPU &cpu;
    sqprobe::Stream stream;
    Feed(CPU &cpu, unsigned q, unsigned width, uint64_t p1, uint64_t row,
         uint64_t p2, const char *file, uint64_t cap)
        : cpu(cpu), stream(q, width, curTick(), cpu.clockPeriod(), p1, row, p2, file, cap) {}
    auto &lsq() { return (cpu.*Access::iewPtr()).ldstQueue; }
    auto &rob() { return cpu.*Access::robPtr(); }
    void add(char kind, uint64_t seq, uint64_t addr, uint64_t reqOrFlags,
             uint32_t bytesOrRob, uint8_t aux, uint64_t key = 0, int free = -1) {
        int sq = lsq().numStores(0);
        if (sq < 0 || sq > int(stream.counts.q)) { ++stream.counts.errors; sq = 0; }
        stream.add({curTick(), seq, addr, reqOrFlags, bytesOrRob, uint16_t(sq), aux, kind}, key, free);
    }
};

class Inst : public ProbeListenerArgBase<DynInstPtr> {
    Feed &t;
    char kind;
  public:
    Inst(ProbeManager *p, const char *name, Feed &t, char kind)
      : ProbeListenerArgBase(p, name), t(t), kind(kind) {}
    void notify(const DynInstPtr &inst) override {
        if (inst->threadNumber != 0) { ++t.stream.counts.errors; return; }
        if (kind == 'C' || kind == 'S' || inst->isStore())
            t.add(kind == 'C' && !inst->isStore() ? 'R' : kind,
                  inst->seqNum, inst->pcState().instAddr(), 0,
                  inst->pcState().microPC(), uint8_t(inst->isSquashed()));
    }
};

class Cache : public ProbeListenerArgBase<CacheAccessProbeArg> {
    Feed &t;
    char kind;
  public:
    Cache(ProbeManager *p, const char *name, Feed &t, char kind)
      : ProbeListenerArgBase(p, name), t(t), kind(kind) {}
    void notify(const CacheAccessProbeArg &arg) override {
        auto pkt = arg.pkt;
        if (!pkt->isWrite() || !pkt->isRequest() || !pkt->needsResponse()) return;
        auto *r = dynamic_cast<o3::LSQ::LSQRequest *>(pkt->senderState);
        if (!r || !r->instruction()->isStore()) return;
        const auto &inst = r->instruction();
        t.add(kind, inst->seqNum, pkt->getAddr(), 0, pkt->getSize(),
              uint8_t(inst->isSquashed()), reinterpret_cast<uintptr_t>(pkt->req.get()));
    }
};

using Response = std::pair<DynInstPtr, PacketPtr>;
class Ack : public ProbeListenerArgBase<Response> {
    Feed &t;
  public:
    Ack(ProbeManager *p, Feed &t): ProbeListenerArgBase(p, "DataAccessComplete"), t(t) {}
    void notify(const Response &arg) override {
        const auto &inst = arg.first;
        auto pkt = arg.second;
        if (!inst->isStore() || !pkt->isWrite() || !pkt->isResponse()) return;
        t.add('A', inst->seqNum, pkt->getAddr(), 0, pkt->getSize(),
              uint8_t(inst->isSquashed()), reinterpret_cast<uintptr_t>(pkt->req.get()));
    }
};

class Sample : public Event {
    Feed &t;
  public:
    explicit Sample(Feed &t): Event(CPU_Tick_Pri + 1), t(t) {}
    void snapshot(char tag) {
        int eligible = t.lsq().numStoresToWB(0);
        if (eligible < 0 || eligible > 255) { ++t.stream.counts.errors; eligible = 0; }
        auto entries = t.rob().getThreadEntries(0);
        uint64_t seq = 0, pc = 0, flags = t.lsq().cacheBlocked() ? 2 : 0;
        if (entries) {
            const auto &head = t.rob().readHeadInst(0);
            seq = head->seqNum;
            pc = head->pcState().instAddr();
            if (head->readyToCommit()) flags |= 1;
            if (head->isSquashed()) flags |= 4;
            if (head->isLoad()) flags |= 8;
            if (head->isStore()) flags |= 16;
        }
        t.add(tag, seq, pc, flags, entries, uint8_t(eligible), 0, t.lsq().numFreeStoreEntries(0));
    }
    void scheduleNext() { t.cpu.schedule(*this, curTick() + t.cpu.clockPeriod()); }
    void stop() { if (scheduled()) t.cpu.deschedule(*this); }
    void process() override { snapshot('Q'); scheduleNext(); }
    const char *description() const override { return "O3 streaming SQ observation"; }
};

struct Listeners {
    Inst rename, dispatch, commit, stall;
    Cache hit, miss;
    Ack ack;
    Listeners(CPU &cpu, SimObject &cache, Feed &t)
        : rename(cpu.getProbeManager(), "Rename", t, 'N'),
          dispatch(cpu.getProbeManager(), "Dispatch", t, 'I'),
          commit(cpu.getProbeManager(), "Commit", t, 'C'),
          stall(cpu.getProbeManager(), "CommitStall", t, 'S'),
          hit(cache.getProbeManager(), "Hit", t, 'H'),
          miss(cache.getProbeManager(), "Miss", t, 'M'),
          ack(cpu.getProbeManager(), t) {}
};

struct Observer {
    Feed feed;
    Sample sample;
    std::unique_ptr<Listeners> listeners;
    Observer(CPU &cpu, SimObject &cache, unsigned q, unsigned width, uint64_t p1, uint64_t row,
             uint64_t p2, const char *file, uint64_t cap)
        : feed(cpu, q, width, p1, row, p2, file, cap), sample(feed),
          listeners(new Listeners(cpu, cache, feed)) {
        sample.snapshot('B');
        sample.scheduleNext();
    }
    void stop() { sample.stop(); listeners.reset(); }
    ~Observer() { stop(); }
};
}

extern "C" void *sq_start(const char *cpuName, const char *cacheName, unsigned q, unsigned width,
                            uint64_t p1, uint64_t row, uint64_t p2, const char *trace, uint64_t cap) {
    auto *cpu = dynamic_cast<CPU *>(SimObject::find(cpuName));
    auto *cache = SimObject::find(cacheName);
    if (!cpu || !cache || cpu->thread.size() != 1 || !q || q >= sqprobe::Counts::levels ||
        !width || width >= sqprobe::Counts::levels) return nullptr;
    return new Observer(*cpu, *cache, q, width, p1, row, p2, trace, cap);
}

extern "C" bool sq_stop(void *handle, const char *aggregate) {
    auto &o = *static_cast<Observer *>(handle);
    o.stop();
    return o.feed.stream.counts.save(aggregate, curTick());
}

extern "C" int sq_close(void *handle, uint64_t *records) {
    std::unique_ptr<Observer> o(static_cast<Observer *>(handle));
    auto &trace = o->feed.stream.trace;
    trace.close();
    *records = trace.records;
    return trace.status;
}
