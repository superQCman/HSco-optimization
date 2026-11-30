"""Read old files without touching them; replay the censored prefix and verify the exact native ELF."""
import csv
import gzip
import hashlib
import json
import math
import re
import struct
import subprocess
from collections import Counter
from pathlib import Path

P = Path(__file__).resolve().parents[1]
RUNS = P.parents[1]
R = RUNS.parent
A = RUNS/'20261129-walker-cpu-window-admission/probe'
H = RUNS/'20261129-wm-chiplet-cpu-fusion-row-state'
G = RUNS/'20261127-wm-chiplet-p4-baselines/sources/gem5-24.1.0.2'
REC = struct.Struct('<QQQQIHBB')


def read(p): return json.loads(p.read_text())


def save(p, data):
    with p.open('x') as f:
        json.dump(data, f, indent=2)
        f.write('\n')


def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def metrics(p):
    with p.open() as f:
        rows = list(csv.DictReader(f))
    values = {r['metric']:int(r['value']) for r in rows}
    assert len(values) == len(rows)
    return values


def verify_manifests():
    old = {A/p:h for h,p in (line.split(maxsplit=1) for line in (A/'MANIFEST.sha256').read_text().splitlines())}
    heldout = {R/p:h for p,h in read(H/'closeout/MANIFEST.json')['pins'].items()}
    for manifest in (old, heldout):
        for p,h in manifest.items(): assert sha(p) == h, p
    return len(old), len(heldout)


def stat_block(path):
    txt = path.read_text()
    blocks = re.findall(r'^-+ Begin Simulation Statistics +-+\n(.*?)^-+ End Simulation Statistics +-+', txt, re.M|re.S)
    return [{line.split()[0]:line.split()[1] for line in b.splitlines() if line.strip()} for b in blocks]


def detail_rows(path):
    with gzip.open(path, 'rb') as f:
        while block := f.read(REC.size * 1024):
            yield from REC.iter_unpack(block)


def layout():
    ident = read(A/'raw/guest/identity.json')
    guest = A/'raw/guest/walker'
    raw = A/'raw/capture/149'
    archived, = read(raw/'cases.json')
    assert (ident['seed'], archived['id'], archived['rows']) == (149,'s0_e66',24)
    assert read(raw/'identity.json')['pass']['bitwise_rollout_match']
    arrays = [(raw/f['name']).read_bytes() for f in archived['files']]
    digest = lambda b: hashlib.sha256(b).hexdigest()
    assert [digest(a) for a in arrays] == [f['sha256'] for f in archived['files']]
    assert digest(arrays[0]) == ident['activation_sha256']
    historical = [a for a in read(H/'raw/P2/149/cases.json') if a['family'].startswith('ln')]
    assert all(archived['id'] != a['id'] and digest(arrays[0]) != a['files'][0]['sha256'] for a in historical)
    old_ln = (H/'raw/P2/149/s0_e201_0.bin').read_bytes()
    assert all(arrays[0] != old_ln[i:i+len(arrays[0])] for i in range(0,len(old_ln)-len(arrays[0])+1,2048))
    previous = Path(ident['original_executable']).read_bytes()
    elf = guest.read_bytes()
    assert digest(elf) == ident['executable_sha256'] and digest(previous) == ident['original_executable_sha256']
    assert elf[:6] == b'\x7fELF\x02\x01' and len(elf) == len(previous)
    off, = struct.unpack_from('<Q', elf, 32)
    stride, n = struct.unpack_from('<HH', elf, 54)
    segments = [struct.unpack_from('<II6Q', elf, off+i*stride) for i in range(n)]
    assert elf[:off+n*stride] == previous[:off+n*stride]
    code, = [s for s in segments if s[0] == 1 and s[1] & 1]
    exe = slice(code[2], code[2]+code[5])
    assert elf[exe] == previous[exe] and digest(elf[exe]) == ident['text_segment_sha256']
    def fileoff(va, count):
        s, = [s for s in segments if s[0] == 1 and s[1] == 4 and s[3] <= va and va+count <= s[3]+s[5]]
        return s[2]+va-s[3]
    addresses = [int(x,16) for x in ident['x_w_bias_vaddrs']]
    table = fileoff(int(ident['workload_vaddr'],16), 64)
    assert elf[table:table+64] == previous[table:table+64]
    assert struct.unpack_from('<QQQIIQ',elf,table) == (*addresses,24,1,0)
    patched = bytearray(previous)
    for va,b in zip(addresses,arrays[:3]):
        i = fileoff(va,len(b))
        patched[i:i+len(b)] = b
    assert patched == elf
    native = subprocess.run([guest], cwd=P, check=True, stdout=subprocess.PIPE).stdout
    gpu = b''.join(arrays[3:])
    assert len(native) == len(gpu) == 49344 and digest(gpu) == ident['gpu_reference_sha256']
    assert native == (A/'raw/guest/oracle.bin').read_bytes() and digest(native) == ident['native_sha256']
    x, y = (struct.unpack('<12336f', b) for b in (native,gpu))
    assert all(math.isfinite(a) and math.isfinite(b) and abs(a-b) <= 1e-5 + 1e-5*abs(b) for a,b in zip(x,y))
    with (P/'raw/observer/native.bin').open('xb') as f: f.write(native)
    return dict(case=archived['id'], seed=149, rows=24, activation_sha256=digest(arrays[0]),
                operand_sha256=[digest(a) for a in arrays[:3]], historical_149_ln_cases_checked=len(historical),
                historical_512_ln_slices_checked=(len(old_ln)-len(arrays[0]))//2048+1,
                executable_sha256=digest(elf), text_segment_sha256=digest(elf[exe]),
                load_layout_equal_to_historical=True, exact_elf_reconstruction_from_frozen_operand_bytes=True,
                x_w_bias_vaddrs=ident['x_w_bias_vaddrs'], workspace_vaddr=ident['workspace_vaddr'],
                workload_vaddr=ident['workload_vaddr'], marker_vaddrs=[ident[k] for k in ('pass1_pc','row_pc','pass2_pc')],
                native_bytes=len(native), native_sha256=digest(native), gpu_reference_sha256=digest(gpu),
                native_to_capture_max_abs_error=max(abs(a-b) for a,b in zip(x,y)))


