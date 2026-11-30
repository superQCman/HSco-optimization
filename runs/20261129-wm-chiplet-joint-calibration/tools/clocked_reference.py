"""Request/response scheduling at device edges, from work and dependencies only."""
from collections import defaultdict, deque
import ctypes
from itertools import product
import os

from common import *
from score_ddr import ceildiv, projected_cycles

# Integer ticks give exact DDR edges and the declared nominal clocks.
HZ = 36_000_000_000_000
DDR_EDGE = 24_552
STAGES = ("configuration", "dram_read", "d2d_in", "dma_read", "array", "dma_write", "d2d_out", "dram_write")
DIRECTION = {1:"read", 7:"write"}
SHARED_PORTS = {1:"dram", 2:"d2d", 3:"dma", 5:"dma", 6:"d2d", 7:"dram"}

class LiveMemory:
    """Run stock Ramulator across every request in one operator's clock epoch."""
    def __init__(self, mapper, stride):
        self.stride = stride
        self.library = ctypes.CDLL(str(WORK/"libddr_reference.so"))
        self.library.joint_ddr_open.argtypes = [ctypes.c_char_p]
        self.library.joint_ddr_open.restype = ctypes.c_void_p
        self.library.joint_ddr_transfer.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_bool,
                                                   *([ctypes.c_int64]*3), ctypes.POINTER(ctypes.c_int64)]
        self.library.joint_ddr_transfer.restype = ctypes.c_int
        self.library.joint_ddr_close.argtypes = [ctypes.c_void_p]
        self.library.joint_ddr_close.restype = None
        self.handle = self.library.joint_ddr_open(os.fsencode(CONF/f"DDR_{mapper}.yaml"))
        if not self.handle:
            raise RuntimeError("Ramulator context initialization failed")

    def close(self):
        if self.handle:
            self.library.joint_ddr_close(self.handle)
            self.handle = None

    def transfer(self, tile, direction, length, at):
        cycle, remainder = divmod(at, DDR_EDGE)
        assert remainder==0
        values=(ctypes.c_int64*7)()
        status=self.library.joint_ddr_transfer(
            self.handle,tile,direction=="write",length,tile*self.stride,cycle,values)
        if status:
            raise RuntimeError(f"DDR transfer failed {status}: {tile} {direction} {length} cycle {cycle}")
        first,last,end,lines,rejected,act,prech=values
        assert first==cycle and last>=first and end>last and lines==ceildiv(length,64)
        return (end-cycle)*DDR_EDGE, {"first_accept_cycle":first,"last_accept_cycle":last,
                                     "last_response_cycle":end,"lines":lines,"controller_backpressure":rejected,
                                     "ACT":act,"PRE":prech}

def local_rtl_cycles():
    path=NPU/"derived/RTL_SERVICE_ERRORS.csv"
    result={}
    groups=defaultdict(set)
    with path.open(newline="") as f:
        for row in csv.DictReader(f):
            if row["group"] not in {"real","holdout","real_read","real_write"}:
                continue
            key=(row["family"],row["service_key"])
            cycles=int(row["RTL_cycles"])
            assert key not in result or result[key]==cycles
            result[key]=cycles
            groups[row["family"]].add(row["group"])
    assert set(groups)=={"array","dma"} and len(result)==48,len(result)
    return result

