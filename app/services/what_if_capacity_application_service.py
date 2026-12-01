"""Plan future capacity changes without mutating original segments or ledger events.

A retired segment must remain stored and addressable by historical ledger entries.
This module does not implement retirement persistence or authorize calendar approval.
"""
from dataclasses import dataclass
from datetime import datetime
from app.services.focus_capacity_service import DeadlineFocusCapacityProvider
from app.services.what_if_capacity_service import (
    build_scenario_capacity, merge_intervals, subtract_intervals, future_intervals,
)
from app.services.schedule_persistence_service import execute


@dataclass(frozen=True)
class PlannedSegment:
    start: datetime
    end: datetime
    kind: str
    existing_id: int | None = None


@dataclass(frozen=True)
class CapacityApplicationPlan:
    period_id: int
    allocation_percent: int
    effective_intervals: tuple
    retained_segment_ids: tuple
    retired_segment_ids: tuple
    new_segments: tuple
    future_segments: tuple
    requires_availability_consent: bool
    allocation_changed: bool
    requires_repreview: bool


def intersection(first, second):
    return merge_intervals((max(a,c), min(b,d)) for a,b in first for c,d in second
                           if max(a,c) < min(b,d))


def build_capacity_application_plan(snapshot):
    projection = build_scenario_capacity(snapshot)
    provider = projection['provider']
    now = snapshot.captured_at_utc
    effective = projection['effective_intervals']
    percent = projection['allocation_percent']
    changed = percent != snapshot.period['allocation_percent']
    old = sorted((r for r in snapshot.capacity_segments if r.get('retired_at_utc') is None),
                 key=lambda r: (r['start_at_utc'],r['end_at_utc']))
    if bool(old) and snapshot.active_version is None:
        raise ValueError('Capacity exists without an approved calendar.')
    if snapshot.active_version is not None and not old:
        raise ValueError('Original capacity is unavailable; reconciliation required.')
    ids = set()
    last_end = None
    originals = []
    retained = []
    for row in old:
        sid = row['capacity_segment_id']
        start, end = row['start_at_utc'], row['end_at_utc']
        kind = row['initial_capacity_kind']
        if (row['period_id'] != snapshot.period_id or sid in ids or end <= start
                or kind not in ('NORMAL','RESERVE') or (last_end is not None and start < last_end)):
            raise ValueError('Invalid or overlapping original capacity segments.')
        ids.add(sid)
        last_end = end
        clipped = future_intervals([(start,end)],now)
        if clipped:
            a,b = clipped[0]
            originals.append(PlannedSegment(a,b,kind,sid))
        else:
            retained.append(sid)  # elapsed segments remain historical evidence
    projected = tuple(sorted((PlannedSegment(w.start,w.end,w.kind)
                        for w in (*provider.normal_windows,*provider.reserve_windows)),
                        key=lambda w:w.start))
    # Only an explicit allocation change authorizes reclassification of existing time.
    if changed or snapshot.active_version is None:
        target = {kind: merge_intervals((w.start,w.end) for w in projected if w.kind==kind)
                  for kind in ('NORMAL','RESERVE')}
    else:
        extra = subtract_intervals(effective, [(s.start,s.end) for s in originals])
        extra_provider = DeadlineFocusCapacityProvider(extra,percent,provider.pattern,now=now)
        target = {}
        for kind,windows in [('NORMAL',extra_provider.normal_windows),('RESERVE',extra_provider.reserve_windows)]:
            existing = intersection([(s.start,s.end) for s in originals if s.kind==kind], effective)
            target[kind] = merge_intervals((*existing,*((w.start,w.end) for w in windows)))
    if intersection(target['NORMAL'],target['RESERVE']):
        raise ValueError('Planned normal and reserve capacity overlap.')
    if merge_intervals((*target['NORMAL'],*target['RESERVE'])) != effective:
        raise ValueError('Planned capacity does not cover effective availability.')
    kept, retired, fresh = [], [], []
    for segment in originals:
        if any(a<=segment.start and segment.end<=b for a,b in target[segment.kind]):
            kept.append(segment)
            retained.append(segment.existing_id)
        else:
            retired.append(segment.existing_id)
    for kind in ('NORMAL','RESERVE'):
        for a,b in subtract_intervals(target[kind], [(s.start,s.end) for s in kept if s.kind==kind]):
            fresh.append(PlannedSegment(a,b,kind))
    future = tuple(sorted((*kept,*fresh),key=lambda s:s.start))
    for block in snapshot.locked_blocks:
        if sum(s.kind==block['original_capacity_kind'] and s.start<=block['start_at_utc']
               and block['end_at_utc']<=s.end for s in future)!=1:
            raise ValueError('Capacity application conflicts with a student lock.')
    def geometry(windows):
        return tuple((s.start,s.end,s.kind) for s in windows)
    return CapacityApplicationPlan(snapshot.period_id,percent,effective,tuple(sorted(retained)),
        tuple(sorted(retired)),tuple(sorted(fresh,key=lambda s:s.start)),future,
        bool(snapshot.adjustments['availability'] or snapshot.adjustments['missed_blocks']),changed,
        geometry(future)!=geometry(projected))


