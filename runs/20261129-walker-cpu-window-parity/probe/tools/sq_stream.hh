#pragma once

#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <string>
#include <unordered_map>
#include <zlib.h>

namespace sqprobe {

struct Row {
    uint64_t tick, seq, address, request;
    uint32_t bytes;
    uint16_t sq;
    uint8_t aux;
    char kind;
};
static_assert(sizeof(Row) == 40); // archived little-endian x86 format

// Failure in this sink must never change the stream accumulator or its scheduling.
class Prefix {
    gzFile fp = nullptr;
    uint64_t cap;
  public:
    enum Status { Disabled, Open, Complete, Capped, IOError };
    Status status = Disabled;
    uint64_t records = 0;
    Prefix(const char *path, uint64_t cap) : cap(cap) {
        if (cap) {
            fp = gzopen(path, "wb3");
            status = fp ? Open : IOError;
        }
    }
    Prefix(const Prefix &) = delete;
    ~Prefix() { close(); }
    void add(const Row &row) {
        if (status != Open) return;
        if (records == cap) { status = Capped; return; }
        if (gzwrite(fp, &row, sizeof(row)) != sizeof(row)) { status = IOError; return; }
        ++records;
    }
    void close() {
        if (!fp) return;
        if (gzclose(fp) != Z_OK) status = IOError;
        else if (status == Open) status = Complete;
        fp = nullptr;
    }
};

struct Latency {
    static constexpr size_t bins = 2048;
    std::array<uint64_t, bins + 1> hist{}; // exact cycles < bins; overflow separate
    uint64_t n = 0, sumTicks = 0, minTicks = 0, maxTicks = 0, offGrid = 0;
    void add(uint64_t ticks, uint64_t period) {
        minTicks = n ? std::min(minTicks, ticks) : ticks;
        maxTicks = std::max(maxTicks, ticks);
        ++n;
        sumTicks += ticks;
        if (ticks % period) ++offGrid;
        else ++hist[std::min<uint64_t>(ticks / period, bins)];
    }
};

// Fixed histograms and marker vector, plus at most 256 live accept keys. No per-cycle
// history or growing cache of committed PCs is stored. The key in gem5 is Request*.
struct Counts {
    static constexpr unsigned levels = 256, maxPending = 256;
    unsigned q, width;
    uint64_t begin, period, pass1, rowPc, pass2;
    uint64_t samples = 0, lastSample = 0, errors = 0, retireThisTick = 0;
    uint64_t sqFull = 0, cacheBlocked = 0, headUnready = 0, loadHeadUnready = 0;
    uint64_t zeroRetire = 0, zeroAndFull = 0, zeroAndHead = 0, zeroAndBlocked = 0;
    uint64_t minCredits = levels, riseTicks = 0, fallTicks = 0, creditsGained = 0, creditsConsumed = 0;
    int prevFree = -1;
    unsigned maxLive = 0;
    uint64_t matched = 0, noKey = 0, duplicate = 0, overflow = 0, mismatch = 0;
    std::array<uint64_t, levels> occ{}, wb{}, credits{}, retired{};
    std::array<uint64_t, 128> events{};
    std::array<uint64_t, 50> markers{};
    unsigned markerCount = 0;
    std::unordered_map<uint64_t, Row> live;
    Latency hit, miss;
    Counts(unsigned q, unsigned width, uint64_t begin, uint64_t period,
           uint64_t pass1, uint64_t rowPc, uint64_t pass2)
        : q(q), width(width), begin(begin), period(period), pass1(pass1), rowPc(rowPc), pass2(pass2) {
        live.reserve(maxPending);
    }
    void note(Row &r, uint64_t key, int free = -1) {
        if (unsigned(r.kind) >= events.size()) { ++errors; return; }
        ++events[r.kind];
        if (r.sq > q) ++errors;
        switch (r.kind) {
          case 'B':
            if (r.tick != begin || prevFree != -1 || free < 0 || r.sq + free != q || r.aux > r.sq) ++errors;
            prevFree = free;
            break;
          case 'Q': {
            if (r.tick != begin + (++samples) * period) ++errors;
            lastSample = r.tick;
            if (r.sq > q || free < 0 || unsigned(free) > q || r.sq + free != q || r.aux > r.sq ||
                retireThisTick > width) { ++errors; retireThisTick = 0; break; }
            ++occ[r.sq]; ++wb[r.aux]; ++credits[free]; ++retired[retireThisTick];
            minCredits = std::min<uint64_t>(minCredits, free);
            if (prevFree >= 0 && free > prevFree) { ++riseTicks; creditsGained += free - prevFree; }
            if (prevFree >= 0 && free < prevFree) { ++fallTicks; creditsConsumed += prevFree - free; }
            prevFree = free;
            bool full = !free, block = r.request & 2, unready = r.bytes && !(r.request & 5);
            sqFull += full; cacheBlocked += block; headUnready += unready;
            loadHeadUnready += unready && (r.request & 8);
            const bool zero = retireThisTick == 0;
            zeroRetire += zero; zeroAndFull += zero && full; zeroAndHead += zero && unready;
            zeroAndBlocked += zero && block;
            retireThisTick = 0;
            break;
          }
          case 'C': case 'R':
            ++retireThisTick;
            if (r.aux || r.tick != begin + (samples + 1) * period) ++errors;
            if (r.kind == 'C' && (r.address == pass1 || r.address == rowPc || r.address == pass2)) {
                const uint64_t expect = markerCount == 0 ? pass1 : markerCount == 25 ? pass2 : rowPc;
                if (markerCount == markers.size() || r.address != expect ||
                    (markerCount && r.tick <= markers[markerCount - 1])) ++errors;
                else markers[markerCount++] = r.tick;
            }
            break;
          case 'H': case 'M':
            if (!key || r.aux) ++errors;
            r.request = events['H'] + events['M'];
            if (live.count(key)) { ++duplicate; ++errors; }
            else if (live.size() == maxPending) { ++overflow; ++errors; }
            else {
                live.emplace(key, r);
                maxLive = std::max<unsigned>(maxLive, live.size());
            }
            break;
          case 'A': {
            auto i = live.find(key);
            if (i == live.end()) { ++noKey; r.request = 0; break; }
            const Row &a = i->second;
            r.request = a.request;
            if (r.tick < a.tick || r.seq != a.seq || r.address != a.address || r.bytes != a.bytes) {
                ++mismatch; ++errors;
            } else {
                ++matched;
                (a.kind == 'H' ? hit : miss).add(r.tick - a.tick, period);
            }
            live.erase(i);
            break;
          }
          case 'N': case 'I': case 'S': break;
          default: ++errors;
        }
    }
    bool save(const char *file, uint64_t end) const {
        FILE *f = std::fopen(file, "wx");
        if (!f) return false;
        auto emit = [f](const std::string &name, uint64_t x) {
            std::fprintf(f, "%s,%llu\n", name.c_str(), static_cast<unsigned long long>(x));
        };
        std::fputs("metric,value\n", f);
        emit("begin_tick", begin); emit("end_tick", end); emit("last_sample_tick", lastSample);
        emit("samples", samples);
        emit("aggregate_errors", errors + (lastSample != end) + (markerCount != markers.size()) + (retireThisTick != 0));
        emit("sq_full", sqFull); emit("cache_blocked", cacheBlocked);
        emit("head_unready", headUnready); emit("load_head_unready", loadHeadUnready);
        emit("zero_retire", zeroRetire); emit("zero_retire_and_full", zeroAndFull);
        emit("zero_retire_and_head_unready", zeroAndHead); emit("zero_retire_and_cache_blocked", zeroAndBlocked);
        emit("min_free_credits", minCredits); emit("credits_rise_ticks", riseTicks); emit("credits_fall_ticks", fallTicks);
        emit("credits_net_gained_on_rise_ticks", creditsGained); emit("credits_net_consumed_on_fall_ticks", creditsConsumed);
        emit("matched", matched); emit("receipt_without_roi_accept", noKey); emit("pending_at_roi_end", live.size());
        emit("max_pending", maxLive); emit("duplicate_accept", duplicate); emit("pair_map_overflow", overflow);
        emit("pair_mismatch", mismatch);
        for (uint64_t n = 0; n <= q; ++n) {
            emit("occupied." + std::to_string(n), occ[n]); emit("writeback_eligible." + std::to_string(n), wb[n]);
            emit("free_credit." + std::to_string(n), credits[n]);
        }
        for (uint64_t n = 0; n <= width; ++n) emit("retired." + std::to_string(n), retired[n]);
        for (char c : std::string("BQNICRH MAS")) if (c != ' ') emit(std::string("event.") + c, events[c]);
        for (uint64_t n = 0; n < markerCount; ++n) emit("marker." + std::to_string(n), markers[n]);
        for (const auto &[tag, a] : {std::pair{'H', &hit}, std::pair{'M', &miss}}) {
            const std::string prefix = std::string("latency.") + tag + '.';
            emit(prefix + "count", a->n); emit(prefix + "sum_ticks", a->sumTicks);
            emit(prefix + "min_ticks", a->minTicks); emit(prefix + "max_ticks", a->maxTicks);
            emit(prefix + "off_grid", a->offGrid); emit(prefix + "overflow", a->hist[Latency::bins]);
            for (size_t n = 0; n < Latency::bins; ++n)
                if (a->hist[n]) emit(prefix + "cycles." + std::to_string(n), a->hist[n]);
        }
        const bool ok = !std::ferror(f);
        return std::fclose(f) == 0 && ok;
    }
};

struct Stream {
    Counts counts;
    Prefix trace;
    Stream(unsigned q, unsigned width, uint64_t begin, uint64_t period, uint64_t pass1,
           uint64_t row, uint64_t pass2, const char *path, uint64_t cap)
      : counts(q, width, begin, period, pass1, row, pass2), trace(path, cap) {}
    void add(Row r, uint64_t key = 0, int free = -1) {
        counts.note(r, key, free);
        trace.add(r);
    }
};

} // namespace sqprobe