class Service:
    def __init__(self, hw, mode, mapper, lock, rtl, ddr, selected, live=None):
        self.hw=hw
        self.mode=mode
        self.mapper=mapper
        self.limits=lock
        self.rtl=rtl
        self.ddr=ddr
        self.selected=selected
        self.live=live
        ports={f"npu{t}":hw["npu_hz"] for t in range(hw["npu_tiles_per_chiplet"])}
        ports.update(d2d=hw["d2d_hz"],dma=hw["dma_hz"])
        assert all(HZ%clock==0 for clock in ports.values())
        self.edge={name:HZ//clock for name,clock in ports.items()}
        self.edge["dram"]=DDR_EDGE
        if mode=="analytical":
            self.edge["dram_legacy"]=HZ//hw["dram_hz"]

    def clock(self, port, stage):
        if port=="dram" and self.mode=="analytical" and not self.selected[DIRECTION[stage]]:
            return self.edge["dram_legacy"]
        return self.edge[port]

    def __call__(self, block, stage, port, start):
        hw=self.hw
        tile=block["tile"]
        if stage in DIRECTION:
            direction=DIRECTION[stage]
            length=block[direction+"_B"]
            if self.live is not None:
                return self.live.transfer(tile,direction,length,start)
            if self.mode=="reference":
                n=self.ddr[tile,direction,length]
            elif self.selected[direction]:
                n=projected_cycles(self.limits,self.mapper,direction,length)
            else:
                n=hw["dram_setup_cycles"]+ceildiv(length,hw["dram_bytes_per_cycle"])
        elif stage==0:
            n=hw["npu_config_cycles"]
        elif stage==4:
            shape=block["shape"]
            key=",".join(map(str,shape))
            if self.mode=="reference":
                n=self.rtl["array",key]
            else:
                m,cols,k,bias=shape
                r,c=hw["npu_array_rows"],hw["npu_array_cols"]
                n=sum(1+k+min(r,m-i)-1+min(c,cols-j)-1
                      for i,j in product(range(0,m,r),range(0,cols,c))) + bias*ceildiv(m*cols,c)
        else:
            direction="read" if stage in (2,3) else "write"
            length=block[direction+"_B"]
            if port=="d2d":
                align=hw["d2d_alignment_bytes"]
                wire=hw["d2d_header_bytes"]+ceildiv(length,align)*align
                n=hw["d2d_setup_cycles"]+ceildiv(wire,hw["d2d_bytes_per_cycle"])
            elif self.mode=="reference":
                n=self.rtl["dma",f"dma_{direction}:{length}"]
            else:
                # Previously validated four-cycle start, two-cycle completion
                # and one-cycle gap per additional aligned 4-KiB AXI burst.
                n=4+(ceildiv(length,hw["dma_bytes_per_cycle"])-1)+(ceildiv(length,4096)-1)+2
        return n*self.clock(port,stage), {}

def next_edge(tick, period):
    return ceildiv(tick,period)*period

def simulate(blocks, service):
    """Use explicit FIFO requests and only release successors upon responses."""
    waiting={port:deque() for port in service.edge if port!="dram_legacy"}
    active={}
    first, last, after = {}, {}, {}
    for i, block in enumerate(blocks):
        tile=block["tile"]
        if tile in last:
            after[last[tile]]=i
        else:
            first[tile]=i
        last[tile]=i
    records={}
    port_stats=defaultdict(lambda:{"events":0,"service_ticks":0,"fifo_wait_ticks":0,"edge_wait_ticks":0})
    done=0
    now=0
    while done<len(blocks):
        arrived=[(i,0) for i in first.values()] if now==0 else []
        for port in tuple(active):
            end,i,stage=active[port]
            if end!=now:
                continue
            del active[port]
            if stage+1<len(STAGES):
                arrived.append((i,stage+1))
            else:
                done+=1
                if i in after:
                    arrived.append((after[i],0))
        assert len(arrived)==len(set(arrived))
        for i,stage in sorted(arrived):
            port=SHARED_PORTS.get(stage,f"npu{blocks[i]['tile']}")
            waiting[port].append((now,i,stage))
        future=[end for end,_,_ in active.values()]
        for port,line in waiting.items():
            if port in active or not line:
                continue
            since,i,stage=line[0]
            period=service.clock(port,stage)
            tick=next_edge(now,period)
            if tick!=now:
                future.append(tick)
                continue
            line.popleft()
            elapsed, extra=service(blocks[i],stage,port,now)
            end=now+elapsed
            assert elapsed>0 and elapsed % period==0
            active[port]=(end,i,stage)
            future.append(end)
            stats=port_stats[STAGES[stage]]
            first_slot=next_edge(since,period)
            stats["events"]+=1
            stats["service_ticks"]+=elapsed
            stats["edge_wait_ticks"]+=first_slot-since
            stats["fifo_wait_ticks"]+=now-first_slot
            records[i,stage]={"ready":since,"start":now,"finish":end,"fifo_wait_ticks":now-first_slot,
                              "edge_wait_ticks":first_slot-since,"port":port,**extra}
        if not future:
            break
        advance=min(future)
        assert advance>now
        now=advance
    assert done==len(blocks) and len(records)==len(blocks)*len(STAGES)
    for i,block in enumerate(blocks):
        assert all(records[i,k]["finish"]==records[i,k+1]["ready"] for k in range(len(STAGES)-1))
        if i in after:
            assert records[i,7]["finish"]==records[after[i],0]["ready"]
    timeline=defaultdict(list)
    for event in records.values():
        timeline[event["port"]].append((event["start"],event["finish"]))
    assert all(end<=start for seq in timeline.values() for (_,end),(start,_) in zip(sorted(seq),sorted(seq)[1:]))
    return now,dict(port_stats),records

