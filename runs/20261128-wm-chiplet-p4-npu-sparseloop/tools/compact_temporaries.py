"""Release repeatable build intermediates from the two completed local builds."""
from common import RUN, sha, write

def main():
    accumulated={}
    targets={
        "timeloop-mapper-build":"timeloop-mapper",
        "timeloop-opt-build":"timeloop-model",
    }
    for folder,exe in targets.items():
        scratch=RUN/"runtime/work"/folder/"build"
        assert scratch.is_dir() and not scratch.is_symlink()
        artifacts=[scratch/exe,scratch/"libtimeloop-model.so"]
        identity={p.name:sha(p) for p in artifacts}
        objects=[p for p in scratch.rglob("*") if p.suffix in (".o",".os")
                 and p.is_file() and not p.is_symlink()]
        released=sum(p.stat().st_blocks*512 for p in objects)
        for p in objects:
            p.unlink()
        assert all(sha(p)==identity[p.name] for p in artifacts)
        accumulated[folder]={"generated_objects_removed":len(objects),
                             "bytes_released":released,"retained_executables":identity}
    write(RUN/"derived/TEMP_BUILD_CLEANUP.json",accumulated)
    print(accumulated)

if __name__=="__main__":
    main()

