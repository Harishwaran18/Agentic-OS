"""Reinforcement-learning scheduler.

A tabular Q-learner picks a scheduling policy per queue-state bucket.  The
action space is a small set of well-understood policies rather than a raw
priority assignment, which keeps behaviour explainable: the agent can always
say *which* policy it chose and *why* the state bucket matched.

State = (load bucket, deadline-pressure bucket, burst-spread bucket).
Action = policy.  Reward = normalised wait reduction minus deadline misses.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Iterable

POLICIES = ("fifo", "sjf", "priority", "edf", "rr")


@dataclass(frozen=True, slots=True)
class Job:
    id: str
    arrival: float
    burst: float
    deadline: float
    priority: int = 3
    kind: str = "agent"


@dataclass(frozen=True, slots=True)
class ScheduleMetrics:
    policy: str
    avg_wait: float
    max_wait: float
    missed: int
    makespan: float
    throughput: float

    def as_dict(self) -> dict:
        return {
            "policy": self.policy,
            "avg_wait": round(self.avg_wait, 3),
            "max_wait": round(self.max_wait, 3),
            "missed": self.missed,
            "makespan": round(self.makespan, 3),
            "throughput": round(self.throughput, 3),
        }


def _order(policy: str, jobs: list[Job]) -> list[Job]:
    if policy == "sjf":
        return sorted(jobs, key=lambda j: (j.burst, j.arrival))
    if policy == "priority":
        return sorted(jobs, key=lambda j: (j.priority, j.deadline, j.arrival))
    if policy == "edf":
        return sorted(jobs, key=lambda j: (j.deadline, j.arrival))
    return sorted(jobs, key=lambda j: j.arrival)


def simulate(policy: str, jobs: Iterable[Job], quantum: float = 2.0) -> ScheduleMetrics:
    jobs = list(jobs)
    if not jobs:
        return ScheduleMetrics(policy, 0.0, 0.0, 0, 0.0, 0.0)

    completion: dict[str, float] = {}
    clock = min(j.arrival for j in jobs)

    if policy == "rr":
        ready = sorted(jobs, key=lambda j: j.arrival)
        pending = {j.id: j.burst for j in jobs}
        queue = []
        index = 0
        while pending:
            while index < len(ready) and ready[index].arrival <= clock:
                queue.append(ready[index])
                index += 1
            if not queue:
                clock = ready[index].arrival
                continue
            job = queue.pop(0)
            slice_time = min(quantum, pending[job.id])
            clock += slice_time
            pending[job.id] -= slice_time
            while index < len(ready) and ready[index].arrival <= clock:
                queue.append(ready[index])
                index += 1
            if pending[job.id] <= 1e-9:
                completion[job.id] = clock
                pending.pop(job.id)
            else:
                queue.append(job)
    else:
        for job in _order(policy, jobs):
            start = max(clock, job.arrival)
            clock = start + job.burst
            completion[job.id] = clock

    waits = [completion[j.id] - j.arrival - j.burst for j in jobs]
    missed = sum(1 for j in jobs if completion[j.id] > j.deadline)
    makespan = max(completion.values()) - min(j.arrival for j in jobs)
    return ScheduleMetrics(
        policy=policy,
        avg_wait=sum(waits) / len(waits),
        max_wait=max(waits),
        missed=missed,
        makespan=makespan,
        throughput=len(jobs) / makespan if makespan > 0 else 0.0,
    )


def _bucket(value: float, edges: tuple[float, ...]) -> int:
    for index, edge in enumerate(edges):
        if value <= edge:
            return index
    return len(edges)


class RLScheduler:
    def __init__(self, alpha: float = 0.25, gamma: float = 0.85, epsilon: float = 0.15, seed: int = 7) -> None:
        self.alpha = alpha
        self.gamma = gamma
        self.epsilon = epsilon
        self.random = random.Random(seed)
        self.q: dict[str, dict[str, float]] = {}
        self.visits: dict[str, int] = {}
        self.history: list[float] = []
        self.updates = 0

    # -- features ---------------------------------------------------------
    @staticmethod
    def state_key(jobs: list[Job]) -> str:
        load = len(jobs)
        arrivals = [j.arrival for j in jobs]
        gap = (max(arrivals) - min(arrivals)) / max(1, load - 1) if jobs else 0.0
        pressure = sum(max(0.0, j.deadline - j.arrival - j.burst) for j in jobs) / max(1.0, load)
        spread = (max(j.burst for j in jobs) / max(1e-6, min(j.burst for j in jobs))) if jobs else 1.0
        return (
            f"load{_bucket(load, (4, 12, 24))}"
            f"-gap{_bucket(gap, (0.6, 2.0))}"
            f"-pressure{_bucket(pressure, (2, 6, 14))}"
            f"-spread{_bucket(spread, (2, 6, 16))}"
        )

    def _row(self, state: str) -> dict[str, float]:
        return self.q.setdefault(state, {policy: 0.0 for policy in POLICIES})

    def choose(self, state: str, explore: bool = True) -> str:
        if explore and self.random.random() < self.epsilon:
            return self.random.choice(POLICIES)
        row = self._row(state)
        return max(POLICIES, key=lambda policy: (row[policy], -POLICIES.index(policy)))

    # -- learning ---------------------------------------------------------
    def learn(self, episodes: int = 300, batches: int = 6, jobs_per_batch: int = 10) -> dict:
        for episode in range(episodes):
            self.epsilon = max(0.05, 0.15 * (0.995**episode))
            batches_list = [self._generate(jobs_per_batch) for _ in range(batches)]
            total_reward = 0.0
            for index, batch in enumerate(batches_list):
                state = self.state_key(batch)
                action = self.choose(state, explore=True)
                metrics = simulate(action, batch)
                reward = self._reward(metrics, batch)
                next_state = self.state_key(batches_list[index + 1]) if index + 1 < len(batches_list) else state
                next_best = max(self._row(next_state).values())
                row = self._row(state)
                row[action] += self.alpha * (reward + self.gamma * next_best - row[action])
                self.visits[state] = self.visits.get(state, 0) + 1
                self.updates += 1
                total_reward += reward
            self.history.append(total_reward)
        return self.stats()

    def _reward(self, metrics: ScheduleMetrics, batch: list[Job]) -> float:
        mean_burst = sum(j.burst for j in batch) / len(batch)
        return -(metrics.avg_wait / mean_burst) - 2.0 * (metrics.missed / len(batch))

    def _generate(self, count: int, rng: random.Random | None = None) -> list[Job]:
        """Mixed workload: dense bursts reward SJF, sparse arrivals reward FIFO."""
        rng = rng or self.random
        rate = 4.0 if rng.random() < 0.5 else 0.8
        jobs, arrival = [], 0.0
        for i in range(count):
            arrival += rng.expovariate(rate)
            burst = rng.uniform(0.5, 8.0)
            slack = rng.uniform(0.5, 20.0)
            jobs.append(
                Job(
                    id=f"j{i}",
                    arrival=arrival,
                    burst=burst,
                    deadline=arrival + burst + slack,
                    priority=rng.choice((1, 2, 3, 3, 4)),
                    kind=rng.choice(("agent", "service", "background")),
                )
            )
        return jobs

    # -- deployment -------------------------------------------------------
    def suggest(self, jobs: list[Job]) -> str:
        """Greedy policy, with a safe heuristic until a state is well sampled."""
        state = self.state_key(jobs)
        heuristic = self._heuristic(jobs)
        if self.visits.get(state, 0) < 3:
            return heuristic
        row = self._row(state)
        best = max(POLICIES, key=lambda policy: (row[policy], -POLICIES.index(policy)))
        # Only override the safe heuristic when the learned value is clearly
        # better, then verify the candidate with the deterministic simulator.
        # This shield bounds regret while the table is still sparse.
        if row[best] <= row[heuristic] + 0.05:
            return heuristic
        if simulate(best, jobs).avg_wait > simulate(heuristic, jobs).avg_wait:
            return heuristic
        return best

    @staticmethod
    def _heuristic(jobs: list[Job]) -> str:
        bursts = [job.burst for job in jobs]
        if not bursts or max(bursts) - min(bursts) < 1e-6:
            return "fifo"
        return "sjf"

    def schedule(self, jobs: list[Job]) -> tuple[str, list[Job], ScheduleMetrics]:
        policy = self.suggest(jobs)
        ordered = _order(policy, jobs)
        return policy, ordered, simulate(policy, jobs)

    def evaluate(self, episodes: int = 40, jobs_per_batch: int = 10, batches: int = 4) -> dict:
        """Greedy learned policy vs FIFO on fresh workloads, one decision per batch."""
        rng = random.Random(2026)
        baseline = learned = 0.0
        baseline_missed = learned_missed = 0
        decisions = 0
        for _ in range(episodes):
            for _ in range(batches):
                batch = self._generate(jobs_per_batch, rng)
                fifo = simulate("fifo", batch)
                picked = simulate(self.suggest(batch), batch)
                baseline += fifo.avg_wait
                learned += picked.avg_wait
                baseline_missed += fifo.missed
                learned_missed += picked.missed
                decisions += 1
        baseline /= decisions
        learned /= decisions
        return {
            "baseline_fifo_avg_wait": round(baseline, 3),
            "learned_avg_wait": round(learned, 3),
            "improvement_pct": round((baseline - learned) / baseline * 100, 2) if baseline else 0.0,
            "baseline_fifo_missed": baseline_missed,
            "learned_missed": learned_missed,
            "missed_reduction_pct": round(
                (baseline_missed - learned_missed) / baseline_missed * 100, 2
            )
            if baseline_missed
            else 0.0,
            "decisions": decisions,
        }

    def stats(self) -> dict:
        return {
            "states_learned": len(self.q),
            "updates": self.updates,
            "episodes": len(self.history),
            "policies": list(POLICIES),
            "last_reward": round(self.history[-1], 3) if self.history else 0.0,
        }
