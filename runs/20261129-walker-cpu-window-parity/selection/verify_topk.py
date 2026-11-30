"""Replay archived CUDA outputs on CPU, independently of source capture and GPU."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

import numpy as np
import torch
from torch.utils._python_dispatch import TorchDispatchMode

from walker_topk import topk

HERE = Path(__file__).resolve().parent
ATEN_TOPK = torch.ops.aten.topk.default


def same_bits(self, other):
    return self.shape == other.shape and self.dtype == other.dtype and self.tobytes() == other.tobytes()


def numpy_outputs(result):
    return tuple(x.detach().numpy() for x in result)


def output_checks(ref, result):
    return dict(values_exact=same_bits(ref[0], result[0]), indices_exact=same_bits(ref[1], result[1]))


class Redirect(TorchDispatchMode):
    calls = 0

    def __torch_dispatch__(self, func, types, args=(), kwargs=None):
        if func == ATEN_TOPK:
            self.calls += 1
            return topk(args, kwargs or {})
        return func(*args, **(kwargs or {}))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--original', required=True, type=Path, help='Admission coverage/native_output/events.jsonl')
    args = parser.parse_args()
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    original = {r['event']: r for r in map(json.loads, args.original.open()) if r['name'] == str(ATEN_TOPK)}
    cases = json.loads((HERE/'raw/cases.json').read_bytes())['cases']
    checks, details = [], None
    with np.load(HERE/'raw/topk_raw.npz', allow_pickle=False) as raw:
        for row in cases:
            prefix = row['key']
            scores, source_v, source_i, native_v, native_i = (
                raw[f'{prefix}_{suffix}'] for suffix in ('scores', 'source_v', 'source_i', 'native_v', 'native_i')
            )
            source = (source_v, source_i)
            x = torch.from_numpy(scores.copy())
            assert x.device.type == 'cpu'
            assert hashlib.sha256(scores.tobytes()).hexdigest() == row['input_sha']
            source_sha = hashlib.sha256(source_v.tobytes() + source_i.tobytes()).hexdigest()
            native_sha = hashlib.sha256(native_v.tobytes() + native_i.tobytes()).hexdigest()
            assert source_sha == row['source_sha'] and native_sha == row['native_sha']
            if 'event' in row:
                assert source_sha == original[row['event']]['source_sha']
                assert native_sha == original[row['event']]['native_sha']
            with torch.inference_mode():
                value, index = topk((x, *row['args']), row['kwargs'])
            assert value.shape == index.shape == (64,) and value.stride() == index.stride() == (1,)
            assert value.storage_offset() == index.storage_offset() == 0
            assert value.device.type == index.device.type == 'cpu'
            assert value.dtype == torch.float32 and index.dtype == torch.int64
            assert len(set(index.tolist())) == 64
            assert same_bits(value.numpy(), scores[index.numpy()])
            assert same_bits(x.numpy(), scores)
            ref_check = output_checks(source, numpy_outputs((value, index)))
            native_check = output_checks(source, (native_v, native_i))
            checks.append(dict(key=prefix, kind=row['kind'], step=row.get('step'),
                               native= native_check, cpu_cuda_semantics=ref_check))
            if row.get('event') == 425:
                mismatches = np.flatnonzero(source_i != native_i)
                score_bits = scores.view(np.uint32)
                changed_bits = {int(score_bits[i]) for i in source_i[mismatches]}
                selected_ties = [{
                    'score': float(scores[source_i[mismatches[0]]]),
                    'fp32_bits': f'0x{bits:08x}',
                    'all_input_indices': np.flatnonzero(score_bits == bits).tolist(),
                    'cuda_output_positions': np.flatnonzero(source_v.view(np.uint32) == bits).tolist(),
                } for bits in sorted(changed_bits)]
                cutoff_bits = int(source_v.view(np.uint32)[-1])
                details = dict(event=425, step=0, mismatch_positions=mismatches.tolist(),
                               original_cpu_indices=native_i[mismatches].tolist(),
                               cuda_indices=source_i[mismatches].tolist(),
                               adapter_indices=index.numpy()[mismatches].tolist(),
                               identical_value_bytes=same_bits(source_v, native_v),
                               input_tie_groups=row['input_tie_groups'],
                               changed_tie_groups=selected_ties,
                               cutoff_score=float(source_v[-1]),
                               cutoff_score_bits=f'0x{cutoff_bits:08x}',
                               cutoff_input_indices=np.flatnonzero(score_bits == cutoff_bits).tolist(),
                               source_sha=source_sha, original_cpu_sha=native_sha)
                # Same actual scores through the intended dispatch hook, with
                # kwargs and a logical slice of a strided, offset CPU tensor.
                backing = torch.empty(1025, dtype=torch.float32)
                strided = backing[1::2]
                strided.copy_(x)
                route = Redirect()
                with torch.inference_mode(), route:
                    routed = ATEN_TOPK(strided, k=64, dim=-1, largest=True, sorted=True)
                assert route.calls == 1
                details['dispatch_strided_kwargs'] = output_checks(source, numpy_outputs(routed))
                details['direct_kwargs'] = output_checks(source, numpy_outputs(
                    topk((), dict(self=x, k=64, dim=0, largest=True, sorted=True))))
    assert details is not None and len(checks) == 40
    walk = [c for c in checks if c['kind'] == 'walker119']
    synth = [c for c in checks if c['kind'] == 'independent']
    result = dict(torch=torch.__version__, device='cpu', walker_by_step=dict(Counter(c['step'] for c in walk)),
                  walker_exact=sum(all(c['cpu_cuda_semantics'].values()) for c in walk), walker_cases=len(walk),
                  native_walker_exact=sum(all(c['native'].values()) for c in walk),
                  independent_exact=sum(all(c['cpu_cuda_semantics'].values()) for c in synth), independent_cases=len(synth),
                  event_425=details, cases=checks)
    with args.output.open('x') as f:
        json.dump(result, f, indent=2, allow_nan=False)
        f.write('\n')
    print(json.dumps({k: v for (k, v) in result.items() if k != 'cases'}, sort_keys=True))
    assert result['walker_exact'] == 12 and result['independent_exact'] == 28
    assert all(details['dispatch_strided_kwargs'].values()) and all(details['direct_kwargs'].values())
    for unsupported in ((x, 63), (x.view(2, 256), 64), (x, 64, 1), (x.double(), 64)):
        try:
            topk(unsupported, {})
        except ValueError:
            continue
        raise AssertionError('unsupported configuration accepted')


if __name__ == '__main__':
    main()
