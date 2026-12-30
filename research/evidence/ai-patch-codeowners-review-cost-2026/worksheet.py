#!/usr/bin/env python3
"""Convert synthetic team sets into declared cost scenarios, not telemetry."""
import csv
from decimal import Decimal as D
import json
import sys


def build(fixture):
    variants = fixture['variants']
    rows = []
    for case, variant, cleanup, minutes in [
        ('cross_fast', 'cross_owner', 5, 12),
        ('cross_equal', 'cross_owner', 11, 12),
        ('cross_slow', 'cross_owner', 17, 12),
        ('cross_zero_labor_control', 'cross_owner', 5, 0),
        ('same_owner_control', 'same_owner', 5, 12),
    ]:
        before, after = (set(variants[k]['teams']) for k in (variant, 'minimal'))
        if not after <= before:
            raise ValueError('The narrowed patch adds a team; simple delta does not apply.')
        removed = before - after
        author_rate, review_rate, retest, fee = D(120), D(150), 3, D(2)
        author_cost = D(cleanup + retest) * author_rate / 60 + fee
        labor = len(removed) * D(minutes) * review_rate / 60
        net = labor - author_cost
        crossover = (labor - fee) * 60 / author_rate - retest
        decision = 'narrow' if net > 0 else 'keep_on_labor_alone' if net < 0 else 'tie'
        rows.append(dict(
            scenario=case, input_type='hypothetical', wider_variant=variant,
            removed_candidate_teams=';'.join(sorted(removed)),
            removed_candidate_count=len(removed),
            removed_teams_that_would_work=len(removed) if minutes else 0,
            author_cleanup_min=cleanup, author_active_retest_min=retest,
            reviewer_min_per_removed_working_team=minutes, author_usd_per_hour=author_rate,
            reviewer_usd_per_hour=review_rate, incremental_retry_fee_usd=str(f'{fee:.2f}'),
            avoided_review_usd=f'{labor:.2f}', narrowing_cost_usd=f'{author_cost:.2f}',
            net_if_narrow_usd=f'{net:.2f}', break_even_cleanup_min=str(crossover) if crossover >= 0 else 'none',
            decision=decision,
        ))
    assert [r['decision'] for r in rows[:3]] == ['narrow','tie','keep_on_labor_alone']
    assert all(r['avoided_review_usd'] == '0.00' and r['decision'] == 'keep_on_labor_alone' for r in rows[3:])
    return rows


if __name__ == '__main__':
    with open(sys.argv[1], encoding='utf-8') as f:
        result = build(json.load(f))
    out = csv.DictWriter(sys.stdout, fieldnames=list(result[0]), lineterminator='\n')
    out.writeheader()
    out.writerows(result)
