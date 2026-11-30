"""Unpack the fixed upstream CMake dependencies under the current run."""
import tarfile
from common import *

ARCHIVES={
    "ramulator2-v2.0a":"https://github.com/CMU-SAFARI/ramulator2/releases/tag/v2.0a",
    "yaml-cpp":"https://github.com/jbeder/yaml-cpp/tree/yaml-cpp-0.7.0",
    "spdlog":"https://github.com/gabime/spdlog/tree/v1.11.0",
    "argparse":"https://github.com/p-ranav/argparse/tree/v2.9",
}

def unpack(archive,target):
    target.mkdir(parents=True)
    with tarfile.open(archive,"r:gz") as source:
        records=source.getmembers()
        assert sum(p.size for p in records)<64*1024**2
        tops={Path(m.name).parts[0] for m in records}
        assert len(tops)==1
        for member in records:
            p=Path(member.name)
            assert not p.is_absolute() and ".." not in p.parts
            to=target.joinpath(*p.parts[1:])
            if member.isdir():
                to.mkdir(parents=True,exist_ok=True)
            elif member.isfile():
                to.parent.mkdir(parents=True,exist_ok=True)
                with source.extractfile(member) as fd:
                    to.write_bytes(fd.read())
            else:
                raise ValueError(member.name)

def main():
    top=WORK/"ramulator2-src"
    out={}
    files=[WORK/f"{n}.tar.gz" for n in ARCHIVES]
    assert sum(p.stat().st_size for p in files)<read(CONF/"ROUND_GATE.json")["queue_budgets"]["backend"]["compressed_bytes"]
    for name,url in ARCHIVES.items():
        p=WORK/f"{name}.tar.gz"
        target=top if name=="ramulator2-v2.0a" else top/"ext"/name
        unpack(p,target)
        out[name]={"sha256":digest(p),"bytes":p.stat().st_size,"url":url}
    write(RUN/"environment/ramulator_source.json",out)
    print("Four public tarball hashes locked; CMake can use the pinned local copies.")

if __name__=="__main__":
    main()

