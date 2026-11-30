"""Generate only allowed ELF inputs; CPU comparison outputs never enter the ELF."""
import hashlib
import json
from pathlib import Path

F = Path(__file__).resolve().parent
S = F / 'raw/source'
BUILD = F / 'build'


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def write(path, content):
    with path.open('x') as f:
        f.write(content)


def main():
    c = json.loads((S/'capture.json').read_bytes())
    assert c['comparison']['pass'] and c['comparison']['bitwise_rollout_match']
    assert [x['event_id'] for x in c['pitch']] == list(range(36))
    source = {int(i): t for i, t in c['tensors'].items()}
    symbols = {'payload_obs': (1,'inputs',0), 'scale_30': (30,'inputs',0), 'bias_34': (34,'inputs',0)}
    for op in (6,10,21,25):
        symbols[f'ln_w_{op}'] = (op,'inputs',1)
        symbols[f'ln_b_{op}'] = (op,'inputs',2)
    for op in (5,9,20,24,28):
        symbols[f'bias_{op}'] = (op,'inputs',0)
        symbols[f'weight_{op}'] = (op-1,'inputs',0) # Original contiguous weights for CPU-created transpose views.
        symbols[f'ret_{op}'] = (op,'outputs',0)
    asm = ['.section .rodata']
    declarations = []
    manifest = {}
    for name, (event, where, idx) in symbols.items():
        spec = source[event][where][idx]
        path = S/(spec['sha256']+'.bin')
        typ = 'int64_t' if name in ('scale_30', 'bias_34') else 'float'
        dtype = {'int64_t':'torch.int64', 'float':'torch.float32'}[typ]
        assert sha(path.read_bytes()) == spec['sha256'] and spec['dtype']==dtype
        asm.extend(['.balign 64', f'.global {name}', f'.type {name},@object', f'{name}:',
                    f'    .incbin "{path}"', f'.size {name}, .-{name}'])
        declarations.append(f'extern const {typ} {name}[];')
        manifest[name] = {'source_event': event, 'source_position': [where,idx], **spec,
                          'kind': ('external_NPU_return' if name.startswith('ret_') else
                                   'external_observation' if name=='payload_obs' else 'checkpoint_parameter')}
    assert len(manifest)==26
    BUILD.mkdir(exist_ok=False)
    asm.append('.section .note.GNU-stack,"",@progbits')
    write(BUILD/'payload.S','\n'.join(asm)+'\n')
    write(BUILD/'payload.h','\n'.join(declarations)+'\n')
    write(BUILD/'ELF_INPUTS.json',json.dumps(manifest,indent=2)+'\n')


if __name__=='__main__':
    main()
