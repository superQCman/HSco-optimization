"""CPU-only sampler for pinned Torch 2.7.1+cu128 / H100 PCIe Walker RNG calls.

Use Sampler(seed, offset=0).apply(func, args, kwargs) for the four ATen default
operators in OPS. Inputs must already be CPU tensors, and all outputs are CPU.
Factories' original CUDA device keyword is accepted but not acted on. Floating
math is tolerance-matched, not promised bitwise. See build.sh for the C++ library.
"""
import ctypes as C
from functools import lru_cache
import math
import operator
from pathlib import Path
import struct

import torch

OPS = frozenset({"aten.randn.default", "aten.randn_like.default",
                 "aten.exponential_.default", "aten.randperm.default"})
_UINT64_MAX = (1 << 64) - 1
# H100 PCIe device properties: 114 SMs, 2048 resident threads/SM.
H100_MAX_BLOCKS = 114 * (2048 // 256)


@lru_cache(maxsize=1)
def _library():
    lib = C.CDLL(str(Path(__file__).resolve().with_name("libwalker_rng.so")))
    lib.walker_fill.argtypes = [C.c_void_p, C.c_uint64, C.c_uint64, C.c_uint64,
                                C.c_uint32, C.c_bool, C.c_float]
    lib.walker_fill.restype = C.c_uint64
    lib.walker_randperm5.argtypes = [C.c_void_p, C.c_uint64, C.c_uint64]
    lib.walker_randperm5.restype = C.c_uint32
    return lib


class Sampler:
    def __init__(self, seed, offset=0, *, max_blocks=H100_MAX_BLOCKS):
        seed, offset, max_blocks = map(operator.index, (seed, offset, max_blocks))
        if not -(1 << 63) <= seed <= _UINT64_MAX:
            raise ValueError("seed out of Torch's 64-bit range")
        if not 0 <= offset <= _UINT64_MAX or offset % 4:
            raise ValueError("offset must be an unsigned multiple of four")
        if not 0 < max_blocks < (1 << 32):
            raise ValueError("invalid maximum block count")
        self.seed = seed & _UINT64_MAX
        self.offset = offset
        self.max_blocks = max_blocks
        self._lib = _library()
        self.last_tie_islands = None

    def get_state(self):
        """Return Torch CUDA's little-endian seed/offset representation on CPU."""
        return torch.tensor(list(struct.pack("<QQ", self.seed, self.offset)), dtype=torch.uint8, device="cpu")

    def _bounded(self, increment):
        if self.offset + increment > _UINT64_MAX:
            raise OverflowError("Philox state would exceed supported uint64 offset")

    def _fill(self, out, exp=False, rate=1.0):
        if out.device.type != "cpu" or out.dtype != torch.float32 or out.layout != torch.strided:
            raise NotImplementedError("expected CPU strided float32 tensor")
        n = out.numel()
        if n == 0:
            return out
        if n >= (1 << 31) or sum((s - 1) * d for s, d in zip(out.shape, out.stride())) * 4 >= (1 << 31) - 1:
            raise NotImplementedError("TensorIterator 32-bit splitting not covered")
        grid = min((n + 255) // 256, self.max_blocks)
        self._bounded(4 * ((n - 1) // (256 * grid * 4) + 1))
        # For one output, TensorIterator traverses strides from smallest to
        # largest. Torch empty_like replicates preserve-format allocation.
        order = tuple(sorted(range(out.ndim), key=lambda j: (-out.stride(j), j)))
        physical = out.permute(order)
        # In-place operator must get a real Torch mutation (including version
        # increment), so fill separate storage irrespective of contiguity.
        packed = physical if not exp and physical.is_contiguous() else torch.empty(physical.shape, dtype=torch.float32, device="cpu")
        if exp and torch._debug_has_internal_overlap(out) == 1:
            raise RuntimeError("unsupported internal overlap in exponential_ destination")
        increment = self._lib.walker_fill(packed.data_ptr(), n, self.seed, self.offset,
                                          self.max_blocks, exp, rate)
        if packed is not physical:
            physical.copy_(packed)
        self.offset += increment
        return out

    def apply(self, func, args, kwargs=None):
        """Run a supported ATen call, advancing this sampler only on success."""
        name = str(func)
        kw = dict(kwargs or {})
        if name not in OPS:
            raise NotImplementedError(name)
        self.last_tie_islands = None
        if name == "aten.exponential_.default":
            if not 1 <= len(args) <= 2 or kw.pop("generator", None) is not None:
                raise NotImplementedError("expected exponential_ on default stream")
            rate = args[1] if len(args) == 2 else kw.pop("lambd", 1.0)
            if kw or not math.isfinite(rate) or not 0 < C.c_float(rate).value < math.inf:
                raise NotImplementedError("invalid or unsupported exponential_ arguments")
            return self._fill(args[0], exp=True, rate=rate)
        if len(args) != 1:
            raise NotImplementedError("expected one positional tensor / size / n")
        kw.pop("device", None)
        if kw.pop("pin_memory", None) not in (None, False):
            raise NotImplementedError("pin_memory not supported")
        if kw.get("layout") not in (None, torch.strided):
            raise NotImplementedError("only strided tensors are supported")
        if name == "aten.randn_like.default":
            if args[0].device.type != "cpu":
                raise ValueError("randn_like input must be CPU")
            return self._fill(torch.empty_like(args[0], device="cpu", **kw))
        if name == "aten.randn.default":
            return self._fill(torch.empty(args[0], device="cpu", **kw))
        n = operator.index(args[0])
        dtype = kw.pop("dtype", None)
        kw.pop("layout", None)
        if n != 5 or dtype not in (None, torch.int64) or kw:
            raise NotImplementedError("only Walker randperm(5), int64, is supported")
        self._bounded(12)
        out = torch.empty(5, dtype=torch.int64, device="cpu")
        self.last_tie_islands = self._lib.walker_randperm5(out.data_ptr(), self.seed, self.offset)
        self.offset += 12
        return out
