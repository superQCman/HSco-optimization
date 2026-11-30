"""Generate CPU-local FP32 math code from installed libdevice. Offline, no target data."""
import re,subprocess,sys
from pathlib import Path
P=Path(__file__).resolve().parent
lib='/usr/local/cuda-12.8/nvvm/libdevice/libdevice.10.bc'
functions=['expf','logf','log1pf','tanhf']
s=subprocess.check_output(['llvm-extract-18','--recursive',*[f'--func=__nv_{f}' for f in functions],'-S',lib,'-o','-'],text=True)
s=re.sub(r'^target (datalayout|triple) = .*\n','',s,flags=re.M)
s=re.sub(r'(%\d+) = call i32 @__nvvm_reflect\(ptr @\.str\) #4',r'\1 = add i32 0, 0',s)
s=re.sub(r'call float asm "rcp\.approx\.ftz\.f32 [^"]*", "=f,f"\(float (%\d+)\) #5, !srcloc !\d+',r'fdiv float 1.000000e+00, \1',s)
s=s.replace('@llvm.nvvm.','@sf_');s=re.sub(r'@sf_([.a-z0-9_]+)',lambda m:'@sf_'+m[1].replace('.','_'),s)
assert 'call float asm' not in s and 'call i32 @__nvvm_reflect' not in s
(P/'cpu.ll').write_text(s)
subprocess.run(['clang-18','-Wno-override-module','-O3','-mfma','-fPIC','-c',str(P/'cpu.ll'),'-o',str(P/'cpu.o')],check=True)
rng=(P.parents[1]/'rng/walker_rng.cpp').read_text().replace('namespace {','extern "C" float __nv_logf(float);\nextern "C" float walker_turn_sin(float);\nextern "C" float walker_turn_cos(float);\nnamespace {',1).replace('std::log(','__nv_logf(').replace('std::sin(phase)','walker_turn_sin(phase)').replace('std::cos(phase)','walker_turn_cos(phase)')
(P/'rng_refined.cpp').write_text(rng)
subprocess.run(['g++','-O3','-std=c++17','-fPIC','-mfma','-ffp-contract=off','-shared',str(P/'cpu.o'),str(P/'native_ops.cpp'),str(P/'rng_refined.cpp'),'-Wl,-z,defs','-lm','-o',str(P/'libwalker_rng.so')],check=True)
