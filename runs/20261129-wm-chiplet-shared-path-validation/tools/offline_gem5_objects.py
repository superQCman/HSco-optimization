"""Initialize public ISA/decoder/TAGE objects once. No CPU or simulated ticks."""
import ctypes
from pathlib import Path
import sys
import m5
from m5.objects import Root,SrcClockDomain,TAGE,TAGEBase,VoltageDomain,X86Decoder,X86ISA

def main():
    so,macros,text,base,record_dir,ops,branches=sys.argv[1:]
    root=Root(full_system=False)
    root.offline_decoder=X86Decoder()
    root.offline_isa=X86ISA()
    root.btb_clock=SrcClockDomain(clock="2GHz",voltage_domain=VoltageDomain())
    root.offline_tage=TAGE(numThreads=1,instShiftAmt=0,tage=TAGEBase(instShiftAmt=0,speculativeHistUpdate=False))
    root.offline_tage.btb.clk_domain=root.btb_clock
    m5.instantiate()
    assert m5.curTick()==0
    fn=ctypes.CDLL(so).decode_sequence
    fn.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.c_uint64,ctypes.c_char_p,ctypes.c_uint,ctypes.c_uint]
    fn.restype=ctypes.c_int
    assert fn(macros.encode(),text.encode(),int(base),record_dir.encode(),int(ops),int(branches))>0
    assert m5.curTick()==0
    print("Decoder and sequential predictor only, zero simulated ticks and no CPU SimObject.",flush=True)
if __name__=="__m5_main__":
    main()

