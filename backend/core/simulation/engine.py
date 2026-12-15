"""Discrete-event simulation of one replication with SimPy.

Each case arrives at its (scaled) arrival time and walks its template's steps:
wait the step's delay, queue for the step's resource pool if it has one (FIFO),
then hold the resource for the service time. Times are in hours from the
first arrival.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np
import simpy

from core.simulation.model import CompiledScenario


@dataclass
class ReplicationOutput:
    start: np.ndarray  # per simulated case, hours
    end: np.ndarray
    queue_hours: np.ndarray  # total time waiting for a resource, per case
    horizon_hours: float
    pool_busy_hours: dict[tuple[str, str], float]
    pool_queue_hours: dict[tuple[str, str], list[float]]
    wait_before: dict[str, list[float]]  # activity -> delay + queue per occurrence
    events: list[tuple[int, str, float, float]] = field(default_factory=list)

    @property
    def cycle_hours(self) -> np.ndarray:
        return self.end - self.start


def simulate_replication(
    scenario: CompiledScenario,
    arrival_offsets_hours: np.ndarray,
    template_index: np.ndarray,
    *,
    record_events: bool = False,
) -> ReplicationOutput:
    """Run one replication; ``template_index[j]`` is the template of the j-th arrival."""
    env = simpy.Environment()
    pools = {k: simpy.Resource(env, capacity=c) for k, c in scenario.capacity.items()}
    n = len(template_index)
    start = np.zeros(n)
    end = np.zeros(n)
    queued = np.zeros(n)
    busy: dict[tuple[str, str], float] = defaultdict(float)
    pool_queue: dict[tuple[str, str], list[float]] = defaultdict(list)
    wait_before: dict[str, list[float]] = defaultdict(list)
    events: list[tuple[int, str, float, float]] = []
    arrivals = arrival_offsets_hours / scenario.arrival_factor

    def case(j: int, at: float, tpl: int):
        yield env.timeout(at)
        start[j] = env.now
        for activity, (delay, service, pool) in zip(
            scenario.activities[tpl], scenario.steps[tpl], strict=True
        ):
            if delay > 0:
                yield env.timeout(delay)
            ready = env.now
            if pool is None:
                begin = env.now
                if service > 0:
                    yield env.timeout(service)
            else:
                with pools[pool].request() as req:
                    yield req
                    begin = env.now
                    if service > 0:
                        yield env.timeout(service)
                q = begin - ready
                queued[j] += q
                busy[pool] += service
                pool_queue[pool].append(q)
            wait_before[activity].append(delay + begin - ready)
            if record_events:
                events.append((j, activity, begin, env.now))
        end[j] = env.now

    for j, (at, tpl) in enumerate(zip(arrivals, template_index, strict=True)):
        env.process(case(j, float(at), int(tpl)))
    env.run()
    horizon = float(end.max() - start.min()) if n else 0.0
    return ReplicationOutput(
        start=start,
        end=end,
        queue_hours=queued,
        horizon_hours=horizon,
        pool_busy_hours=dict(busy),
        pool_queue_hours=dict(pool_queue),
        wait_before=dict(wait_before),
        events=events,
    )
