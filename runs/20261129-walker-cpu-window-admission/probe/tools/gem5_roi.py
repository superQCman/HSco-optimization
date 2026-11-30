"""Public gem5 O3 CPI labels for the same executable ROIs used by the model."""

import json
import sys

import m5
from m5.objects import (
    AddrRange, Cache, FUPool, FP_ALU, FP_MultDiv, IntALU, IntMultDiv, IprPort,
    L2XBar, MemCtrl, Process, RdWrPort, ReadPort, Root, SEWorkload,
    SIMD_Unit, SimpleMemory, SrcClockDomain, System, SystemXBar,
    TreePLRURP, VoltageDomain, X86O3CPU,
)


def cache(size_kib, ways, latency, mshrs):
    return Cache(size=f"{size_kib}KiB", assoc=ways, tag_latency=latency,
                 data_latency=latency, response_latency=latency,
                 mshrs=mshrs, tgts_per_mshr=16, write_buffers=8,
                 replacement_policy=TreePLRURP(num_leaves=ways))


def build(profile, config, binary):
    ways = config["cache_associativity"]
    system = System(mem_mode="timing", mem_ranges=[AddrRange("512MiB")],
                    cache_line_size=config["cache_line_bytes"], exit_on_work_items=True)
    system.clk_domain = SrcClockDomain(clock=f'{config["clock_hz"]}Hz', voltage_domain=VoltageDomain())
    system.cpu = X86O3CPU(
        numROBEntries=profile["rob"], LQEntries=profile["load_queue"],
        SQEntries=profile["store_queue"], fetchWidth=profile["fetch_width"],
        decodeWidth=profile["decode_width"], renameWidth=profile["rename_width"],
        commitWidth=profile["commit_width"], dispatchWidth=profile["rename_width"],
        fetchBufferSize=64, cacheLoadPorts=profile["mem_issue"], cacheStorePorts=profile["mem_issue"],
        fuPool=FUPool(FUList=[
            IntALU(count=profile["int_issue"]), IntMultDiv(count=profile["int_issue"]),
            FP_ALU(count=profile["fp_issue"]), FP_MultDiv(count=profile["fp_issue"]),
            SIMD_Unit(count=profile["fp_issue"]), IprPort(),
            RdWrPort(count=profile["loadstore_pipes"]), ReadPort(count=profile["load_pipes"]),
        ]),
    )
    system.l2bus = L2XBar()
    system.l3bus = L2XBar()
    system.membus = SystemXBar()
    system.system_port = system.membus.cpu_side_ports
    system.cpu.icache = cache(profile["l1i_kib"], ways["l1i"], 2, profile["icache_fills"])
    system.cpu.dcache = cache(profile["l1d_kib"], ways["l1d"], 2, 8)
    system.cpu.icache.cpu_side = system.cpu.icache_port
    system.cpu.dcache.cpu_side = system.cpu.dcache_port
    system.cpu.icache.mem_side = system.l2bus.cpu_side_ports
    system.cpu.dcache.mem_side = system.l2bus.cpu_side_ports
    system.l2 = cache(profile["l2_kib"], ways["l2"], 6, 16)
    system.l2.cpu_side = system.l2bus.mem_side_ports
    system.l2.mem_side = system.l3bus.cpu_side_ports
    system.l3 = cache(profile["llc_kib"], ways["llc"], 12, 32)
    system.l3.cpu_side = system.l3bus.mem_side_ports
    system.l3.mem_side = system.membus.cpu_side_ports
    system.memory = SimpleMemory(range=system.mem_ranges[0], latency="90ns", bandwidth="37GB/s")
    system.memory.port = system.membus.mem_side_ports
    system.cpu.createInterruptController()
    system.cpu.interrupts[0].pio = system.membus.mem_side_ports
    system.cpu.interrupts[0].int_requestor = system.membus.cpu_side_ports
    system.cpu.interrupts[0].int_responder = system.membus.mem_side_ports
    system.cpu.mmu.connectWalkerPorts(system.l2bus.cpu_side_ports, system.l2bus.cpu_side_ports)
    system.workload = SEWorkload.init_compatible(binary)
    system.cpu.workload = Process(cmd=[binary, "gem5"])
    system.cpu.createThreads()
    return system


def main():
    architecture_file, name, binary = sys.argv[1:]
    with open(architecture_file) as stream:
        config = json.load(stream)
    profile = {**config["common"], **config["profiles"][name]}
    root = Root(full_system=False, system=build(profile, config, binary))
    m5.instantiate()
    event = m5.simulate()
    if event.getCause() != "workbegin":
        raise RuntimeError("ROI start not found: " + event.getCause())
    start = m5.curTick()
    m5.stats.reset()
    event = m5.simulate()
    if event.getCause() != "workend":
        raise RuntimeError("ROI end not found: " + event.getCause())
    m5.stats.dump()
    print(json.dumps({"roi_begin_tick": start, "roi_end_tick": m5.curTick(),
                      "profile": name, "guest": binary}), flush=True)


if __name__ == "__m5_main__":
    main()
