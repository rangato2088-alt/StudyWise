"""Explicit, verified calendar postponement. All writes share approval transaction."""
from collections import Counter
from datetime import datetime
import json
from app.services.schedule_persistence_service import execute
from app.services.what_if_application_inputs_service import lock_application_inputs
from app.services.what_if_atomic_approval_service import stage_scenario_approval
from app.services.task_postponement_service import stage_explicit_postponement


def single_postponement(adjustments):
    return bool(adjustments and len(adjustments['missed_blocks']) == 1 and
                not any(adjustments[k] for k in ('allocation','availability','workload','hypothetical_tasks')))


def time_key(row):
    def convert(value):
        value = datetime.fromisoformat(value) if isinstance(value,str) else value
        if not isinstance(value,datetime) or value.tzinfo is not None:
            raise ValueError('Invalid postponement timestamp.')
        return value
    a,b = convert(row['start_at_utc']),convert(row['end_at_utc'])
    if b <= a:
        raise ValueError('Invalid postponement duration.')
    return a,b


def prove_later_move(original, before, after):
    """Require exactly one equal-duration later replacement for this task."""
    tid = original['task_id']
    def placements(rows):
        return Counter(time_key(r) for r in rows if r.get('block_kind',r.get('kind'))=='STUDY' and r['task_id']==tid)
    previous, proposed = placements(before), placements(after)
    old = time_key(original)
    if any(n != 1 for n in (*previous.values(),*proposed.values())) or previous[old]!=1:
        raise ValueError('Ambiguous original postponement placement.')
    removed, added = previous-proposed, proposed-previous
    if removed != Counter({old:1}) or sum(added.values())!=1:
        raise ValueError('Postponement requires one replacement and unchanged other sessions of this task.')
    replacement = next(iter(added))
    if replacement[0] < old[1] or replacement[1]-replacement[0] != old[1]-old[0]:
        raise ValueError('Replacement must be later and have the same focus duration.')
    return replacement


def stage_confirmed_postponement(user_id, proposal_id, *, confirmed=False, availability_confirmed=False, postponement_confirmed=False):
    """Internal helper. Caller MUST roll back on any exception and commit only on success."""
    if confirmed is not True or availability_confirmed is not True or postponement_confirmed is not True:
        raise ValueError('Separate calendar, availability and postponement confirmation required.')
    snap, summary = lock_application_inputs(user_id, proposal_id)
    if snap.user_id != user_id or snap.active_version is None or not single_postponement(snap.adjustments):
        raise ValueError('Select exactly one missed study session with no other scenario adjustments.')
    bid = snap.adjustments['missed_blocks'][0]['approved_block_id']
    matches = [r for r in snap.approved_blocks if r['approved_block_id']==bid]
    if len(matches)!=1:
        raise ValueError('Original study session not found.')
    old = matches[0]
    if old['block_kind']!='STUDY' or old['version_id']!=snap.base_version_id or old['start_at_utc']<=snap.captured_at_utc or old['is_locked'] or old['has_activity']:
        raise ValueError('Original session cannot be postponed.')
    previous = tuple(r for r in snap.approved_blocks if r['start_at_utc']>snap.captured_at_utc)
    replacement = prove_later_move(old,previous,summary['comparison']['simulated']['sessions'])
    # This precedes the second locked snapshot in atomic approval, so event time
    # cannot be later than the timestamp that supersedes the original version.
    event = stage_explicit_postponement(user_id,bid,confirmed=True)
    version = stage_scenario_approval(user_id,proposal_id,confirmed=True,availability_confirmed=True)
    rows = execute('''SELECT ab.* FROM approved_schedule_blocks ab
        JOIN approved_schedule_versions av ON av.version_id=ab.version_id
        JOIN planning_periods pp ON pp.period_id=av.period_id
        WHERE av.version_id=:version AND av.approved_proposal_id=:pid
          AND av.period_id=:period AND pp.user_id=:uid AND av.superseded_at_utc IS NULL
        ORDER BY ab.start_at_utc,ab.approved_block_id FOR UPDATE''',
        dict(version=version,pid=proposal_id,period=snap.period_id,uid=user_id)).mappings().all()
    if prove_later_move(old,previous,rows)!=replacement:
        raise ValueError('Approved postponement differs from confirmed preview.')
    moved = [r for r in rows if r['block_kind']=='STUDY' and r['task_id']==old['task_id'] and time_key(r)==replacement]
    if len(moved)!=1:
        raise ValueError('Approved replacement is ambiguous.')
    saved = execute("SELECT summary FROM schedule_proposals WHERE proposal_id=:pid AND period_id=:period AND proposal_status='APPROVED' FOR UPDATE",dict(pid=proposal_id,period=snap.period_id)).scalar_one()
    payload = json.loads(saved)
    if payload.get('applied_version_id')!=version or 'explicit_postponement' in payload:
        raise ValueError('Invalid postponement approval evidence.')
    payload['explicit_postponement'] = dict(event_id=event,original_block_id=bid,replacement_block_id=moved[0]['approved_block_id'])
    encoded = json.dumps(payload,ensure_ascii=True,separators=(',',':'))
    if len(encoded.encode('utf-8'))>65535:
        raise ValueError('Postponement evidence exceeds proposal summary limit.')
    execute('UPDATE schedule_proposals SET summary=:summary WHERE proposal_id=:pid',dict(summary=encoded,pid=proposal_id))
    return version


