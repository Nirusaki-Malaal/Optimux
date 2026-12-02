"""Pure monotonic policy. Decisions are proposals; only the executor actuates."""
from dataclasses import dataclass, field

@dataclass
class Timing:
    promote: float = 2
    demote: float = 15
    residence: float = 60
    backoff: float = 120
    max_gap: float = 4

@dataclass
class Engine:
    timing: Timing = field(default_factory=Timing)
    candidate: tuple | None = None
    last_sample: float | None = None
    route: str | None = None
    since: float = 0
    generation: str | None = None
    failure_at: float | None = None
    failures: list = field(default_factory=list)
    latched: bool = False

    def reset_candidate(self):
        self.candidate = None

    def finish(self, ok, now):
        self.candidate = None
        if not ok:
            self.failure_at = now
            self.failures = [t for t in self.failures if now-t <= 600] + [now]
            self.latched = len(self.failures) >= 2

    def decide(self, sample, mode, now):
        if self.last_sample is not None and (now < self.last_sample or now-self.last_sample > self.timing.max_gap):
            self.candidate = None
        self.last_sample = now
        route = sample.get('route')
        roles = sample.get('route_roles', {'integrated':'intel', 'discrete':'nvidia'})
        integrated, discrete = roles.get('integrated'), roles.get('discrete')
        labels = sample.get('gpu_labels', {'intel':'Intel', 'nvidia':'NVIDIA'})
        if route != self.route or sample.get('generation') != self.generation:
            self.route, self.generation, self.since = route, sample.get('generation'), now
            self.candidate = None
        result = dict(desired_route=route, countdown_seconds=None, recommendation=None)
        blockers = list(sample.get('inhibitors', []))
        if mode != 'auto':
            self.candidate = None
            return dict(result, state='manual', reason='Manual control; automatic policy is paused', blockers=blockers)
        if self.latched:
            blockers.append('Repeated failures; reset Auto after checking the desktop')
        if self.failure_at is not None and now-self.failure_at < self.timing.backoff:
            blockers.append('Recoverable failure backoff')
        if not integrated or not discrete or integrated==discrete:
            blockers.append('GPU endpoint roles are unavailable')
        if blockers or route not in (integrated,discrete):
            self.candidate = None
            return dict(result, state='inhibited', reason='; '.join(blockers) or 'Panel owner unknown', blockers=blockers)
        demand = sample.get('demands', [])
        # Unknown liveness/render evidence is never interpreted as an idle workload.
        if sample.get('unknown_workload'):
            self.candidate = None
            return dict(result,state='unknown',reason='Application renderer or process liveness is unverified',blockers=[])
        target = discrete if demand else integrated
        if target == discrete and route == integrated and sample.get('ac') is not True:
            self.candidate = None
            return dict(result,state='battery',reason='Battery: automatic GPU promotion is paused',blockers=[])
        result['desired_route'] = target
        if route == target:
            self.candidate = None
            return dict(result,state='stable',reason=(labels.get(target,target)+' held by '+', '.join(demand)) if demand else 'No active workload; using '+labels.get(integrated,integrated),blockers=[])
        key = (target, tuple(sorted(demand)), self.generation)
        if self.candidate is None or self.candidate[0] != key:
            self.candidate = (key,now)
        dwell = self.timing.promote if target == discrete else self.timing.demote
        demand_remaining = max(0, dwell-(now-self.candidate[1]))
        residence_remaining = max(0, self.timing.residence-(now-self.since))
        remaining = max(demand_remaining, residence_remaining)
        result['countdown_seconds'] = round(remaining,1)
        if remaining > 0:
            intent = ('Workload needs '+labels.get(target,target)) if demand else ('No heavy workload; returning to '+labels.get(target,target))
            wait = 'minimum GPU residence' if residence_remaining > demand_remaining else ('stable workload' if demand else 'idle confirmation')
            return dict(result,state='qualifying',reason=intent+'; waiting for '+wait,blockers=[])
        result['recommendation'] = target
        return dict(result,state='ready',reason='Switching to '+labels.get(target,target),blockers=[])
