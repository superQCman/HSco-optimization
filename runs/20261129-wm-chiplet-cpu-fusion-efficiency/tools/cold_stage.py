"""Rebuild a canonical functional template by running the archived extract/decode/encode entry points."""
import importlib.util
import runpy
import sys
from ctx import *
name,stage=sys.argv[1:]
assert name in ("cal_ln","cal_mul") and stage in ("guest","qemu","decode","encode")
build=TMP/"cold"
spec=importlib.util.spec_from_file_location("paths",OLD/"tools/paths.py")
p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p);sys.modules["paths"]=p
p.RUN=build;p.RAW=build/"raw/P4";p.OUT=build/"derived";p.WORK=build/"runtime/work";p.CONF=build/"configs"
sys.argv=([str(OLD/"tools/prepare_guests.py"),name] if stage=="guest" else [str(OLD/"tools/model.py"),stage,name])
runpy.run_path(sys.argv[0],run_name="__main__")