def collect_verified_postponements(user_id, now):
    """Require persisted approval proof, not just an event or a superseded version."""
    if type(user_id) is not int or user_id<=0:
        raise ValueError('Invalid student identifier.')
    rows = execute('''SELECT pe.postponement_event_id AS event_id,pp.user_id,ab.task_id,
        pe.event_at_utc AS postponed_at_utc,ab.approved_block_id AS original_block_id,
        nb.approved_block_id AS replacement_block_id,nv.version_id AS replacement_version_id,sp.summary
        FROM task_postponement_events pe
        JOIN approved_schedule_blocks ab ON ab.approved_block_id=pe.approved_block_id
        JOIN approved_schedule_versions av ON av.version_id=ab.version_id
        JOIN planning_periods pp ON pp.period_id=av.period_id
        JOIN executable_tasks et ON et.task_id=ab.task_id
        JOIN main_tasks mt ON mt.main_task_id=et.main_task_id
        JOIN approved_schedule_versions nv ON nv.period_id=av.period_id AND nv.version_number=av.version_number+1
        JOIN schedule_proposals sp ON sp.proposal_id=nv.approved_proposal_id AND sp.period_id=pp.period_id
        JOIN approved_schedule_blocks nb ON nb.version_id=nv.version_id AND nb.task_id=ab.task_id
        WHERE pp.user_id=:uid AND mt.user_id=:uid AND mt.deleted_at_utc IS NULL
          AND ab.block_kind='STUDY' AND nb.block_kind='STUDY'
          AND sp.proposal_reason='WHAT_IF' AND sp.proposal_status='APPROVED' AND sp.scenario_id IS NOT NULL
          AND av.superseded_at_utc=nv.approved_at_utc AND pe.event_at_utc<=av.superseded_at_utc
          AND pe.event_at_utc<ab.start_at_utc AND pe.event_at_utc<=:now AND nv.approved_at_utc<=:now
          AND nb.start_at_utc>=ab.end_at_utc
          AND TIMESTAMPDIFF(SECOND,ab.start_at_utc,ab.end_at_utc)=TIMESTAMPDIFF(SECOND,nb.start_at_utc,nb.end_at_utc)
        ORDER BY pe.event_at_utc,pe.postponement_event_id,nb.approved_block_id''',dict(uid=user_id,now=now)).mappings().all()
    result = {}
    for r in rows:
        try:
            summary = json.loads(r['summary'] or '{}')
        except (TypeError,ValueError):
            continue
        if not isinstance(summary,dict) or summary.get('applied_version_id')!=r['replacement_version_id']:
            continue
        proof = dict(event_id=r['event_id'],original_block_id=r['original_block_id'],replacement_block_id=r['replacement_block_id'])
        if summary.get('explicit_postponement')!=proof:
            continue
        if r['user_id']!=user_id:
            raise ValueError('Foreign postponement evidence.')
        result[r['event_id']]=dict(event_id=r['event_id'],user_id=user_id,task_id=r['task_id'],postponed_at_utc=r['postponed_at_utc'],event_kind='EXPLICIT_POSTPONEMENT')
    return tuple(result.values())
