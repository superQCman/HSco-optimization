#include <algorithm>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <vector>

#include "base/base.h"
#include "dram/dram.h"
#include "dram_controller/plugin.h"
#include "frontend/frontend.h"
#include "memory_system/memory_system.h"

using namespace Ramulator;

namespace {
struct Descriptor {
    unsigned tile=0;
    bool store=false;
    int64_t bytes=0, base=0, ready=0;
    int64_t lines=0, submitted=0, completed=0, failed=0;
    int64_t first=-1, last=-1, end=-1;
    int64_t activations=0, precharges=0;
    bool done(int64_t now) const { return completed==lines && end<=now; }
};

struct Clock {
    int64_t cycle=0;
    std::vector<Descriptor> work;
};
Clock *active=nullptr;
}

namespace Ramulator {
class JointSourceCommandProbe final : public IControllerPlugin, public Implementation {
    RAMULATOR_REGISTER_IMPLEMENTATION(IControllerPlugin, JointSourceCommandProbe,
                                       "JointSourceCommandProbe","Read-only DDR write and activation observer.")
    int act=-1, pre=-1, write_tail=0;
  public:
    void init() override {}
    void setup(IFrontEnd*,IMemorySystem *memory) override {
        auto *dram=memory->get_ifce<IDRAM>();
        act=dram->m_commands("ACT");
        pre=dram->m_commands("PRE");
        write_tail=dram->m_timing_vals("nCWL")+dram->m_timing_vals("nBL");
    }
    void update(bool found,ReqBuffer::iterator& req) override {
        if (!found || active==nullptr ||
            (req->type_id!=Request::Type::Read && req->type_id!=Request::Type::Write)) return;
        for (auto &d:active->work) {
            if (req->addr<d.base || req->addr>=d.base+d.lines*64) continue;
            d.activations+=req->command==act;
            d.precharges+=req->command==pre;
            if (d.store && req->command==req->final_command) {
                ++d.completed;
                d.end=std::max(d.end,active->cycle+write_tail);
            }
            return;
        }
        throw std::runtime_error("unmapped ordinary request");
    }
};
}

namespace {
void advance(Clock &state, IFrontEnd *front, IMemorySystem *memory, bool serial) {
    for (auto &d:state.work) {
        if (d.done(state.cycle)) continue;
        if (d.ready<=state.cycle && d.submitted<d.lines) {
            auto *match=&d;
            auto response=[match,&state](Request&) {
                if (match->store) throw std::runtime_error("upstream write completion interface changed");
                match->end=std::max(match->end,state.cycle);
                ++match->completed;
            };
            bool ok=front->receive_external_requests(
                d.store?Request::Type::Write:Request::Type::Read,
                d.base+64*d.submitted,0,response);
            if (ok) {
                if (d.first<0) d.first=state.cycle;
                d.last=state.cycle;
                ++d.submitted;
            } else ++d.failed;
        }
        if (serial) break;
    }
    ++state.cycle;
    memory->tick();
}

struct LiveDram {
    Clock state;
    IFrontEnd *front;
    IMemorySystem *memory;
    explicit LiveDram(const YAML::Node &cfg):
        front(Factory::create_frontend(cfg)), memory(Factory::create_memory_system(cfg)) {
        front->connect_memory_system(memory);
        memory->connect_frontend(front);
        if (std::llround(memory->get_tCK()*1000)!=682) throw std::runtime_error("wrong clock");
    }
    ~LiveDram() {
        if (active==&state) active=nullptr;
        delete memory;
        delete front;
    }
};

void run(const YAML::Node &cfg,Clock &state,bool serial,int label) {
    LiveDram ddr(cfg);
    int64_t work=0;
    for (auto &d:state.work) {
        if (d.bytes<=0 || d.base%64 || d.tile>1 || d.ready<0) throw std::runtime_error("illegal descriptor");
        d.lines=(d.bytes+63)/64;
        work+=d.lines;
    }
    active=&state;
    for (;!std::all_of(state.work.begin(),state.work.end(),[&](const auto& d){return d.done(state.cycle);});) {
        advance(state,ddr.front,ddr.memory,serial);
        if (state.cycle>100000+1024*work)
            throw std::runtime_error("no completion within a finite order-of-work cycle guard");
    }
    for (const auto &d:state.work) {
        if (d.submitted!=d.completed || d.completed!=d.lines || d.end<=d.first)
            throw std::runtime_error("unreconciled accepted/completed counts");
        std::cout<<"DDR "<<label<<' '<<d.tile<<' '<<d.store<<' '<<d.bytes<<' '<<d.base<<' '
                 <<d.ready<<' '<<d.first<<' '<<d.last<<' '<<d.end<<' '
                 <<d.lines<<' '<<d.submitted<<' '<<d.completed<<' '
                 <<d.failed<<' '<<d.activations<<' '<<d.precharges<<'\n';
    }
    active=nullptr;
}
}

