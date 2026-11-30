// Offline exercise of the identical accumulator and gzip sink used by the gem5 DSO.
#include <cassert>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>

#include "sq_stream.hh"

using namespace sqprobe;

int main(int argc, char **argv) {
    if (argc != 8) return 2;
    const uint64_t end = std::stoull(argv[2]);
    const auto p1 = std::stoull(argv[3], nullptr, 16), row = std::stoull(argv[4], nullptr, 16);
    const auto p2 = std::stoull(argv[5], nullptr, 16);
    const unsigned q = std::stoul(argv[6]);
    const std::filesystem::path d(argv[7]);
    const auto f = gzopen(argv[1], "rb"); assert(f);
    Row r;
    assert(gzread(f, &r, sizeof(r)) == sizeof(r) && r.kind == 'B');
    const uint64_t begin = r.tick;
    const auto cappedPath = (d/"offline_prefix.bin.gz").string();
    Stream off(q, 5, begin, 500, p1, row, p2, "", 0);
    Stream cap(q, 5, begin, 500, p1, row, p2, cappedPath.c_str(), 3);
    Stream badOpen(q, 5, begin, 500, p1, row, p2, "/dev/null/not_a_file", 3);
    Stream badWrite(q, 5, begin, 500, p1, row, p2, "/dev/full", 3);
    int result = sizeof(r);
    do {
        if (r.tick > end) break;
        for (auto *s : {&off, &cap, &badOpen, &badWrite})
            s->add(r, (r.kind == 'H' || r.kind == 'M' || r.kind == 'A') ? r.request : 0, q-r.sq);
    } while ((result = gzread(f, &r, sizeof(r))) == sizeof(r));
    assert(result == 0 || result == sizeof(r));
    assert(gzclose(f) == Z_OK);
    std::string first;
    auto read = [](const auto &p) {
        std::ifstream f(p);
        return std::string(std::istreambuf_iterator<char>(f), {});
    };
    for (auto &[s, name] : {std::pair{&off,"disabled"}, std::pair{&cap,"capped"},
                           std::pair{&badOpen,"bad_open"}, std::pair{&badWrite,"bad_write"}}) {
        assert(s->counts.errors == 0);
        s->trace.close();
        const auto p = d/(std::string("offline_") + name + ".csv");
        assert(s->counts.save(p.c_str(), end));
        if (first.empty()) first = read(p);
        else assert(first == read(p));
    }
    assert(off.trace.status == Prefix::Disabled && off.trace.records == 0);
    assert(cap.trace.status == Prefix::Capped && cap.trace.records == 3);
    assert(badOpen.trace.status == Prefix::IOError && badOpen.trace.records == 0);
    assert(badWrite.trace.status == Prefix::IOError);
    auto capReader = gzopen(cappedPath.c_str(), "rb"); assert(capReader);
    for (int i = 0; i < 3; ++i) assert(gzread(capReader, &r, sizeof(r)) == sizeof(r));
    assert(gzread(capReader, &r, sizeof(r)) == 0 && gzclose(capReader) == Z_OK);
    std::cout << "archive replay: disabled, cap=3, open failure, and buffered write/close failure produce identical counts\n";

    // A one-record stream at its exact limit is complete, not censored.
    Prefix complete((d/"offline_exact_limit.gz").c_str(), 1);
    complete.add(r); complete.close();
    assert(complete.status == Prefix::Complete && complete.records == 1);

    // Explicit map-overflow quality flag; never allocate per event from an unbounded stream.
    Counts bounded(q, 5, 0, 1, p1, row, p2);
    r = {1, 1, 1, 0, 4, 1, 0, 'H'};
    for (unsigned i = 1; i <= Counts::maxPending+1; ++i) bounded.note(r, i);
    assert(bounded.live.size() == Counts::maxPending && bounded.overflow == 1 && bounded.errors == 1);
    r = {2, 1, 2, 0, 4, 1, 0, 'A'};
    bounded.note(r, 1);
    assert(bounded.mismatch == 1 && bounded.errors == 2 && bounded.matched == 0);
    std::cout << "exact limit and bounded pairing diagnostic tests passed\n";
}
