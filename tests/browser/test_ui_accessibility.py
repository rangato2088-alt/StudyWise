from pathlib import Path
import pytest
from jinja2 import Environment, FileSystemLoader
ROOT = Path(__file__).resolve().parents[2]
CSS = ROOT / 'app/static/css/accessibility.css'
BASE = ROOT / 'app/templates/base.html'

@pytest.mark.parametrize('marker', [':focus-visible', 'prefers-reduced-motion', 'forced-colors: active', '.skip-link:focus', 'font-size: 16px', 'min-height: 44px', 'max-width: 100%'])
def test_accessibility_styles(marker):
    assert marker in CSS.read_text(encoding='utf-8')

def test_shared_stylesheet():
    assert "filename='css/accessibility.css'" in BASE.read_text(encoding='utf-8-sig')

def test_skip_target_preserved():
    source = BASE.read_text(encoding='utf-8-sig')
    assert 'href="#main-content"' in source
    assert 'id="main-content" tabindex="-1"' in source

def test_base_template_parses():
    env = Environment(loader=FileSystemLoader(ROOT/'app/templates'))
    env.parse(BASE.read_text(encoding='utf-8-sig'))
