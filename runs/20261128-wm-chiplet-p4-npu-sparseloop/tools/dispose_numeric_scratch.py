"""Remove this run's temporary numeric operands and leave a hash-only audit."""
from common import RUN, sha, write

def main():
    scratch = RUN/"runtime/work/tail_values"
    expected = {"a.f32","b.f32","bias.f32","gpu_y.f32","dma_input.memh",
                "a.memh","b.memh","bias.memh","rtl_y.memh","dma_output.memh"}
    files = set(scratch.iterdir())
    assert {p.name for p in files}==expected and all(p.is_file() and not p.is_symlink() for p in files)
    record = {p.name:sha(p) for p in sorted(files)}
    for p in sorted(files):
        p.unlink()
    scratch.rmdir()
    write(RUN/"derived/EPHEMERAL_VALUES_CLEANUP.json",{"removed_only_own_temporary_inputs":record})
    print("Removed 10 private temporary payload representations from this run.")

if __name__ == "__main__":
    main()

