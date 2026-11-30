"""Check isolated repair, real post-RNG requests and independent module evidence."""
import importlib.util
import json
from pathlib import Path
import struct
import sys

F=Path(__file__).resolve().parent; G=F.parent
spec=importlib.util.spec_from_file_location('base',G/'verify.py');v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v)
WORDS=(0,1,0x7fffffff,0x80000000,0xf1234567,0xffffffff)


def split(blob):
    h=v.H.unpack_from(blob)
    assert h[:3]==(v.MAGIC,9,0) and h[8]==48
    p=v.H.size+48
    return struct.unpack_from('<12f',blob,v.H.size),blob[p:]


def rounded(x):return struct.unpack('<f',struct.pack('<f',x))[0]


def verified_selected(blob,partial=False):
    _,main=split(blob)
    orig={(k,e):(h,d) for (k,e),h,d in v.packets((G/'native/replay.bin').read_bytes())}
    got={key:(h,d) for key,h,d in v.packets(main,strict=not partial)}
    for key,val in got.items():
        if key[0]!=7: assert orig[key]==val,key
    return got


def main():
    raw=(F/'native.bin').read_bytes(); nr,npost=split(raw)
    expected=tuple(map(rounded,WORDS)); assert nr[:6]==nr[6:]==expected
    ng=verified_selected(raw)
    assert {(1,65),(3,65),(1,69),(2,35),(2,46),(2,187),(7,69)}<=ng.keys()
    assert len([1 for k,e in ng if k==5])==12 and len([1 for k,e in ng if k==6])==14
    if sys.argv[1]=='native':
        print('Native repaired e65/e69 and module observed bytes identical to original native reference.');return
    measured=(F/'sq32/stdout.bin').read_bytes(); mr,mpost=split(measured)
    expected_old=tuple(rounded(x if x<(1<<31) else x-(1<<32)) for x in WORDS)
    assert mr[:6]==expected_old and mr[6:]==expected
    complete=(F/'sq32/exit.json').exists()
    assert npost.startswith(mpost) and (not complete or npost==mpost)
    mg=verified_selected(measured,partial=not complete)
    rs=[json.loads(l) for l in (F/'sq32/clock.jsonl').read_text().splitlines()]
    lock=v.load(F/'LOCK.json');source=v.load(G/'native/verify.json')
    completed=[(x['kind'],x['id']) for x in rs if x['kind'] in ('workbegin','workend')]
    assert [list(x) for x in completed]==lock['marks'][:len(completed)]
    native_marks=[('workend' if k else 'workbegin',i) for i,k,_ in struct.iter_unpack('<3Q',(F/'native.tsc').read_bytes())]
    assert [list(x) for x in native_marks]==lock['marks']
    groups=v.clocks(rs)['groups']
    transition=groups.get(9000)
    if transition:
        cs=sum(groups[i]['cycles'] for i in (1010,1036,1047,1066))
        vs=groups[2065]['cycles']; gaps=transition['cycles']-cs-vs
        assert gaps>=0
        transition={**transition,'CPU_groups_cycles':cs,'substitute_mailbox_visibility_cycles':vs,'marker_export_and_anchor_edges_cycles':gaps}
    report={'scope':'isolated checkpoint-style smoke, not e0..221 or full-window timing',
            'complete':complete,'high_u32_legacy_wrong_words':list(WORDS[3:]),'legacy_native':nr[:6],'legacy_gem5':mr[:6],
            'corrected_native_and_gem5_exact':mr[6:],'output_except_legacy_probe_exact_to_native':True,
            'exact_request_events':[e for k,e in mg if k==1],
            'e65_checked_full_sha256':source['e65_SHA256'] if (1,65) in mg else None,
            'e65_checked_full_numeric_error':source['e65_full_activation_reference_reconstructed_independently_from_archived_oracle_not_supplied_to_guest'] if (1,65) in mg else None,
            'e69_scope':'native/gem5 256 deterministic activation samples after consuming isolated request-driven substitute e65 return (not CUDA oracle)',
            'e65_return_payload_scope':'native request-driven substitute, no NPU timing',
            'normal_events':[e for k,e in mg if k==2 and e in (35,187)],
            'normal_exponential_max_abs_vs_cuda_per_event':{e:source['compared_checks'][f'{k}:{e}']['max_abs'] for (k,e),(h,d) in mg.items() if k==2 and e in (35,187) or k==6 and h[7]==2},
            'topk_exact_events':[e for k,e in mg if k==5],
            'permutation_exact_events':[e for (k,e),(h,d) in mg.items() if k==6 and h[7]==1],
            'exp_exact_to_native_and_tolerance_to_CUDA_events':[e for (k,e),(h,d) in mg.items() if k==6 and h[7]==2],
            'sim_host_s_up_to_last_exit':rs[-1]['scope_s'],'transition_marker':transition,'simulated_module_cycles_by_marker':{i:a['cycles'] for i,a in groups.items() if 5000<=i<9000 or i==9187},
            'full_raw_sha256':v.sha(measured),'functional_packet_count':len(mg)}
    (F/'RESULTS.json').open('x').write(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
