"""Compare frozen two-step geometry to finite size budgets and measured SQ32 work."""
import collections
import json
import math
from pathlib import Path

F=Path(__file__).resolve().parent
R=F.parents[1]
TRACE=R/'20261129-wm-chiplet-shared-path-validation/raw/P2/walker_119/aten_calls.jsonl'
ARCHIVE=R/'20261129-walker-cpu-window-admission/functional/raw/sq32/clock.json'


def load(p):return json.loads(p.read_bytes())


def main():
    window=[]
    with TRACE.open() as f:
        for line in f:
            r=json.loads(line)
            if r['logical_step']>=2:break
            window.append(r)
    assert len(window)==3730 and [r['event_id'] for r in window if r['name']=='action_ready']==[1857,3729]
    lock=load(F/'DEV_LOCK.json');dev=load(F/'RESULTS.json');smoke=load(F/'smoke/RESULTS.json')
    npu=collections.Counter();paired=collections.Counter();all_mish=collections.Counter();last={}
    for r in window:
        name=r['name'];out=r.get('outputs',[])
        if name in ('aten.addmm.default','aten.bmm.default'):
            shape=tuple(out[0]['shape']);npu[name,shape]+=1
        elif name=='aten.mish.default':
            pred=last[r['inputs'][0]['object']]
            shape=tuple(out[0]['shape']);all_mish[shape]+=1
            if pred=='aten.native_layer_norm.default':paired[shape]+=1
        for x in out:last[x['object']]=name
    assert sum(npu.values())==340
    total=sum(math.prod(s)*4*i for (_,s),i in npu.items()); assert total==361120512
    npu_stats=[{'operator':op,'shape':s,'count':n,'raw_bytes':math.prod(s)*4*n} for (op,s),n in sorted(npu.items())]
    order=[json.loads(l) for l in (F/'smoke/sq32/clock.jsonl').read_text().splitlines()]
    a,b=[r for r in order if r['id']==1066];assert a['kind']=='workbegin' and b['kind']=='workend'
    elapsed=b['scope_s']-a['scope_s'];cycles=(b['tick']-a['tick'])//500
    assert [window[i]['name'] for i in range(66,70)]==['aten.native_layer_norm.default','aten.mish.default','aten.t.default','aten.addmm.default']
    assert window[67]['outputs'][0]['shape']==[24,512]
    elapsed_per=elapsed/(24*512)
    count_512=paired[512,512]; same=paired[24,512]
    all_elems=sum(math.prod(shape)*n for shape,n in all_mish.items());paired_elems=sum(math.prod(shape)*n for shape,n in paired.items())
    old=load(ARCHIVE); oldmarks={(m['id'],m['kind']):m for m in old['markers']}
    oa,ob=oldmarks[7,'workbegin'],oldmarks[7,'workend']
    old_s=(ob['host_perf_counter_ns']-oa['host_perf_counter_ns'])/1e9
    budget=lock['host_timeout_s'];files=lock['ELF_file_cap_bytes']+lock['mailbox_file_cap_bytes']
    size={'method':'exact two-step recorded shapes and FP32 return sizes; native prefix ELF and substitute reply measured file bytes',
          'two_step_npu_requests_by_operator_and_shape':npu_stats,'two_step_uncompressed_FP32_returns_bytes':total,
          'combined_frozen_ELF_and_mailbox_cap_bytes':files,'return_only_bytes_over_combined_caps':total/files,
          'actual_prefix_ELF_bytes':dev['feasibility']['compiled_ELF_bytes'],'actual_prefix_mailbox_bytes':dev['feasibility']['compiled_mailbox_bytes'],
          'two_step_raw_returns_if_streamed_still_bytes':total,
          'conclusion':'Straight uncompressed replay cannot fit the combined file caps even before code/weights. Not a bound on compressed data or an external service generating responses.'}
    timing={'host_budget_s':budget,'measured':'SQ32 corrected checkpoint smoke e66–69 dispatch; LayerNorm + Mish one 24x512 pair, t view, dispatch descriptor; no host GEMM wait in group',
            'workbegin_tick_ps':a['tick'],'workend_tick_ps':b['tick'],'gem5_cycles':cycles,'gem5_simulator_host_s':elapsed,
            'equivalent_24x512_pair_elements_per_simulator_host_s':24*512/elapsed,
            'same_shape_full_pair_calls':same,'same_shape_calls_only_scaled_host_s':same*elapsed,
            '512x512_pair_calls':count_512,'512x512_pair_elements':count_512*512*512,
            '512x512_pairs_only_required_elements_per_s_under_full_budget':count_512*512*512/budget,
            '512x512_pairs_only_required_vs_measured_rate':count_512*512*512*elapsed_per/budget,
            '512x512_pairs_only_shape_scaled_host_s_at_measured_rate':count_512*512*512*elapsed_per,
            'all_paired_LN_Mish_elements':paired_elems,'all_mish_elements':all_elems,
            'all_paired_LN_Mish_shape_scaled_host_s_at_measured_rate':paired_elems*elapsed_per,
            'same_geometry_previous_pilot_group_s':old_s,
            'limits':'The comparable 24x512 measured pair includes metadata/dispatch; element scaling assumes same backend throughput and ignores size-dependent vectorization/cache/frequency, non-pair work, memory-service setup, and export. No SQ32 512-row pair or whole-window run completed. Large sensitivity gap is a feasibility warning, not a measured whole-window runtime, hard bound, or speedup.'}
    final={'full_two_step_scope':{'rows':len(window),'action_ready_events':[1857,3729]}, 'size':size,'wall':timing,
           'observed_development_outcome':{'continuous_outer_marker_observed':dev['clock']['outer'] is not None,
              'cause':'CVTSI2SS(Vd,Ed) in gem5 x86 decoder ignores REX.W operand width; unrepaired use on Philox u32 aborts exponential log guard',
              'separate_mechanism_smoke_pass':smoke['complete'], 'smoke_requests':smoke['exact_request_events'],
              'new_GPU_capture_exit':1,'new_GPU_capture_reason':'unsupported scalar dtype (int64); no second capture attempted or extra CUDA NPU return used'}}
    (F/'FEASIBILITY.json').open('x').write(json.dumps(final,indent=2)+'\n')
    print(json.dumps({'size':size,'wall':timing},indent=2))


if __name__=='__main__':main()
