from pathlib import Path
import pytest
from jinja2 import Environment
ROOT=Path(__file__).resolve().parents[2]
PAGES=['recommendations/index','recommendations/detail','billing/index','billing/checkout']
def template(name):return (ROOT/'app/templates'/f'{name}.html').read_text(encoding='utf-8-sig')
@pytest.mark.parametrize('name',PAGES)
def test_shared_design(name):
    s=template(name); Environment().parse(s)
    assert 'css/premium_workspace.css' in s and 'aria-label="Premium workspace"' in s
@pytest.mark.parametrize('name,marker',[('recommendations/index','recommendations.generate'),('recommendations/detail','recommendations.preview_duration'),('recommendations/detail','recommendations.dismiss'),('billing/index','billing.checkout'),('billing/index','billing.cancel')])
def test_existing_controls(name,marker):
    s=template(name);assert marker in s and 'csrf_token()' in s
def test_benefits_and_sandbox():
    assert 'sw-plan-compare' in template('billing/index')
    assert 'No real payment is collected here' in template('billing/checkout')
    assert 'decision.allowed' in template('recommendations/index')
    css=(ROOT/'app/static/css/premium_workspace.css').read_text(encoding='utf-8')
    assert all(x in css for x in ('@media','data-theme="dark"',':focus-visible'))
