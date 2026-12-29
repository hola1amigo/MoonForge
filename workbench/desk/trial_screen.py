"""Evaluate bounded edits against declared spatial limits before buying any images."""
from math import isfinite


def screen(original, proposals, limits, measure):
    """measure(full_controls) returns {zone: peak, ...}, including 'peak' for the whole object.

    Units belong to the caller. Every measurement starts at the same verified pose.
    Retry the compatible subset once. Never pick a winner or silently change the input.
    """
    def scalar(v):
        return type(v) in (float, int) and isfinite(v)
    if (not proposals or not original or not all(map(scalar, original.values())) or
            not limits or 'peak' in limits or any(not scalar(x) or x<0 for x in limits.values())):
        raise ValueError('Expected finite controls and explicit nonnegative region limits')
    checked = {}
    def inspect(changes):
        if not changes or not changes.keys() <= original.keys() or not all(map(scalar, changes.values())):
            raise ValueError('Expected known controls with absolute values')
        edits = {k: v for k,v in sorted(changes.items()) if original[k] != v}
        key = tuple(edits.items())
        if key not in checked:
            measured = dict(measure({**original, **edits}))
            if (not {'peak', *limits} <= measured.keys() or
                    any(not scalar(x) or x<0 or x>measured['peak'] for x in measured.values())):
                raise ValueError('Incomplete or inconsistent peak measurements')
            over = [k for k,v in limits.items() if measured[k]>v]
            state = 'outside' if over else 'unchanged' if measured['peak']==0 else 'inspect'
            checked[key] = dict(edits=edits, peak=measured, over=over, state=state)
        return checked[key]
    if inspect(original)['state'] != 'unchanged':
        raise ValueError('Baseline is not the declared source')
    rows = []
    for request in proposals:
        first = inspect(request)
        row = dict(request=request, combined=first, parts=[], retry=None)
        final = first
        if first['over'] and len(first['edits'])>1:
            keep = {}
            for k,v in first['edits'].items():
                part = inspect({k:v})
                row['parts'].append(part)
                if part['state']=='inspect':
                    keep[k]=v
            if keep and keep != first['edits']:
                final = row['retry'] = inspect(keep)
        row['preview'] = final['edits'] if final['state']=='inspect' else None
        rows.append(row)
    return dict(limits=limits, evaluations=len(checked), rows=rows)
