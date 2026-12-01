"""Read-only baseline rendering tests using saved result fixtures without MySQL."""
from runpy import run_path
from pathlib import Path

fixture = run_path(str(Path(__file__).with_name('test_what_if_comparison_ui_v6.py')))
context, render, block = (fixture[k] for k in ('context','render','block'))


def projection(ctx):
    html=render(ctx)
    return html.split('class="wi-expand wi-baseline wib-details"',1)[1].split('</details>',1)[0]


def test_baseline_is_not_approved_or_simulated():
    ctx=context()
    ctx['baseline']=[block(99,'Baseline exclusive task','2026-12-04','09:00','10:00',60)]
    html=render(ctx); baseline=projection(ctx)
    assert 'Baseline exclusive task' in baseline
    assert 'Data Science Exam' not in baseline
    assert html.count('Baseline exclusive task')==2  # title and data-title, baseline only
    assert 'not your approved calendar' in baseline
    assert baseline.startswith('><summary>')
    assert '<form' not in baseline and 'data-wic-block' not in baseline


def test_real_block_totals_and_types():
    ctx=context()
    ctx['baseline']=[block(1,'A','2026-12-01','08:00','08:35',35),block(None,'Break','2026-12-01','08:35','08:45',10,'BREAK'),block(None,'Reserve','2026-12-01','08:45','09:00',15,'RESERVE')]
    root=projection(ctx)
    for name,value in [('focus','0h 35m'),('break','0h 10m'),('reserve','0h 15m')]:
        assert f'data-wib-{name}>{value}</strong>' in root
    assert root.count('data-wib-block data-kind=')==3
    assert '<option value="reserve">' in root


def test_empty_projection_does_not_invent_blocks():
    ctx=context();ctx['baseline']=[]
    root=projection(ctx)
    assert 'No calendar blocks in this before projection.' in root
    assert 'data-wib-block data-kind=' not in root and '<option value="reserve">' not in root


def test_titles_escaped_and_controls_are_distinct():
    ctx=context();ctx['baseline']=[block(1,'<script>alert(1)</script>','2026-12-01','08:00','08:35',35)]
    root=projection(ctx)
    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in root
    assert '<script>' not in root
    assert 'data-wib-mode="timeline"' in root and 'data-wib-mode="days"' in root
    assert 'data-wib-controls hidden' in root


def test_recommendation_unchanged():
    ctx=context();ctx.update(recommendation_mode=True,can_recommendation_approve=True)
    html=render(ctx)
    assert 'data-wib-root' not in html and 'what_if_before_projection.js' not in html
    assert 'data-testid="recommendation-approve"' in html
