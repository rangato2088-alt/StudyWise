"""Persist approved availability using existing one-date rules and occurrences.
Caller holds student/period locks and owns rollback. Never commits.
"""
from datetime import timezone
from zoneinfo import ZoneInfo
from app.services.schedule_persistence_service import execute
from app.services.availability_occurrence_service import local_to_utc
from app.services.what_if_capacity_service import merge_intervals, future_intervals, minute_ceiling
from app.services.what_if_capacity_application_service import build_capacity_application_plan


def stage_availability_changes(snapshot, plan, *, confirmed=False):
    if not plan.requires_availability_consent:
        return False
    if confirmed is not True:
        raise ValueError('Explicit availability consent is required.')
    if plan != build_capacity_application_plan(snapshot):
        raise ValueError('Availability plan differs from locked inputs.')
    now = snapshot.captured_at_utc
    cutoff = minute_ceiling(now)
    original = [(r['start_at_utc'],r['end_at_utc']) for r in snapshot.availability]
    if future_intervals(original,now) == plan.effective_intervals:
        return False
    # Preserve elapsed availability and the unbookable partial current minute.
    historical = [(a,min(b,cutoff)) for a,b in original if a<cutoff]
    target = merge_intervals((*historical,*plan.effective_intervals))
    zone = ZoneInfo(snapshot.preferences['timezone_name'])
    # Existing rules cannot represent midnight-crossing or ambiguous local times.
    # Fail before writing instead of silently shortening the approved intervals.
    prepared = []
    for a,b in target:
        x=a.replace(tzinfo=timezone.utc).astimezone(zone)
        y=b.replace(tzinfo=timezone.utc).astimezone(zone)
        if (x.date()!=y.date() or x.time()>=y.time() or
                x.second or x.microsecond or y.second or y.microsecond or
                not snapshot.period['start_date']<=x.date()<=snapshot.period['end_date']):
            raise ValueError('Approved availability cannot be represented by same-day local rules.')
        if local_to_utc(x.date(),x.time(),zone)!=a or local_to_utc(y.date(),y.time(),zone)!=b:
            raise ValueError('Approved availability timezone round-trip failed.')
        prepared.append((x.date(),x.time().isoformat(),y.time().isoformat(),a,b))
    params={'period':snapshot.period_id,'uid':snapshot.user_id}
    rows=execute("""SELECT ao.* FROM availability_occurrences ao JOIN availability_rules ar
        ON ar.availability_rule_id=ao.availability_rule_id WHERE ar.period_id=:period
        AND ar.is_enabled=TRUE ORDER BY ao.start_at_utc,ao.end_at_utc,ao.occurrence_id FOR UPDATE""",params).mappings().all()
    if [dict(r) for r in rows]!=[dict(r) for r in snapshot.availability]:
        raise ValueError('Availability changed after snapshot.')
    # Disable rather than delete: old occurrence IDs may be referenced by ledger segments.
    execute('UPDATE availability_rules SET is_enabled=FALSE WHERE period_id=:period AND is_enabled=TRUE',params)
    for day,start,end,a,b in prepared:
        rule=execute("""INSERT INTO availability_rules(period_id,rule_kind,specific_local_date,
            start_local_time,end_local_time,is_enabled) VALUES (:period,'ONE_DATE',:day,:start,:end,TRUE)""",
            {**params,'day':day,'start':start,'end':end}).lastrowid
        execute("""INSERT INTO availability_occurrences(availability_rule_id,local_date,start_at_utc,end_at_utc)
            VALUES (:rule,:day,:a,:b)""",{'rule':rule,'day':day,'a':a,'b':b})
    actual=execute("""SELECT ao.start_at_utc,ao.end_at_utc FROM availability_occurrences ao
        JOIN availability_rules ar ON ar.availability_rule_id=ao.availability_rule_id
        WHERE ar.period_id=:period AND ar.is_enabled=TRUE""",params).all()
    if merge_intervals(actual)!=target:
        raise ValueError('Persisted availability differs from approved plan.')
    changed=execute('UPDATE planning_periods SET input_revision=input_revision+1 WHERE period_id=:period AND user_id=:uid',params)
    if changed.rowcount!=1:
        raise ValueError('Planning period ownership changed.')
    return True
