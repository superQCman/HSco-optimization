"""CPU semantics of the pinned PyTorch 2.7.1+cu128 H100 Walker topk path.

The supported ATen schema is topk.default for a single 512-element FP32
slice and k=64. This is a functional implementation, not a timing model.
"""

import numpy as np
import torch


def _select(self, k, dim=-1, largest=True, sorted=True):
    if (not isinstance(self, torch.Tensor) or self.device.type != 'cpu'
            or self.dtype != torch.float32 or self.layout != torch.strided
            or self.shape != (512,) or k != 64 or dim not in (0, -1)):
        raise ValueError('Walker CUDA topk requires a CPU FP32 vector of length 512, k=64, dim=0 or -1')

    bits = self.detach().resolve_neg().numpy().view(np.uint32)
    sign = np.uint32(0x80000000)
    max_key = np.uint32(0xffffffff)
    radix = bits ^ np.where(bits & sign, max_key, sign)

    # sbtopk::gatherTopK uses TopKTypeConfig<float>. The integer threshold is
    # enough to reproduce selection without duplicating the parallel radix passes.
    # The radix selector coalesces NaNs but distinguishes the two signed zeros.
    nan = (bits & np.uint32(0x7fffffff)) > np.uint32(0x7f800000)
    select_keys = np.where(nan, max_key, radix)
    rank = self.numel() - k if largest else k - 1
    cutoff = np.partition(select_keys, rank)[rank]
    better = np.flatnonzero(select_keys > cutoff if largest else select_keys < cutoff)
    at_cutoff = np.flatnonzero(select_keys == cutoff)[:k - better.size]
    # The kernel scans strict winners first, then the first required cutoff ties.
    indices = np.concatenate((better, at_cutoff))

    if sorted:
        # The pinned wheel launches CUB BlockRadixSort. It is stable, treats
        # +/-0 as equal, and orders NaN payloads by their transformed raw bits.
        sort_keys = np.where((bits[indices] & np.uint32(0x7fffffff)) == 0, sign, radix[indices])
        order = np.argsort(~sort_keys if largest else sort_keys, kind='stable')
        indices = indices[order]

    indices = torch.from_numpy(indices.astype(np.int64, copy=False))
    return self.index_select(0, indices), indices


def topk(args, kwargs):
    """Accept aten.topk.default args/kwargs and return CPU (values, int64 indices)."""
    return _select(*args, **kwargs)
