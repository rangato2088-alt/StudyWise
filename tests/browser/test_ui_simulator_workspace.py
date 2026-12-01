from pathlib import Path
import pytest
from jinja2 import Environment
ROOT=Path(__file__).resolve().parents[2]
def template(name):
    return (ROOT/'app/templates/what_if'/f'{name}.html').read_text(encoding='utf-8-sig')
@pytest.mark.parametrize('name',['index','detail','preview'])
def test_simulator_template(name):
    source=template(name)
    Environment().parse(source)
    assert 'css/simulator_workspace.css' in source
@pytest.mark.parametrize('name,marker',[('index','scenario-create'),('detail','scenario-generate'),('detail','scenario-discard'),('preview','what-if-apply'),('preview','availability_confirmed'),('preview','postponement_confirmed')])
def test_existing_controls(name,marker):
    assert marker in template(name)
def test_comparison_design():
    source=template('preview')
    assert all(x in source for x in ('sw-wi-metrics','sw-wi-risk','calendar_blocks(baseline)','calendar_blocks(simulated)','calendar_blocks(approved)','what-if-stale'))
    css=(ROOT/'app/static/css/simulator_workspace.css').read_text(encoding='utf-8')
    assert '@media' in css and ':focus-visible' in css
