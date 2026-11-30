#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <deque>
#include <fstream>
#include <iostream>
#include <limits>
#include <map>
#include <queue>
#include <stdexcept>
#include <unordered_map>
#include <vector>
#include <zlib.h>

using U = uint32_t;
using Cycle = int64_t;
constexpr U bad = std::numeric_limits<U>::max();
constexpr Cycle never = std::numeric_limits<Cycle>::max()/4;
enum Flag { First=1, Last=2, Load=4, Store=8, Control=16, Wrong=32, Taken=64,
            PredTaken=128, NonSpec=256, Divide=512, Begin=1024, End=2048 };
struct Header { char magic[4]; U count, statics, dependencies, begin, end, body; };
struct Static { U pc, line, endline, size, kind, target; };
struct Op { U pc, upc, line, endline, macro, addr, size, flags, pred, predup, pool, latency, occupancy, offset, num; };
static_assert(sizeof(Header)==28 && sizeof(Static)==24 && sizeof(Op)==60);
void check(bool x,const char *m){if(!x)throw std::runtime_error(m);}
template<class T> void readvec(gzFile f,std::vector<T>&v,U count){
    v.resize(count);unsigned bytes=sizeof(T)*count;
    if(bytes)check(gzread(f,v.data(),bytes)==int(bytes),"incomplete compressed model input");
}
struct Stream {
    Header h{};std::vector<Op> ops;std::vector<U> pred;std::unordered_map<U,Static> text;
    explicit Stream(const char *path){
        gzFile f=gzopen(path,"rb");check(f,"open stream");
        check(gzread(f,&h,sizeof(h))==sizeof(h) && std::string(h.magic,4)=="CWM1" && h.begin<h.end && h.end+1==h.count,"invalid header");
        std::vector<Static> st;readvec(f,st,h.statics);for(auto v:st)text.emplace(v.pc,v);
        readvec(f,ops,h.count);readvec(f,pred,h.dependencies);
        char end;check(gzread(f,&end,1)==0 && gzclose(f)==Z_OK,"trailing bytes");
    }
};
struct Config {
    int fetch,decode,rename,issue,commit,fq,iq,dispatch,wb,f2d,d2r,r2i,i2e,i2c,c2f,c2i,i2r,loadports,storeports;
    int line,hitI,hitD,hit2,hit3,dram,timePerCycle,transferTicks,amI,amD,am2,am3,mI,m2,m3,tg;
    int setI,setD,set2,set3,rob,lq,sq,mD,div,ideal,reset,code,table;
    std::array<int,7> units{};
};
struct Tags {
    unsigned ways,sets;
    std::vector<U> tags;
    std::vector<unsigned char> tree;
    Tags(int kib,int assoc,int line):ways(assoc),sets(kib*1024/(assoc*line)),tags(sets*ways,bad),tree(sets*(ways-1)){
        check(sets && !(ways&(ways-1)),"bad cache geometry");
    }
    int slot(U l)const{
        unsigned base=l%sets*ways;
        for(unsigned w=0;w<ways;w++)if(tags[base+w]==l)return w;
        return -1;
    }
    void touch(U l,unsigned way){
        unsigned base=l%sets*(ways-1),idx=0;
        for(unsigned bit=ways>>1;bit;bit>>=1){
            unsigned dir=bool(way&bit);tree[base+idx]=1-dir;idx=2*idx+1+dir;
        }
    }
    bool probe(U l){
        int way=slot(l);if(way<0)return false;touch(l,way);return true;
    }
    void install(U l){
        if(probe(l))return;
        unsigned base=l%sets*ways,w=0;
        for(;w<ways && tags[base+w]!=bad;++w){}
        if(w==ways){
            unsigned b=l%sets*(ways-1),idx=0;
            while(idx<ways-1)idx=2*idx+1+tree[b+idx];
            w=idx-(ways-1);
        }
        tags[base+w]=l;touch(l,w);
    }
};
struct Fill {
    Cycle at;int side;U line;
    bool operator>(const Fill&other)const{return std::tie(at,side,line)>std::tie(other.at,other.side,other.line);}
};
struct Memory {
    const Config &c;
    std::array<Tags,4> tags;
    using Request=std::pair<Cycle,int>;
    std::array<std::unordered_map<U,Request>,4> pending;
    std::priority_queue<Fill,std::vector<Fill>,std::greater<Fill>> fills;
    std::array<int64_t,4> requests{},dramReq{},merged{};
    Cycle ramNextTicks=0;
    explicit Memory(const Config&cfg):c(cfg),tags{Tags(c.setI,c.amI,c.line),Tags(c.setD,c.amD,c.line),Tags(c.set2,c.am2,c.line),Tags(c.set3,c.am3,c.line)}{}
    void tick(Cycle now){
        while(!fills.empty() && fills.top().at<=now){
            auto f=fills.top();fills.pop();tags[f.side].install(f.line);pending[f.side].erase(f.line);
        }
    }
    void prime(int side,U line){tags[side].install(line);tags[2].install(line);tags[3].install(line);}
    void reservation(int s,U line,Cycle at){
        pending[s].emplace(line,Request(at,1));fills.push({at,s,line});
    }
    Cycle request(int side,U line,Cycle now){
        if(side==0 && c.ideal){++requests[0];return now+c.hitI;}
        int hit=side==0?c.hitI:c.hitD;
        if(tags[side].probe(line)){++requests[side];return now+hit;}
        auto existing=pending[side].find(line);
        if(existing!=pending[side].end()){
            auto &r=existing->second;if(r.second>=c.tg)return never;
            ++r.second;++requests[side];++merged[side];return r.first;
        }
        if(pending[side].size()>=unsigned(side==0?c.mI:c.mD))return never;
        Cycle at=never;
        auto lower=pending[2].find(line),outer=pending[3].find(line);
        if(tags[2].probe(line))at=now+c.hit2;
        else if(lower!=pending[2].end()){
            if(lower->second.second>=c.tg)return never;
            lower->second.second++;at=lower->second.first;
        }else{
            if(pending[2].size()>=unsigned(c.m2))return never;
            if(tags[3].probe(line))at=now+c.hit3;
            else if(outer!=pending[3].end()){
                if(outer->second.second>=c.tg)return never;
                outer->second.second++;at=outer->second.first;
            }else{
                if(pending[3].size()>=unsigned(c.m3))return never;
                Cycle start=std::max(now*c.timePerCycle,ramNextTicks);
                at=(start+c.timePerCycle-1)/c.timePerCycle+c.dram;
                ramNextTicks=start+c.transferTicks;++dramReq[side];
                reservation(3,line,at);
            }
            reservation(2,line,at);
        }
        reservation(side,line,at);++requests[side];return at;
    }
};
struct StoreEntry {U id;Cycle after,done;};
struct Execution {
    const Stream &s;const Config &c;
    const std::vector<U>&code;
    Memory mem;std::array<std::vector<Cycle>,7> freeUnit;
    std::vector<Cycle> fetched,mature,done,issued,permit;
    std::vector<U> iq;std::deque<U> decoded,ldAccess;
    std::deque<Cycle> ldRelease,robRelease,stRelease,ghostQueue,redirectNotices;
    std::deque<StoreEntry> committedStores;
    std::multimap<Cycle,U> resolved;
    std::unordered_map<U,U> btb;
    U first,head,renameAt,fetchAt,wrong=bad,ghostPC=bad,buffer=bad,wanted=bad,partial=bad;
    Cycle bufferReady=never,now=0,begin=-1,finish=-1,firstCommit=-1;
    int lq=0,sq=0,ghostSlots=0,commitsNow=0;int64_t ghostCount=0,wrongCount=0,afterBeginGhost=0;
    std::vector<U> entryTags,earlyTags;
    std::array<int64_t,4> atBegin{};
    std::vector<Cycle> commitSamples;
    Execution(const Stream&st,const Config&cfg,const std::vector<U>&text,const std::vector<U>&data):
        s(st),c(cfg),code(text),mem(cfg),fetched(s.h.count,never),mature(fetched),done(fetched),issued(fetched),permit(fetched),
        first(c.reset?s.h.begin:0),head(first),renameAt(first),fetchAt(first){
        for(int p=0;p<7;p++)freeUnit[p].resize(c.units[p]);
        if(c.code)for(auto l:code)mem.prime(0,l);
        if(c.table)for(auto l:data)mem.prime(1,l);
        if(c.reset){
            for(U j=0;j<first;j++){
                const auto &o=s.ops[j];if(o.flags&First){mem.prime(0,o.line);if(o.endline!=o.line)mem.prime(0,o.endline);}
                if(o.flags&(Load|Store))mem.prime(1,o.addr/c.line);
            }
        }
    }
    void capture(U id){
        if(id==s.h.begin){
            check(begin<0,"duplicate entry");begin=now;
            for(auto l:code)if(mem.tags[0].slot(l)>=0)entryTags.push_back(l);
            atBegin={mem.dramReq[0],mem.dramReq[1],ghostCount,wrongCount};
        }
        if(id==s.h.end)finish=now;
    }
    void feedback(){
        while(!ldRelease.empty() && ldRelease.front()<=now){ldRelease.pop_front();--lq;}
        while(!stRelease.empty() && stRelease.front()<=now){stRelease.pop_front();--sq;}
        while(!robRelease.empty() && robRelease.front()<=now)robRelease.pop_front();
        while(!committedStores.empty() && committedStores.front().done<=now){
            committedStores.pop_front();stRelease.push_back(now+c.i2r);
        }
        int ports=0;
        for(auto &w:committedStores){
            if(w.done!=never){if(w.done>now)break;continue;}
            if(w.after>now || ports>=c.storeports)break;
            Cycle t=mem.request(1,s.ops[w.id].addr/c.line,now);
            if(t==never)break;
            w.done=t;++ports;break; // x86 TSO permits one write outstanding.
        }
    }
    void retire(){
        commitsNow=0;
        while(head<renameAt && commitsNow<c.commit && done[head]+c.i2c<=now){
            const auto&o=s.ops[head];if(o.flags&Store)committedStores.push_back({head,now+c.c2i,never});
            if(o.flags&Load)ldRelease.push_back(now+c.c2i+c.i2r);
            if(head==s.h.begin)firstCommit=now;
            if((o.flags&Last) && head>s.h.begin && head<s.h.end && (o.macro-s.ops[s.h.begin].macro)%400==0)commitSamples.push_back(now);
            ++head;++commitsNow;robRelease.push_back(now+c.i2r);
        }
        if(head<renameAt && (s.ops[head].flags&NonSpec) && !commitsNow && committedStores.empty() && permit[head]==never)
            permit[head]=now+c.c2i;
    }
    bool forward(U id)const{
        const auto&o=s.ops[id];
        for(U j=o.offset;j<o.offset+o.num;j++){
            U d=s.pred[j];if(d<first)continue;const auto&p=s.ops[d];
            if(!(p.flags&Store) || p.addr>o.addr || uint64_t(p.addr)+p.size<uint64_t(o.addr)+o.size)continue;
            if(d>=head || (!committedStores.empty() && d>=committedStores.front().id))return true;
        }
        return false;
    }
    void loads(){
        int ports=0;
        for(auto it=ldAccess.begin();it!=ldAccess.end() && ports<c.loadports;){
            U id=*it; if(issued[id]+c.i2e>now){++it;continue;}
            Cycle at=forward(id)?now+1:mem.request(1,s.ops[id].addr/c.line,now);
            if(at==never){++it;continue;}
            done[id]=at;++ports;it=ldAccess.erase(it);
        }
    }
    void redirectAndLearn(){
        while(!resolved.empty() && resolved.begin()->first<=now){
            U id=resolved.begin()->second;resolved.erase(resolved.begin());
            const auto &o=s.ops[id];
            if(o.flags&Taken){if(id+1<s.h.count)btb[o.pc]=s.ops[id+1].pc;}
            else btb.erase(o.pc);
            if(wrong==id)redirectNotices.push_back(now+c.i2c+c.c2f);
        }
        if(!redirectNotices.empty() && redirectNotices.front()<=now){
            redirectNotices.pop_front();wrong=bad;ghostPC=bad;ghostQueue.clear();ghostSlots=0;
            wanted=bad;bufferReady=never;partial=bad;
        }
    }
    void execute(){
        int issuedCount=0;
        for(auto it=iq.begin();it!=iq.end() && issuedCount<c.issue;){
            U id=*it;const auto&o=s.ops[id];
            if(mature[id]>now || ((o.flags&NonSpec) && permit[id]>now)){++it;continue;}
            bool ok=true;
            for(U j=o.offset;j<o.offset+o.num;j++){U dep=s.pred[j];if(dep>=first && done[dep]>now){ok=false;break;}}
            if(!ok){++it;continue;}
            int occ=(o.flags&Divide)?c.div:o.occupancy,lat=(o.flags&Divide)?c.div:o.latency;
            if(o.pool<7){
                auto&units=freeUnit[o.pool];auto port=std::min_element(units.begin(),units.end());
                if(*port>now){++it;continue;}*port=now+occ;
            }
            issued[id]=now;
            if(o.flags&Load)ldAccess.push_back(id);
            else done[id]=now+lat;
            if(o.flags&Control)resolved.emplace(done[id],id);
            if(o.flags&(Begin|End))capture(id);
            ++issuedCount;it=iq.erase(it);
        }
    }
    void dispatch(){
        int count=0;
        while(!decoded.empty() && count<std::min(c.rename,c.dispatch)){
            U id=decoded.front();const auto&o=s.ops[id];
            if(fetched[id]+c.f2d+c.d2r>now || renameAt-head+robRelease.size()+ghostSlots>=unsigned(c.rob) ||
                iq.size()>=unsigned(c.iq) || ((o.flags&Load) && lq>=c.lq) || ((o.flags&Store) && sq>=c.sq))break;
            check(id==renameAt,"out-of-order rename");decoded.pop_front();++renameAt;
            if(o.flags&Load)++lq;if(o.flags&Store)++sq;
            mature[id]=now+c.r2i;iq.push_back(id);++count;
        }
        while(!ghostQueue.empty() && count<c.rename && ghostQueue.front()+c.f2d+c.d2r<=now &&
              renameAt-head+robRelease.size()+ghostSlots<unsigned(c.rob) && ghostSlots<c.iq){
            ghostQueue.pop_front();++ghostSlots;++count;
        }
    }
    bool lineAvailable(U line){
        if(wanted!=bad){
            if(bufferReady>now)return false;
            buffer=wanted;wanted=bad;bufferReady=never;
        }
        if(buffer==line)return true;
        Cycle t=mem.request(0,line,now);
        if(t!=never){wanted=line;bufferReady=t;}
        return false;
    }
    bool instruction(U pc,U line,U lastLine){
        if(partial!=pc && !lineAvailable(line))return false;
        if(lastLine!=line){
            partial=pc;if(!lineAvailable(lastLine))return false;
        }
        partial=bad;return true;
    }
    void front(){
        for(int sent=0;sent<c.fetch && decoded.size()+ghostQueue.size()<unsigned(c.fq);sent++){
            if(wrong!=bad){
                auto it=s.text.find(ghostPC);if(it==s.text.end())break;
                const auto &x=it->second;if(!instruction(x.pc,x.line,x.endline))break;
                ghostQueue.push_back(now);++ghostCount;
                auto p=btb.find(x.pc);
                if(x.kind && p!=btb.end()){ghostPC=p->second;break;}
                ghostPC=x.pc+x.size;continue;
            }
            if(fetchAt>=s.h.count)break;U id=fetchAt;const auto&o=s.ops[id];
            if((o.flags&First) && !instruction(o.pc,o.line,o.endline))break;
            fetched[id]=now;decoded.push_back(fetchAt++);
            if(!c.ideal && (o.flags&Wrong)){wrong=id;ghostPC=o.pred;++wrongCount;break;}
            if(o.flags&(c.ideal?Taken:PredTaken))break;
        }
    }
    void run(){
        Cycle lastHead=0;U seen=head;
        while(finish<0){
            mem.tick(now);feedback();retire();redirectAndLearn();loads();execute();dispatch();front();
            if(head!=seen){seen=head;lastHead=now;}
            check(now-lastHead<1000000,"no retirement for one million simulated cycles");
            ++now;
        }
        check(finish>begin && begin>=0 && firstCommit>=begin,"bad region");
    }
    void report(int key,int mode,int64_t elapsedNs)const{
        auto arr=[](const auto &vs){std::cout<<"[";bool sep=false;for(auto v:vs){if(sep)std::cout<<",";std::cout<<v;sep=true;}std::cout<<"]";};
        std::cout<<"{\"case\":"<<key<<",\"mode\":"<<mode<<",\"entry_execute\":"<<begin
                 <<",\"entry_commit\":"<<firstCommit<<",\"exit_execute\":"<<finish
                 <<",\"cycles\":"<<finish-begin<<",\"scheduler_ns\":"<<elapsedNs<<",\"entry_code_lines\":";arr(entryTags);
        std::cout<<",\"region_instruction_dram\":"<<mem.dramReq[0]-atBegin[0]<<",\"region_data_dram\":"<<mem.dramReq[1]-atBegin[1]
                 <<",\"region_wrong_fetch_uops_proxy\":"<<ghostCount-atBegin[2]<<",\"region_mispredictions_fetched\":"<<wrongCount-atBegin[3]
                 <<",\"commit400\":";arr(commitSamples);std::cout<<"}\n";
    }
};
int main(int argc,char**argv){
    try{
        check(argc==3,"usage: continuous_events stream.gz cases.txt");Stream s(argv[1]);std::ifstream in(argv[2]);Config c{};
        in>>c.fetch>>c.decode>>c.rename>>c.issue>>c.commit>>c.fq>>c.iq>>c.dispatch>>c.wb>>c.f2d>>c.d2r>>c.r2i>>c.i2e>>c.i2c>>c.c2f>>c.c2i>>c.i2r>>c.loadports>>c.storeports;
        in>>c.line>>c.hitI>>c.hitD>>c.hit2>>c.hit3>>c.dram>>c.timePerCycle>>c.transferTicks>>c.amI>>c.amD>>c.am2>>c.am3>>c.mI>>c.m2>>c.m3>>c.tg;
        for(int &v:c.units)in>>v;check(c.fetch==c.decode && c.line==64 && c.wb>=c.issue,"unsupported pipeline");
        auto lines=[&](){int n;in>>n;check(n>=0 && n<4096,"bad priming extent");std::vector<U> v(n);for(auto &l:v)in>>l;return v;};
        auto text=lines(),data=lines();
        int key,mode;
        while(in>>key>>mode){
            in>>c.setI>>c.setD>>c.set2>>c.set3>>c.rob>>c.lq>>c.sq>>c.mD>>c.div>>c.code>>c.table;
            check(bool(in) && mode>=0 && mode<4,"invalid case");c.ideal=mode%2;c.reset=mode>=2;
            auto start=std::chrono::steady_clock::now();
            Execution backend(s,c,text,data);backend.run();
            auto elapsed=std::chrono::steady_clock::now()-start;
            backend.report(key,mode,std::chrono::duration_cast<std::chrono::nanoseconds>(elapsed).count());
        }
        check(in.eof(),"trailing cases");return 0;
    }catch(const std::exception&e){std::cerr<<e.what()<<"\n";return 1;}
}

