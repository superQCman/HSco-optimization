"""Preserve the exact row-state first-ROI ELF text and addresses; change only first operands and table extent."""
import hashlib
import json
import math
import re
import struct
import subprocess
from pathlib import Path

P = Path(__file__).resolve().parents[1]
RUNS = P.parents[1]
HIST = RUNS / '20261129-wm-chiplet-cpu-fusion-row-state'
RAW = P / 'raw/capture/149'
D = P / 'raw/guest'

def read(path): return json.loads(path.read_text())
def sha(data): return hashlib.sha256(data).hexdigest()
def run(*args): return subprocess.run(args, check=True, stdout=subprocess.PIPE).stdout

def main():
    case, = read(RAW / 'cases.json')
    assert (case['id'], case['step'], case['rows'], case['first_row']) == ('s0_e66', 0, 24, 0)
    identity = read(RAW / 'identity.json')
    assert identity['seed'] == 149 and identity['pass']['bitwise_rollout_match']
    arrays = [(RAW / a['name']).read_bytes() for a in case['files']]
    assert [len(a) for a in arrays] == [49152,2048,2048,49152,96,96]
    assert all(sha(a) == z['sha256'] for a,z in zip(arrays,case['files']))
    old = [a for a in read(HIST/'raw/P2/149/cases.json') if a['family'].startswith('ln')]
    first = read(HIST/'raw/P2/149/factorial_source.json')
    previous = {a['id']:a['files'][0]['sha256'] for a in old}
    previous[first['id'] + '_full'] = first['files'][0]['sha256']
    assert case['id'] not in previous and sha(arrays[0]) not in previous.values()
    # Verify distinct activation bytes even against any 24-row slice of the older complete 512-row operand.
    full = (HIST/'raw/P2/149/s0_e201_0.bin').read_bytes()
    assert sha(full) == previous['s0_e201'] and all(arrays[0] != full[i:i+49152] for i in range(0,len(full)-49152+1,2048))
    src = HIST/'raw/P4/factorial/n24/walker'
    elf = src.read_bytes()
    symbols = {s[2]:int(s[0],16) for line in run('nm','-n',src).decode().splitlines() if len(s := line.split()) == 3}
    assert elf[:6] == b'\x7fELF\x02\x01'
    base, = struct.unpack_from('<Q',elf,32)
    stride,count = struct.unpack_from('<HH',elf,54)
    segments = [struct.unpack_from('<II6Q',elf,base+i*stride) for i in range(count)]
    def off(va, n):
        seg, = [s for s in segments if s[0]==1 and s[1]==4 and s[3]<=va and va+n<=s[3]+s[5]]
        return seg[2]+va-seg[3]
    table = off(symbols['workload'],64)
    addresses = [symbols[f"v_{first['id']}_{i}"] for i in range(3)]
    assert struct.unpack_from('<QQQIIQ',elf,table) == (*addresses,24,1,0)
    out = bytearray(elf)
    for va, values, prior in zip(addresses,arrays,first['files']):
        ix = off(va,len(values))
        assert sha(elf[ix:ix+len(values)]) == prior['sha256']
        out[ix:ix+len(values)] = values
    text, = [s for s in segments if s[0] == 1 and s[1] & 1]
    code = slice(text[2],text[2]+text[5]); assert out[code] == elf[code]
    D.mkdir()
    (D/'walker').write_bytes(out); (D/'walker').chmod(0o755)
    (D/'symbols').write_bytes(run('nm','-n',D/'walker'))
    disasm = run('objdump','-dw','-Mintel',D/'walker').decode()
    (D/'disasm').write_text(disasm)
    def calls(fn,target):
        body=disasm.split(f' <{fn}>:\n',1)[1].split('\n\n',1)[0]
        return [int(x,16) for x in re.findall(r'^\s*([0-9a-f]+):[^\n]*\bcall\s+[0-9a-f]+\s+<'+target+'>',body,re.M)]
    rowpc, = calls('evaluate','layernorm_row'); pass1,pass2 = calls('run_guest','evaluate')
    native = run(D/'walker'); gpu = b''.join(arrays[3:]); assert len(native) == len(gpu) == 24*514*4
    x,y = (struct.unpack('<12336f',b) for b in (native,gpu))
    assert all(math.isfinite(a) and math.isfinite(b) and abs(a-b)<=1e-5+1e-5*abs(b) for a,b in zip(x,y))
    (D/'oracle.bin').write_bytes(native)
    (D/'identity.json').write_text(json.dumps({
        'seed':149, 'case':case['id'], 'activation_sha256':sha(arrays[0]),
        'previous_149_first_operand_sha256':previous, 'matches_any_24_row_slice_of_prior_512_row_ln':False,
        'observed_event_absent_from_previous_149_case_list':True,
        'executable_sha256':sha(out), 'original_executable':str(src), 'original_executable_sha256':sha(elf),
        'text_segment_sha256':sha(out[code]), 'x_w_bias_vaddrs':list(map(hex,addresses)),
        'workspace_vaddr':hex(symbols['region_output']), 'workload_vaddr':hex(symbols['workload']),
        'workload_table_unchanged':True, 'pass1_pc':hex(pass1), 'row_pc':hex(rowpc), 'pass2_pc':hex(pass2),
        'gpu_reference_sha256':sha(gpu), 'native_sha256':sha(native), 'native_output_bytes':len(native),
        'cpu_gpu_max_abs_error':max(abs(a-b) for a,b in zip(x,y)), 'atol':1e-5, 'rtol':1e-5,
    },indent=2)+'\n')

if __name__ == '__main__': main()
