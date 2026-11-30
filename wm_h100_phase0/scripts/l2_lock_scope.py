#!/usr/bin/env python3
"""Apply the upstream VAE pin repair and scope dependencies to CUDA 12.8."""

import difflib
import re
import sys
from pathlib import Path


def main():
    source = Path(sys.argv[1])
    patch = Path(sys.argv[2])
    patches = []
    registry_relative = "cosmos_predict2/_src/imaginaire/utils/checkpoint_db.py"
    registry = source / registry_relative
    original_registry = registry.read_text()
    old_pin = 'revision="6787e176dce74a101d922174a95dba29fa5f0c55",'
    new_pin = 'revision="f176dc95b4a70f53ce01c4b302851595e7322b00",'
    if original_registry.count(old_pin) != 1:
        raise ValueError("Unexpected WorldCache Wan2.1 VAE checkpoint registry")
    fixed_registry = original_registry.replace(old_pin, new_pin)
    registry.write_text(fixed_registry)
    patch.with_name("upstream_vae_revision.patch").write_text("".join(
        difflib.unified_diff(original_registry.splitlines(True), fixed_registry.splitlines(True),
                             fromfile=f"a/{registry_relative}", tofile=f"b/{registry_relative}")
    ))

    wheels = dict(option.split("=", 1) for option in sys.argv[3:])
    for relative in ("pyproject.toml", "packages/cosmos-oss/pyproject.toml"):
        path = source / relative
        original = path.read_text()
        restricted = original
        if relative == "pyproject.toml":
            restricted = restricted.replace('requires-python = ">=3.10"', 'requires-python = ">=3.10,<3.11"')
            restricted = restricted.replace('[tool.uv]\n', '[tool.uv]\nenvironments = ["sys_platform == \'linux\' and platform_machine == \'x86_64\'"]\n')
            restricted = re.sub(r'^cu130 = .*\n', '', restricted, flags=re.M)
        else:
            restricted = re.sub(r'^cu130_torch29 = \[\n.*?^\]\n', '', restricted, flags=re.M | re.S)
            restricted = re.sub(r'^  \{ index = "cosmos-cu130-torch29".*\n', '', restricted, flags=re.M)
            restricted = re.sub(r'^\[\[tool\.uv\.index\]\]\nname = "cosmos-cu130-torch29"\n[^\n]*\n[^\n]*\n', '', restricted, flags=re.M)
            for name, wheel in wheels.items():
                restricted, changes = re.subn(rf'^{re.escape(name)} = \[\n.*?^\]\n',
                                              f'{name} = {{ path = "{wheel}" }}\n',
                                              restricted, flags=re.M | re.S)
                if changes != 1:
                    raise ValueError(f"Unexpected NVIDIA source definition for {name}")
        restricted = re.sub(r'^conflicts = \[\n.*?^\]\n', '', restricted, flags=re.M | re.S)
        if restricted == original or 'cu130_torch29' in restricted or 'cosmos-cu130-torch29' in restricted:
            raise ValueError(f"Unexpected WorldCache dependency metadata layout: {relative}")
        path.write_text(restricted)
        patches += difflib.unified_diff(original.splitlines(True), restricted.splitlines(True),
                                        fromfile=f"a/{relative}", tofile=f"b/{relative}")
    patch.write_text("".join(patches))


if __name__ == "__main__":
    main()
