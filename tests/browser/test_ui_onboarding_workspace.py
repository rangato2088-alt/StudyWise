from pathlib import Path
from html.parser import HTMLParser
from types import SimpleNamespace
import pytest
from jinja2 import Environment, FileSystemLoader
ROOT=Path(__file__).resolve().parents[2]
@pytest.mark.parametrize('name', ['register', 'login', 'verify_email', 'onboarding', 'forgot_password', 'reset_password', 'verify_reset_otp'])
def test_auth_template(name):
    path=ROOT/'app/templates'/ (name+'.html')
    raw=path.read_text(encoding='utf-8-sig')
    Environment().parse(raw)
    if name not in ('login', 'register'):
        assert 'css/onboarding_workspace.css' in raw
        assert 'csrf_token()' in raw
        return

    # Login and registration now include the shared landing template.
    # Check the actual rendered markup rather than the old file's contents.
    env = Environment(loader=FileSystemLoader(ROOT/'app/templates'), autoescape=True)

    def url_for(endpoint, **values):
        if endpoint == 'static':
            return '/static/' + values['filename']
        return '/auth/' + endpoint.split('.')[-1].replace('_', '-')

    token = 'test-csrf-token'
    html = env.get_template(name + '.html').render(
        url_for=url_for,
        csrf_token=lambda: token,
        get_flashed_messages=lambda **kwargs: [],
        request=SimpleNamespace(method='GET', script_root='', form={}),
    )

    class Markup(HTMLParser):
        def __init__(self):
            super().__init__()
            self.tags = []
            self.forms = []
            self.active_form = None

        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            self.tags.append((tag, attrs))
            if tag == 'form':
                self.active_form = (attrs, [])
                self.forms.append(self.active_form)
            elif tag == 'input' and self.active_form is not None:
                self.active_form[1].append(attrs)

        def handle_endtag(self, tag):
            if tag == 'form':
                self.active_form = None

    markup = Markup()
    markup.feed(html)
    assert any(tag == 'link' and attrs.get('rel') == 'stylesheet'
               and attrs.get('href') == '/static/css/start_page.css'
               for tag, attrs in markup.tags)
    assert (ROOT/'app/static/css/start_page.css').is_file()
    assert [attrs.get('id') for tag, attrs in markup.tags
            if tag == 'dialog' and 'open' in attrs] == ['modal-' + name]
    assert len(markup.forms) == 1
    form, inputs = markup.forms[0]
    assert form.get('id') == name + '-form'
    assert form.get('method', '').lower() == 'post'
    assert form.get('action') == '/auth/' + name
    tokens = [attrs for attrs in inputs if attrs.get('name') == 'csrf_token']
    assert len(tokens) == 1
    assert tokens[0].get('type') == 'hidden' and tokens[0].get('value') == token
    expected = {'email', 'password'}
    if name == 'register':
        expected.update(('display_name', 'confirm_password'))
    assert expected <= {attrs.get('name') for attrs in inputs}


def test_setup_options_preserved():
    raw=(ROOT/'app/templates/onboarding.html').read_text(encoding='utf-8-sig')
    for token in ('25_5','35_10','50_10','UNSURE','temporary_trial','consent_granted','timezone_name','onboarding.setup'):
        assert token in raw
    assert 'aria-current="step"' in raw
    assert 'id="sw-device-timezone" hidden' in raw

def test_device_timezone_is_opt_in():
    js=(ROOT/'app/static/js/onboarding_workspace.js').read_text()
    assert "addEventListener('click'" in js
    assert 'resolvedOptions().timeZone' in js
    assert 'submit(' not in js and 'fetch(' not in js

def test_mobile_and_motion_styles():
    css=(ROOT/'app/static/css/onboarding_workspace.css').read_text()
    assert '@media(max-width:600px)' in css
    assert 'prefers-reduced-motion:reduce' in css
    assert ':focus-within' in css
