"""Install the reviewed public components into a private, run-local sysroot."""
import subprocess
import tarfile
import zipfile

from common import RUN, sha, read, write

def main():
    archive_dir = RUN / "sources"
    vendor = archive_dir / "vendor"
    vendor.mkdir()
    archives = read(archive_dir / "DOWNLOADS_AUTHORIZED.json")
    for entry in archives.values():
        assert sha(archive_dir / entry["path"]) == entry["sha256"]
    deb = archive_dir / archives["iverilog"]["path"]
    local = vendor / "iverilog"
    subprocess.run(["dpkg-deb", "-x", str(deb), str(local)], check=True)
    hf = vendor / "HardFloat-1"
    with zipfile.ZipFile(archive_dir / archives["HardFloat"]["path"]) as src:
        for entry in src.infolist():
            if entry.is_dir():
                continue
            p = Path(entry.filename)
            if p.parts[:2] == ("HardFloat-1", "source") or p.name.lower().startswith(("copying", "license")):
                assert p.parts[0] == hf.name and ".." not in p.parts and not p.is_absolute()
                target = vendor / p
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(src.read(entry))
    vt = vendor / "verilog-axi"
    vt.mkdir()
    needed = ["COPYING", "rtl/axi_dma.v", "rtl/axi_dma_rd.v", "rtl/axi_dma_wr.v", "rtl/axi_ram.v"]
    with tarfile.open(archive_dir / archives["verilog-axi"]["path"], "r:gz") as src:
        prefix = src.getmembers()[0].name.rstrip("/")
        for name in needed:
            member = src.getmember(prefix + "/" + name)
            assert member.isfile() and member.size < 200000
            (vt / Path(name).name).write_bytes(src.extractfile(member).read())
    artifacts = [p for d in (hf, vt) for p in d.rglob("*") if p.is_file()]
    artifacts += [local / "usr/bin/iverilog", local / "usr/bin/vvp"]
    write(archive_dir / "BACKENDS.json", {
        "upstream_axi_archive_root": prefix,
        "pins": {str(p.relative_to(RUN)): sha(p) for p in sorted(artifacts)},
        "mode": "Local package extraction and two unmodified upstream RTL components."
    })
    print("HardFloat files", len(list(hf.rglob("*.v"))), "AXI revision", prefix)

if __name__ == "__main__":
    from pathlib import Path
    main()

