"""Event queue using exact common ticks and finite resource slots."""
from collections import Counter
from functools import reduce
from heapq import heapify, heappop, heappush
from math import gcd

def lcm(a, b):
    return a // gcd(a, b) * b


class Batch:
    def __init__(self, first, logical_id):
        self.first = first
        self.logical_id = logical_id
        self.events = []

    def add(self, kind, resource, cycles, deps, **detail):
        ident = self.first + len(self.events)
        predecessors = tuple(dict.fromkeys(deps))
        if cycles < 0 or any(p < 0 or p >= ident for p in predecessors):
            raise ValueError(f"invalid event {ident} predecessors or cycles")
        self.events.append((kind, resource, cycles, predecessors, detail))
        return ident


class Scheduler:
    def __init__(self, resources, sink):
        self.frequencies = {key: val[0] for key, val in resources.items()}
        self.slots = {key: [(0, i, None) for i in range(val[1])] for key, val in resources.items()}
        self.tick_hz = reduce(lcm, self.frequencies.values(), 1)
        self.ends = []
        self.sink = sink
        self.by_kind = Counter()
        self.busy_ticks = Counter()
        self.queued_ticks = Counter()
        self.cause_ticks = Counter()
        self.last_end = 0

    def batch(self, logical_id):
        return Batch(len(self.ends), logical_id)

    def run(self, batch):
        events = batch.events
        offset = batch.first
        if offset != len(self.ends):
            raise ValueError("batch event IDs must follow the preceding batch")
        self.ends.extend([-1] * len(events))
        needed = [0] * len(events)
        ready = [0] * len(events)
        children = [[] for _ in events]
        queue = []
        for i, (_, _, _, deps, _) in enumerate(events):
            for dep in deps:
                if dep < offset:
                    ready[i] = max(ready[i], self.ends[dep])
                else:
                    needed[i] += 1
                    children[dep - offset].append(i)
            if needed[i] == 0:
                queue.append((ready[i], ready[i], i))
        heapify(queue)
        emitted = 0
        while queue:
            _, _, i = heappop(queue)
            kind, resource, cycles, deps, detail = events[i]
            at = ready[i]
            if resource is None:
                if cycles:
                    raise ValueError("timed event needs a clock domain")
                start, end, hz, slot, previous = at, at, None, None, None
            else:
                slot_at, slot, previous = self.slots[resource][0]
                start = max(at, slot_at)
                if queue and (start, at, i) > queue[0]:
                    heappush(queue, (start, at, i))
                    continue
                hz = self.frequencies[resource]
                end = start + cycles * (self.tick_hz // hz)
                heappop(self.slots[resource])
                heappush(self.slots[resource], (end, slot, i + offset))
                self.busy_ticks[resource] += end - start
                self.queued_ticks[resource] += start - at
                if start > at:
                    self.cause_ticks[f"{kind}:{resource}"] += start - at
            ident = offset + i
            self.ends[ident] = end
            self.last_end = max(self.last_end, end)
            self.by_kind[kind] += 1
            emitted += 1
            self.sink({
                "id": ident, "op": batch.logical_id, "kind": kind, "resource": resource,
                "slot": slot, "resource_previous": previous, "deps": deps,
                "ready": at, "enqueued": at, "start": start, "finish": end,
                "cycles": cycles, "clock_hz": hz,
                **detail,
            })
            for child in children[i]:
                needed[child] -= 1
                ready[child] = max(ready[child], end)
                if needed[child] == 0:
                    heappush(queue, (ready[child], ready[child], child))
        if emitted != len(events):
            raise ValueError("unresolved event dependencies")