def archive():
    d = A/'raw/sq23'
    stats, = stat_block(d/'stats.txt')
    hi, ticks, cycles = map(lambda k:int(stats[k]), ('finalTick','simTicks','system.cpu.numCycles'))
    lo = hi-ticks
    assert ticks == 500*cycles and lo > 0
    log = (d/'gem5.log').read_text()
    assert [int(x) for x in re.findall(r'Entering event queue @ (\d+)', log)] == [0,lo]
    old_assert = next(i for i,line in enumerate((A/'tools/roi.py').read_text().splitlines(),1)
                      if 'assert 0<records' in line)
    assert f'roi.py({old_assert}): main' in log and read(d/'receipt.json')['returncode'] == 1
    assert (d/'output.bin').stat().st_size == 0
    n = 0; last, last_q = lo, lo
    for row in detail_rows(d/'roi_trace.bin.gz'):
        assert row[0] >= last
        if row[-1] == ord('Q'):
            assert row[0] == last_q + 500
            last_q = row[0]
        n += 1; last = row[0]
    cutoff = min(last_q, last-500)
    ref = read(A/'derived/summary.json')['q_results'][0]['trace']
    assert n == ref['records_on_disk'] == read(A/'ROUND_LOCK.json')['max_trace_records_per_q']
    assert cutoff == ref['last_complete_prefix_sample_tick']
    ident = read(A/'raw/guest/identity.json')
    marks = [ident[k] for k in ('pass1_pc','row_pc','pass2_pc')]
    args = [P/'raw/observer/test_stream', d/'roi_trace.bin.gz', str(cutoff), *marks, '23', P/'derived']
    run = subprocess.run(args, cwd=P, check=True, text=True, stdout=subprocess.PIPE)
    (P/'derived/offline_test.log').write_text(run.stdout)
    vals = metrics(P/'derived/offline_disabled.csv')
    assert vals['aggregate_errors'] == 1 # expected only: archive is censored before all 50 markers
    cpp_to_ref = dict(samples='complete_prefix_cycles', sq_full='post_tick_sq_full_samples',
        head_unready='post_tick_rob_nonempty_head_unready_samples', load_head_unready='post_tick_rob_nonempty_load_head_unready_samples',
        cache_blocked='post_tick_lsq_cache_blocked_flag_samples', zero_retire='zero_retire_trace_samples',
        zero_retire_and_full='zero_retire_and_post_tick_sq_full_samples',
        zero_retire_and_head_unready='zero_retire_and_post_tick_rob_head_unready_samples',
        matched='matched_accept_receipt', receipt_without_roi_accept='receipt_without_observed_accept',
        pending_at_roi_end='accepts_without_receipt_at_prefix_cut')
    for k,key in cpp_to_ref.items(): assert vals[k] == ref[key], (k,vals[k],ref[key])
    for k,v in ref['event_count_by_kind'].items(): assert vals[f'event.{k}'] == v
    for m,k in [('occupied','post_tick_sq_occupancy_hist'),('writeback_eligible','post_tick_stores_to_wb_hist')]:
        assert {str(i):vals[f'{m}.{i}'] for i in range(24) if vals[f'{m}.{i}']} == ref[k]
    with (A/'derived/sq23_markers.csv').open() as f:
        archived_markers = [int(r['tick']) for r in csv.DictReader(f) if r['kind']=='retired call-store µop']
    assert [v for k,v in vals.items() if k.startswith('marker.')] == archived_markers
    for tag,v in ref['matched_latency_by_cache_class_cycles'].items():
        key = f'latency.{tag}.'
        assert (vals[key+'count'], vals[key+'min_ticks']/500, vals[key+'max_ticks']/500) == (v['n'],v['min'],v['max'])
    return dict(archive_output_parity=False, archived_roi_begin=lo, archived_roi_end=hi, archived_roi_cycles=cycles,
                records_on_disk=n, raw_last_tick=last, conservative_prefix_end=cutoff, prefix_cycles=vals['samples'],
                prefix_fraction=vals['samples']/cycles, marker_count=len(archived_markers),
                paired_receipts=vals['matched'], pending_at_cut=vals['pending_at_roi_end'],
                replay_counts_match_archive=True, gzip_modes_match=True, archive_trace_sha256=sha(d/'roi_trace.bin.gz'))


if __name__ == '__main__':
    old, heldout = verify_manifests()
    a = archive()
    native = layout()
    save(P/'derived/preflight.json', dict(admission_manifest_files_verified=old, heldout_manifest_files_verified=heldout,
                                         archive=a, binary_layout=native))
    print(f'Offline archived prefix verified: {a["prefix_cycles"]} cycles, {a["paired_receipts"]} pairs; fresh native parity verified')
