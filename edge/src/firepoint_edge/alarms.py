from __future__ import annotations

import math
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

BBox = tuple[int, int, int, int]
TrackId = int | str


class Kind(StrEnum):
    HOTSPOT = "hotspot"
    WARM_MOVING = "warm_moving"
    ACCESS_OBSTRUCTION = "access_obstruction"


class Priority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

    @property
    def rank(self) -> int:
        return _PRIORITY_RANK[self]


_PRIORITY_RANK = {Priority.LOW: 0, Priority.MEDIUM: 1, Priority.HIGH: 2}


class Action(StrEnum):
    RAISE = "raise"
    ESCALATE = "escalate"
    UPDATE = "update"
    DIGEST = "digest"
    SUPPRESS = "suppress"
    CLEAR = "clear"
    SHELVE = "shelve"
    UNSHELVE = "unshelve"
    DIGEST_FLUSH = "digest_flush"


ANNUNCIATING = frozenset({Action.RAISE, Action.ESCALATE})


class Reason(StrEnum):
    GROWING_HEAT_SOURCE = "growing_heat_source"
    NEW_STATIC_HOTSPOT = "new_static_hotspot"
    MOVING_HEAT_SOURCE = "moving_heat_source"
    PERSON_OR_VEHICLE = "person_or_vehicle"
    OBSTRUCTION = "obstruction_persistent"
    OBSTRUCTION_ESCALATED = "obstruction_escalated"
    MERGED = "merged_into_alarm"
    BUDGET_DEMOTED = "budget_demoted"
    CAMERA_UNSTABLE = "camera_unstable"
    CAMERA_SETTLING = "camera_settling"
    PERSISTENCE_NOT_MET = "persistence_not_met"
    BELOW_CONTRAST = "below_contrast"
    DUPLICATE_REGION = "duplicate_region"
    SHELVED = "shelved"
    REPEAT_LIMIT = "repeat_limit"
    SHELF_EXPIRED = "shelf_expired"
    SOURCE_GONE = "source_gone"
    DIGEST_DUE = "digest_due"


@dataclass(frozen=True)
class KindPolicy:
    persist_s: float
    min_hits: int
    gap_s: float
    release_s: float
    contrast_on: float = 0.0
    contrast_off: float = 0.0
    dedupe_iou: float = 0.3
    dedupe_centroid_px: float = 0.0


def default_policies() -> dict[Kind, KindPolicy]:
    return {
        Kind.HOTSPOT: KindPolicy(persist_s=5.0, min_hits=3, gap_s=3.0, release_s=30.0, contrast_on=2.5, contrast_off=1.5, dedupe_centroid_px=24.0),
        Kind.WARM_MOVING: KindPolicy(persist_s=3.0, min_hits=3, gap_s=2.0, release_s=10.0),
        Kind.ACCESS_OBSTRUCTION: KindPolicy(persist_s=30.0, min_hits=5, gap_s=5.0, release_s=60.0, dedupe_centroid_px=32.0),
    }


@dataclass(frozen=True)
class AlarmConfig:
    policies: Mapping[Kind, KindPolicy] = field(default_factory=default_policies)
    growth_area_ratio: float = 1.5
    growth_min_s: float = 5.0
    obstruction_escalate_s: float = 120.0
    camera_settle_s: float = 10.0
    shelve_repeats: int = 3
    shelve_window_s: float = 600.0
    shelve_duration_s: float = 1800.0
    budget_max: int = 2
    budget_window_s: float = 600.0
    digest_interval_s: float = 600.0
    update_interval_s: float = 30.0
    stale_after_s: float = 86400.0
    audit_maxlen: int = 10000


@dataclass(frozen=True)
class Candidate:
    track_id: TrackId
    kind: Kind | str
    bbox: BBox
    contrast: float = 0.0
    moving: bool = False
    t: float | None = None
    corridor_id: str | None = None
    camera_unstable: bool = False
    growing: bool = False


@dataclass(frozen=True)
class DigestEntry:
    alarm_id: str
    kind: Kind
    reason: Reason
    classified: Priority
    first_t: float
    last_t: float
    observations: int
    bbox: BBox

    def as_dict(self) -> dict[str, Any]:
        return {
            "alarm_id": self.alarm_id,
            "kind": str(self.kind),
            "reason": str(self.reason),
            "classified": str(self.classified),
            "first_t": self.first_t,
            "last_t": self.last_t,
            "observations": self.observations,
            "bbox": list(self.bbox),
        }


