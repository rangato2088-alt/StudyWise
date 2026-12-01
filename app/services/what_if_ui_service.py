"""Presentation-only explanation of persisted placement changes.

A moved equivalent is reported only for an unambiguous one-to-one pair of
removed and added STUDY blocks for the same study unit and duration. It is
not a claim of persistent block identity. Other changes remain add/remove.
"""
from collections import defaultdict
from datetime import datetime


def explain_placements(comparison):
    removed, added = [], []
    for change in comparison.get('calendar_changes', ()):
        if change['kind'] == 'REMOVE' and change.get('before'):
            removed.append(change['before'])
        elif change['kind'] == 'ADD' and change.get('after'):
            added.append(change['after'])

    def group(rows):
        groups = defaultdict(list)
        for index, row in enumerate(rows):
            if row['kind'] != 'STUDY' or row.get('task_id') is None:
                continue
            duration = (datetime.fromisoformat(row['end_at_utc']) -
                        datetime.fromisoformat(row['start_at_utc']))
            groups[(row['task_id'], duration)].append(index)
        return groups

    old, new = group(removed), group(added)
    moves, paired_old, paired_new = [], set(), set()
    for key, old_indices in old.items():
        new_indices = new.get(key, ())
        if len(old_indices) != 1 or len(new_indices) != 1:
            continue
        i, j = old_indices[0], new_indices[0]
        if removed[i]['start_at_utc'] == added[j]['start_at_utc']:
            continue
        moves.append({'before': removed[i], 'after': added[j]})
        paired_old.add(i)
        paired_new.add(j)
    return {'moves': moves,
            'removed': [r for i, r in enumerate(removed) if i not in paired_old],
            'added': [r for i, r in enumerate(added) if i not in paired_new]}