// Called with absolute cycles within a real recipe. Keep the real command/bank
// state while the other devices run and while their data waits in upstream FIFOs.
extern "C" void *joint_ddr_open(const char *config) {
    try {
        return new LiveDram(YAML::LoadFile(config));
    } catch (const std::exception &e) {
        std::cerr<<e.what()<<'\n';
        return nullptr;
    }
}

extern "C" int joint_ddr_transfer(void *p, unsigned tile, bool store, int64_t bytes,
                                   int64_t base, int64_t ready, int64_t *out) {
    if (!p || !out || tile>1 || bytes<=0 || base%64) return 2;
    auto &live=*static_cast<LiveDram*>(p);
    auto &state=live.state;
    if (ready<state.cycle) return 2;
    try {
        active=&state;
        state.work.clear();
        while (state.cycle<ready) advance(state,live.front,live.memory,true);
        Descriptor d;
        d.tile=tile;
        d.store=store;
        d.bytes=bytes;
        d.base=base;
        d.ready=ready;
        d.lines=(bytes+63)/64;
        state.work.push_back(d);
        auto &progress=state.work[0];
        while (!progress.done(state.cycle)) {
            advance(state,live.front,live.memory,true);
            if (state.cycle-ready>100000+1024*d.lines)
                throw std::runtime_error("no completion within a finite order-of-work cycle guard");
        }
        if (progress.completed!=d.lines || progress.submitted!=d.lines ||
            progress.first!=ready || progress.end!=state.cycle)
            throw std::runtime_error("unreconciled live transfer");
        const int64_t values[]{progress.first,progress.last,progress.end,
                               progress.completed,progress.failed,progress.activations,progress.precharges};
        std::copy(std::begin(values),std::end(values),out);
        active=nullptr;
        return 0;
    } catch (const std::exception &e) {
        active=nullptr;
        std::cerr<<e.what()<<'\n';
        return 1;
    }
}

extern "C" void joint_ddr_close(void *p) { delete static_cast<LiveDram*>(p); }

int main(int argc,char **argv) {
    if (argc!=3) return 2;
    try {
        auto config=YAML::LoadFile(argv[1]);
        std::ifstream cases(argv[2]);
        if (!cases) throw std::runtime_error("missing case manifest");
        int label=0,count=0,serial=0;
        while (cases>>label>>count>>serial) {
            if (count<1 || count>2 || (serial!=0 && serial!=1)) return 3;
            Clock state;
            for (int n=0;n<count;++n) {
                Descriptor d;
                if (!(cases>>d.tile>>d.store>>d.bytes>>d.base>>d.ready)) return 4;
                state.work.push_back(d);
            }
            run(config,state,serial,label);
        }
        if (!cases.eof()) return 5;
    } catch (const std::exception &e) {
        std::cerr<<e.what()<<'\n';
        return 1;
    }
}

