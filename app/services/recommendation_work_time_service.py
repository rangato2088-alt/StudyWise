"""Internal work-time analysis; no writes. Caller must supply owned availability."""
from collections import defaultdict
from datetime import timedelta
from fractions import Fraction
from zoneinfo import ZoneInfo
from datetime import timezone
from app.services.recommendation_readiness_service import comparable_key, evaluate_history_readiness


def analyze_work_time(history, availability):
    """Availability is trusted UTC (start,end) pairs for the selected period.
    Return evidence only; calendar feasibility and application are separate.
    """
    if not evaluate_history_readiness(history)['types']['WORK_TIME']['type_ready']:
        return None
    groups = defaultdict(lambda: defaultdict(dict))
    seen = {}
    for row in history['sessions']:
        sid = row['session_id']
        if sid in seen and seen[sid] != row:
            raise ValueError('Conflicting session evidence.')
        seen[sid] = row
        key = comparable_key(row)
        if key is None or row.get('outcome') not in ('COMPLETED','PARTIAL','NOT_COMPLETED'):
            continue
        groups[key][row['local_start_hour']//6][sid] = row
    zone = ZoneInfo(history['timezone_name'])
    now = history['as_of_utc']
    slots = []
    for start,end in availability:
        if start.tzinfo is not None or end.tzinfo is not None or end <= start:
            raise ValueError('Expected positive naive UTC availability.')
        start = max(start,now)
        if end <= start:
            continue
        # Minute-level local classification, including timezone transitions.
        start = start.replace(second=0,microsecond=0) + (timedelta(minutes=1) if start.second or start.microsecond else timedelta())
        end = end.replace(second=0,microsecond=0)
        current = start
        run = None
        while current < end:
            local = current.replace(tzinfo=timezone.utc).astimezone(zone)
            key = (local.date(),local.hour//6,local.utcoffset())
            if run is None or run[0] != key:
                if run is not None: slots.append((run[0][1],run[1],current))
                run = (key,current)
            current += timedelta(minutes=1)
        if run is not None: slots.append((run[0][1],run[1],end))
    candidates = []
    for key, windows in groups.items():
        eligible = {w:rows for w,rows in windows.items() if len(rows)>=3}
        rates = {w:Fraction(sum(r['outcome']=='COMPLETED' for r in rows.values()),len(rows)) for w,rows in eligible.items()}
        for w,rate in rates.items():
            for other,baseline in rates.items():
                if rate-baseline < Fraction(1,5): continue
                for window,start,end in slots:
                    if window!=w or end-start<timedelta(minutes=25): continue
                    candidates.append((rate-baseline,rate,len(eligible[w])+len(eligible[other]),start,end,w,other,key,eligible[w],eligible[other],baseline))
    if not candidates: return None
    best = sorted(candidates,key=lambda c:(-c[0],-c[1],-c[2],c[3],c[5],c[6],repr(c[7])))[0]
    diff,rate,count,start,end,w,other,key,rows,comparison,baseline = best
    return {'recommendation_type':'WORK_TIME','start_at_utc':start,'end_at_utc':end,
            'timezone_name':str(zone),'preferred_window':w,'comparison_window':other,
            'comparable_key':key,'preferred_completed':sum(r['outcome']=='COMPLETED' for r in rows.values()),
            'preferred_count':len(rows),'comparison_completed':sum(r['outcome']=='COMPLETED' for r in comparison.values()),
            'comparison_count':len(comparison),'work_log_ids':tuple(sorted({r['work_log_id'] for r in list(rows.values())+list(comparison.values())})),
            'history_start_date':history['history_start_date'],'history_end_date':history['history_end_date'],
            'reason':'Comparable sessions show a higher recorded task-completion rate in this window.',
            'limitation':'Observational task-completion evidence, not a measure of learning or causal productivity. Interruptions and calendar feasibility are not evaluated.'}
