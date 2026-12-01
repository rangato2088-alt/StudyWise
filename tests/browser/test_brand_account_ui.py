from pathlib import Path
from types import SimpleNamespace
from flask import Flask, g, render_template
import pytest

ROOT = Path(__file__).resolve().parents[2]

@pytest.fixture
def app():
    app = Flask(__name__, template_folder=str(ROOT / 'app/templates'), static_folder=str(ROOT / 'app/static'))
    app.secret_key = 'brand-ui-test-only'
    app.jinja_env.globals['csrf_token'] = lambda: 'test-csrf'
    app.add_url_rule('/academic-dashboard/', endpoint='dashboard.index', view_func=lambda: '')
    return app

def render(app, user=None):
    with app.test_request_context('/academic-dashboard/'):
        if user is not None:
            g.current_user = user
        return render_template('base.html')

def test_brand_is_local(app):
    body = render(app)
    assert '/static/images/studywise_brand_icon.png' in body
    assert '/static/images/studywise_brand_favicon.ico' in body
    assert (ROOT / 'app/static/images/studywise_brand_icon.png').is_file()

def test_guest_has_no_account_chip(app):
    assert 'class="sw-account-chip"' not in render(app)

def test_signed_in_name_and_initials(app):
    body = render(app, SimpleNamespace(display_name='Sample Student'))
    assert 'Signed in as Sample Student' in body
    assert '>SS</span>' in body
    assert 'method="post" action="/auth/logout"' in body
    assert 'name="csrf_token" value="test-csrf"' in body

def test_user_name_is_escaped(app):
    body = render(app, SimpleNamespace(display_name='<script>alert(1)</script>'))
    assert '<script>alert(1)</script>' not in body
    assert '&lt;script&gt;' in body

def test_missing_name_fallback(app):
    assert 'Signed-in student' in render(app, SimpleNamespace(user_id=1))