def validate_planned_placements(plan, sessions, now):
    """Every proposed study/break block must fit exactly one future segment."""
    def parse(value):
        return datetime.fromisoformat(value) if isinstance(value,str) else value
    previous_end = None
    for row in sorted(sessions,key=lambda r:parse(r['start_at_utc'])):
        start,end = parse(row['start_at_utc']),parse(row['end_at_utc'])
        if (row['kind'] not in ('STUDY','BREAK') or start<=now or end<=start
                or start.second or start.microsecond or end.second or end.microsecond
                or (previous_end is not None and start<previous_end)):
            raise ValueError('Invalid or elapsed proposed placement.')
        matches = [s for s in plan.future_segments if s.kind==row['projected_capacity_kind']
                   and s.start<=start and end<=s.end]
        if len(matches)!=1:
            raise ValueError('Proposed placement lacks unique capacity provenance; regenerate preview.')
        previous_end=end


def validate_future_reservation_provenance(snapshot):
    """Read/lock old reservations before any retirement or release; caller owns transaction."""
    count=0
    for b in snapshot.approved_blocks:
        if b['block_kind'] not in ('STUDY','BREAK') or b['end_at_utc']<=snapshot.captured_at_utc:
            continue
        if b['start_at_utc']<=snapshot.captured_at_utc or b['has_activity']:
            raise ValueError('Ongoing or used future session requires reconciliation.')
        events=execute('''SELECT le.*,cs.period_id,cs.initial_capacity_kind,
            cs.start_at_utc AS segment_start,cs.end_at_utc AS segment_end,cs.retired_at_utc
            FROM capacity_ledger_events le JOIN capacity_segments cs
            ON cs.capacity_segment_id=le.capacity_segment_id
            WHERE le.approved_block_id=:id ORDER BY le.ledger_event_id FOR UPDATE''',
            {'id':b['approved_block_id']}).mappings().all()
        if len(events)!=1 or events[0]['event_kind']!='RESERVED':
            raise ValueError('Future reservation requires reconciliation.')
        e=events[0]
        seconds=(b['end_at_utc']-b['start_at_utc']).total_seconds()
        if (seconds<=0 or seconds%60 or e['affected_minutes']!=seconds//60
            or e['retired_at_utc'] is not None
            or e['period_id']!=snapshot.period_id or e['initial_capacity_kind']!=b['original_capacity_kind']
            or e['segment_start']>b['start_at_utc'] or e['segment_end']<b['end_at_utc']
            or e['capacity_segment_id'] not in {s['capacity_segment_id'] for s in snapshot.capacity_segments}):
            raise ValueError('Future reservation provenance mismatch.')
        count+=1
    return count
