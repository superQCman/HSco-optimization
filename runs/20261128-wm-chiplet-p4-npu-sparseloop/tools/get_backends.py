"""Fetch bounded, public source archives without installing packages."""
import subprocess
import sys
from common import RUN, read, sha, write

def main():
    config = read(RUN / "configs/BACKEND_BUDGET_LOCK.json")
    files = {"iverilog": "iverilog-focal.deb", "HardFloat": "HardFloat-1.zip", "verilog-axi": "verilog-axi.tar.gz"}
    cap = str(config["caps"]["per_archive_bytes"])
    results = {}
    for item in config["artifacts"]:
        name = item["name"]
        path = RUN / "sources" / files[name]
        assert not path.exists(), path
        argv = ["prlimit", "--fsize=" + cap, "--", "curl", "-q", "--proto", "=https", "--silent",
                "--show-error", "--fail", "--location", "--max-filesize", cap,
                "--write-out", "%{http_code} bytes=%{size_download}\\n", "-o", str(path), item["url"]]
        print(argv, flush=True)
        p = subprocess.run(argv, capture_output=True, text=True, check=False)
        print(p.stdout.strip(), p.stderr.strip(), flush=True)
        result = {"exit_code": p.returncode, "http": p.stdout.strip().split(" ")[0],
                  "path": path.name if p.returncode == 0 else None}
        if p.returncode == 0:
            result["sha256"] = sha(path)
            if item.get("sha256"):
                assert result["sha256"] == item["sha256"], item
        results[name] = result
    manifest = "DOWNLOADS.json" if len(sys.argv) == 1 else "DOWNLOADS_AUTHORIZED.json"
    write(RUN / "sources" / manifest, results)

if __name__ == "__main__":
    main()

