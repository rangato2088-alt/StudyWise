"""Landing integration checks without creating accounts or sending email."""
from html.parser import HTMLParser
from app import create_app


class Markup(HTMLParser):
    def __init__(self, response):
        super().__init__()
        self.tags = []
        self.feed(response.get_data(as_text=True))

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def select(self, tag, **attrs):
        return [a for t, a in self.tags if t == tag and all(a.get(k) == v for k, v in attrs.items())]


def test_public_landing_and_auth_forms():
    app = create_app()
    app.config['TESTING'] = True
    with app.test_client() as client:
        response = client.get('/')
        assert response.status_code == 200
        html = Markup(response)
        assert html.select('body')[0]['data-initial-modal'] == ''
        assert not any('open' in d for d in html.select('dialog'))
        for kind in ('login', 'register'):
            assert html.select('dialog', id='modal-' + kind)
            form = html.select('form', id=kind + '-form')[0]
            assert form['method'] == 'post'
            assert form['action'].endswith('/auth/' + kind)
        tokens = html.select('input', name='csrf_token')
        assert len(tokens) == 2 and all(t['value'] for t in tokens)
        for field in ('display_name', 'confirm_password'):
            assert html.select('input', name=field)
        assert any(a.get('href', '').endswith('/auth/forgot-password') for a in html.select('a'))
        ids = [a['id'] for _, a in html.tags if 'id' in a]
        assert len(ids) == len(set(ids))


def test_direct_auth_links_render_selected_card():
    app = create_app()
    app.config['TESTING'] = True
    with app.test_client() as client:
        for kind in ('login', 'register'):
            response = client.get('/auth/' + kind)
            assert response.status_code == 200
            html = Markup(response)
            assert html.select('body')[0]['data-initial-modal'] == kind
            assert [d['id'] for d in html.select('dialog') if 'open' in d] == ['modal-' + kind]
            assert len(html.select('input', name='email')) == 1
