#!/usr/bin/env python3
"""Give each Nsight application replay pass an independent evidence directory."""

import os
import runpy
import sys
from pathlib import Path


output_index = sys.argv.index("--output") + 1
base = Path(sys.argv[output_index])
sys.argv[output_index] = str(base / f"process-{os.getpid()}")
runpy.run_path(str(Path(__file__).with_name("l1_episode.py")), run_name="__main__")