@dataclass(frozen=True)
class Digest:
    t_from: float
    t_to: float
    entries: tuple[DigestEntry, ...]

    @property
    def counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for e in self.entries:
            counts[str(e.kind)] = counts.get(str(e.kind), 0) + 1
        return counts

    def as_dict(self) -> dict[str, Any]:
        return {"t_from": self.t_from, "t_to": self.t_to, "counts": self.counts, "entries": [e.as_dict() for e in self.entries]}


@dataclass(frozen=True)
class Decision:
    t: float
    action: Action
    reason: Reason
    priority: Priority | None = None
    classified: Priority | None = None
    alarm_id: str | None = None
    track_id: TrackId | None = None
    kind: Kind | None = None
    detail: Mapping[str, Any] = field(default_factory=dict)
    digest: Digest | None = None

    @property
    def annunciates(self) -> bool:
        return self.action in ANNUNCIATING

    def audit(self) -> dict[str, Any]:
        row: dict[str, Any] = {
            "t": self.t,
            "action": str(self.action),
            "reason": str(self.reason),
            "priority": None if self.priority is None else str(self.priority),
            "classified": None if self.classified is None else str(self.classified),
            "alarm_id": self.alarm_id,
            "track_id": self.track_id,
            "kind": None if self.kind is None else str(self.kind),
            "detail": dict(self.detail),
        }
        if self.digest is not None:
            row["digest"] = self.digest.as_dict()
        return row


@dataclass
class Alarm:
    alarm_id: str
    kind: Kind
    bbox: BBox
    corridor_id: str | None
    classified: Priority
    reason: Reason
    annunciated: bool
    opened_t: float
    first_seen_t: float
    last_seen_t: float
    last_update_t: float
    observations: int = 1
    track_ids: set[TrackId] = field(default_factory=set)

    @property
    def delivered(self) -> Priority:
        return self.classified if self.annunciated else Priority.LOW


@dataclass
class _Track:
    kind: Kind
    first_t: float
    last_t: float
    min_area: int
    hits: int = 0
    confirmed: bool = False
    alarm_id: str | None = None


@dataclass
class _Source:
    source_id: str
    kind: Kind
    bbox: BBox
    corridor_id: str | None
    occurrences: deque[float] = field(default_factory=deque)
    shelved_until: float | None = None


def iou(a: BBox, b: BBox) -> float:
    ix = max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / union if union > 0 else 0.0


def centroid_distance(a: BBox, b: BBox) -> float:
    return math.hypot(a[0] + a[2] / 2 - b[0] - b[2] / 2, a[1] + a[3] / 2 - b[1] - b[3] / 2)


def same_region(policy: KindPolicy, a: BBox, b: BBox) -> bool:
    return iou(a, b) >= policy.dedupe_iou or centroid_distance(a, b) <= policy.dedupe_centroid_px


def _corridors_compatible(a: str | None, b: str | None) -> bool:
    return a is None or b is None or a == b


class AlarmManager:
    def __init__(self, config: AlarmConfig | None = None, clock: Callable[[], float] = time.monotonic):
        self.config = config or AlarmConfig()
        self._clock = clock
        self._tracks: dict[TrackId, _Track] = {}
        self._alarms: dict[str, Alarm] = {}
        self._sources: list[_Source] = []
        self._annunciations: deque[float] = deque()
        self._digest_pending: list[Alarm] = []
        self._digest_from: float | None = None
        self._last_unstable: float | None = None
        self._alarm_seq = 0
        self._source_seq = 0
        self.audit_log: deque[dict[str, Any]] = deque(maxlen=self.config.audit_maxlen)

    @property
    def open_alarms(self) -> list[Alarm]:
        return list(self._alarms.values())

    def shelved_sources(self, t: float | None = None) -> list[str]:
        now = self._now(t)
        return [s.source_id for s in self._sources if s.shelved_until is not None and now < s.shelved_until]

    def stale_alarms(self, t: float | None = None) -> list[Alarm]:
        now = self._now(t)
        return [a for a in self._alarms.values() if a.annunciated and now - a.opened_t >= self.config.stale_after_s]

    def budget_used(self, t: float | None = None) -> int:
        now = self._now(t)
        return sum(1 for x in self._annunciations if now - x < self.config.budget_window_s)

    def process(self, candidate: Candidate) -> list[Decision]:
        t = self._now(candidate.t)
        decisions = self._housekeep(t)
        decisions.extend(self._decide(candidate, Kind(candidate.kind), t))
        self._log(decisions)
        return decisions

    def tick(self, t: float | None = None) -> list[Decision]:
        decisions = self._housekeep(self._now(t))
        self._log(decisions)
        return decisions

    def mark_camera_unstable(self, t: float | None = None) -> None:
        self._last_unstable = self._now(t)
        self._restart_pending_tracks()

    def shift_view(self, dx: int, dy: int) -> None:
        for alarm in self._alarms.values():
            alarm.bbox = _shifted(alarm.bbox, dx, dy)
        for source in self._sources:
            source.bbox = _shifted(source.bbox, dx, dy)

    def _now(self, t: float | None) -> float:
        return self._clock() if t is None else t

    def _log(self, decisions: list[Decision]) -> None:
        self.audit_log.extend(d.audit() for d in decisions)

    def _policy(self, kind: Kind) -> KindPolicy:
        return self.config.policies[kind]

    def _camera_settling(self, t: float) -> bool:
        return self._last_unstable is not None and t - self._last_unstable < self.config.camera_settle_s

    def _stable_since(self) -> float:
        return -math.inf if self._last_unstable is None else self._last_unstable + self.config.camera_settle_s

    def _restart_pending_tracks(self) -> None:
        self._tracks = {tid: tr for tid, tr in self._tracks.items() if tr.confirmed}

    def _housekeep(self, t: float) -> list[Decision]:
        out = self._unshelve_expired(t)
        if not self._camera_settling(t):
            out.extend(self._clear_gone(t))
        self._purge_tracks(t)
        while self._annunciations and t - self._annunciations[0] >= self.config.budget_window_s:
            self._annunciations.popleft()
        out.extend(self._flush_digest_if_due(t))
        return out

    def _unshelve_expired(self, t: float) -> list[Decision]:
        out = []
        for source in self._sources:
            if source.shelved_until is not None and t >= source.shelved_until:
                out.append(
                    Decision(t, Action.UNSHELVE, Reason.SHELF_EXPIRED, kind=source.kind, detail={"source_id": source.source_id, "bbox": list(source.bbox)})
                )
                source.shelved_until = None
        return out

    def _clear_gone(self, t: float) -> list[Decision]:
        out = []
        stable_since = self._stable_since()
        for alarm in list(self._alarms.values()):
            idle = t - max(alarm.last_seen_t, stable_since)
            if idle > self._policy(alarm.kind).release_s:
                del self._alarms[alarm.alarm_id]
                out.append(
                    Decision(
                        t,
                        Action.CLEAR,
                        Reason.SOURCE_GONE,
                        priority=alarm.delivered,
                        classified=alarm.classified,
                        alarm_id=alarm.alarm_id,
                        kind=alarm.kind,
                        detail={"open_s": t - alarm.opened_t, "observations": alarm.observations},
                    )
                )
        return out

    def _purge_tracks(self, t: float) -> None:
        def alive(tr: _Track) -> bool:
            policy = self._policy(tr.kind)
            return t - tr.last_t <= max(policy.release_s, policy.gap_s)

        self._tracks = {tid: tr for tid, tr in self._tracks.items() if alive(tr)}

    def _flush_digest_if_due(self, t: float) -> list[Decision]:
        if self._digest_from is None:
            self._digest_from = t
            return []
        elapsed = t - self._digest_from
        if elapsed < self.config.digest_interval_s:
            return []
        t_from = self._digest_from
        self._digest_from += self.config.digest_interval_s * math.floor(elapsed / self.config.digest_interval_s)
        if not self._digest_pending:
            return []
        entries = tuple(
            DigestEntry(a.alarm_id, a.kind, a.reason, a.classified, a.first_seen_t, a.last_seen_t, a.observations, a.bbox) for a in self._digest_pending
        )
        self._digest_pending = []
        digest = Digest(t_from, t, entries)
        return [
            Decision(t, Action.DIGEST_FLUSH, Reason.DIGEST_DUE, priority=Priority.LOW, detail={"entries": len(entries), "counts": digest.counts}, digest=digest)
        ]

    def _decide(self, c: Candidate, kind: Kind, t: float) -> list[Decision]:
        if c.camera_unstable:
            self.mark_camera_unstable(t)
            return [self._suppress(c, kind, t, Reason.CAMERA_UNSTABLE)]
        if self._camera_settling(t):
            self._tracks.pop(c.track_id, None)
            return [self._suppress(c, kind, t, Reason.CAMERA_SETTLING, settle_until=self._stable_since())]

        policy = self._policy(kind)
        track = self._observe(c, kind, t, policy)
        if track is None:
            return [self._suppress(c, kind, t, Reason.BELOW_CONTRAST, contrast=c.contrast)]

        alarm = self._bound_alarm(c, kind, track, policy)
        if alarm is None and not track.confirmed:
            return [self._suppress(c, kind, t, Reason.PERSISTENCE_NOT_MET, seen_s=t - track.first_t, hits=track.hits, persist_s=policy.persist_s)]

        if alarm is not None:
            alarm.last_seen_t = t
            alarm.bbox = c.bbox
            alarm.observations += 1
            alarm.track_ids.add(c.track_id)
            if not track.confirmed:
                return [self._merge(c, alarm, t, None)]
            classified, reason = self._classify(c, kind, track, alarm, t)
            if classified.rank > alarm.classified.rank:
                return [self._escalate(c, alarm, t, classified, reason)]
            return [self._merge(c, alarm, t, classified)]

        classified, reason = self._classify(c, kind, track, None, t)
        return self._open(c, kind, track, t, classified, reason)

    def _observe(self, c: Candidate, kind: Kind, t: float, policy: KindPolicy) -> _Track | None:
        area = max(1, c.bbox[2] * c.bbox[3])
        track = self._tracks.get(c.track_id)
        if track is None or track.kind != kind or t - track.last_t > (policy.release_s if track.confirmed else policy.gap_s):
            track = _Track(kind=kind, first_t=t, last_t=t, min_area=area, alarm_id=track.alarm_id if track and track.kind == kind else None)
            self._tracks[c.track_id] = track
        if c.contrast < (policy.contrast_off if track.confirmed else policy.contrast_on):
            return None
        track.hits += 1
        track.last_t = t
        track.min_area = min(track.min_area, area)
        track.confirmed = track.confirmed or (t - track.first_t >= policy.persist_s and track.hits >= policy.min_hits)
        return track

    def _bound_alarm(self, c: Candidate, kind: Kind, track: _Track, policy: KindPolicy) -> Alarm | None:
        alarm = self._alarms.get(track.alarm_id) if track.alarm_id else None
        if alarm is None:
            alarm = next(
                (
                    a
                    for a in self._alarms.values()
                    if a.kind == kind and _corridors_compatible(a.corridor_id, c.corridor_id) and same_region(policy, a.bbox, c.bbox)
                ),
                None,
            )
        track.alarm_id = None if alarm is None else alarm.alarm_id
        return alarm

    def _classify(self, c: Candidate, kind: Kind, track: _Track, alarm: Alarm | None, t: float) -> tuple[Priority, Reason]:
        if kind is Kind.WARM_MOVING:
            return Priority.LOW, Reason.PERSON_OR_VEHICLE
        if kind is Kind.ACCESS_OBSTRUCTION:
            since = track.first_t if alarm is None else min(track.first_t, alarm.first_seen_t)
            if t - since >= self.config.obstruction_escalate_s:
                return Priority.HIGH, Reason.OBSTRUCTION_ESCALATED
            return Priority.MEDIUM, Reason.OBSTRUCTION
        if c.moving:
            return Priority.LOW, Reason.MOVING_HEAT_SOURCE
        if self._growing(c, track, t):
            return Priority.HIGH, Reason.GROWING_HEAT_SOURCE
        return Priority.MEDIUM, Reason.NEW_STATIC_HOTSPOT

    def _growing(self, c: Candidate, track: _Track, t: float) -> bool:
        if c.growing:
            return True
        area = c.bbox[2] * c.bbox[3]
        return t - track.first_t >= self.config.growth_min_s and area >= self.config.growth_area_ratio * track.min_area

    def _budget_left(self, t: float) -> bool:
        return self.budget_used(t) < self.config.budget_max

    def _annunciate(self, alarm: Alarm, t: float) -> None:
        alarm.annunciated = True
        alarm.last_update_t = t
        self._annunciations.append(t)

    def _to_digest(self, alarm: Alarm) -> None:
        if all(a is not alarm for a in self._digest_pending):
            self._digest_pending.append(alarm)

    def _merge(self, c: Candidate, alarm: Alarm, t: float, classified: Priority | None) -> Decision:
        if t - alarm.last_update_t >= self.config.update_interval_s:
            alarm.last_update_t = t
            return self._decision(c, alarm, t, Action.UPDATE, Reason.MERGED, classified)
        return self._decision(c, alarm, t, Action.SUPPRESS, Reason.DUPLICATE_REGION, classified)

    def _escalate(self, c: Candidate, alarm: Alarm, t: float, classified: Priority, reason: Reason) -> Decision:
        previous = alarm.delivered
        was_annunciated = alarm.annunciated
        alarm.classified = classified
        alarm.reason = reason
        if classified is Priority.HIGH or self._budget_left(t):
            self._annunciate(alarm, t)
            action = Action.ESCALATE if was_annunciated else Action.RAISE
            return self._decision(c, alarm, t, action, reason, classified, previous=str(previous))
        self._to_digest(alarm)
        return self._decision(c, alarm, t, Action.DIGEST, Reason.BUDGET_DEMOTED, classified, budget_used=self.budget_used(t), policy_reason=str(reason))

    def _open(self, c: Candidate, kind: Kind, track: _Track, t: float, classified: Priority, reason: Reason) -> list[Decision]:
        source = self._source_for(c, kind) if classified is Priority.MEDIUM else None
        if source is not None and source.shelved_until is not None and t < source.shelved_until:
            return [self._suppress(c, kind, t, Reason.SHELVED, classified=classified, source_id=source.source_id, shelved_until=source.shelved_until)]

        self._alarm_seq += 1
        alarm = Alarm(
            alarm_id=f"A{self._alarm_seq:05d}",
            kind=kind,
            bbox=c.bbox,
            corridor_id=c.corridor_id,
            classified=classified,
            reason=reason,
            annunciated=False,
            opened_t=t,
            first_seen_t=track.first_t,
            last_seen_t=t,
            last_update_t=t,
            track_ids={c.track_id},
        )
        self._alarms[alarm.alarm_id] = alarm
        track.alarm_id = alarm.alarm_id

        if classified is Priority.LOW:
            self._to_digest(alarm)
            out = [self._decision(c, alarm, t, Action.DIGEST, reason, classified)]
        elif classified is Priority.HIGH or self._budget_left(t):
            self._annunciate(alarm, t)
            out = [self._decision(c, alarm, t, Action.RAISE, reason, classified, latency_s=t - track.first_t)]
        else:
            self._to_digest(alarm)
            out = [self._decision(c, alarm, t, Action.DIGEST, Reason.BUDGET_DEMOTED, classified, budget_used=self.budget_used(t), policy_reason=str(reason))]

        if source is not None:
            out.extend(self._count_repeat(source, t))
        return out

    def _source_for(self, c: Candidate, kind: Kind) -> _Source:
        policy = self._policy(kind)
        for source in self._sources:
            if source.kind == kind and _corridors_compatible(source.corridor_id, c.corridor_id) and same_region(policy, source.bbox, c.bbox):
                return source
        self._source_seq += 1
        source = _Source(f"S{self._source_seq:05d}", kind, c.bbox, c.corridor_id)
        self._sources.append(source)
        return source

    def _count_repeat(self, source: _Source, t: float) -> list[Decision]:
        source.occurrences.append(t)
        while source.occurrences and t - source.occurrences[0] >= self.config.shelve_window_s:
            source.occurrences.popleft()
        if len(source.occurrences) < self.config.shelve_repeats:
            return []
        source.shelved_until = t + self.config.shelve_duration_s
        repeats = len(source.occurrences)
        source.occurrences.clear()
        return [
            Decision(
                t,
                Action.SHELVE,
                Reason.REPEAT_LIMIT,
                kind=source.kind,
                detail={
                    "source_id": source.source_id,
                    "bbox": list(source.bbox),
                    "repeats": repeats,
                    "window_s": self.config.shelve_window_s,
                    "shelved_until": source.shelved_until,
                },
            )
        ]

    def _suppress(self, c: Candidate, kind: Kind, t: float, reason: Reason, classified: Priority | None = None, **detail: Any) -> Decision:
        return Decision(t, Action.SUPPRESS, reason, classified=classified, track_id=c.track_id, kind=kind, detail=detail)

    def _decision(self, c: Candidate, alarm: Alarm, t: float, action: Action, reason: Reason, classified: Priority | None, **detail: Any) -> Decision:
        return Decision(
            t,
            action,
            reason,
            priority=alarm.delivered,
            classified=classified,
            alarm_id=alarm.alarm_id,
            track_id=c.track_id,
            kind=alarm.kind,
            detail={"bbox": list(c.bbox), "contrast": c.contrast, **({"corridor_id": c.corridor_id} if c.corridor_id else {}), **detail},
        )


def _shifted(bbox: BBox, dx: int, dy: int) -> BBox:
    return (bbox[0] + dx, bbox[1] + dy, bbox[2], bbox[3])
