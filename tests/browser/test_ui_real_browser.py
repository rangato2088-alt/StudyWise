"""Desktop/mobile smoke checks using the existing temporary student fixture."""
import pytest
from playwright.sync_api import expect
from test_study_progress_browser import browser_student, logged_in_page

PAGES = [
    ('Overview', '/academic-dashboard/'),
    ('Availability', '/availability/{period_id}'),
    ('Academic tasks', '/tasks/'),
    ('Calendar & plans', '/planning/'),
    ('Open calendar', '/schedules/{period_id}/'),
    ('Focus timer', '/study-timer/'),
    ('Progress reviews', '/study-progress/'),
    ('Study history', '/study-history/'),
    ('What-if simulator', '/what-if/period/{period_id}'),
    ('Recommendations', '/recommendations/'),
    ('Plans & billing', '/billing/'),
    ('Study preferences', '/onboarding/'),
]

@pytest.mark.parametrize('width,height', [(1440,900),(390,844)], ids=['desktop','mobile'])
def test_responsive_workspace(logged_in_page, live_server, browser_student, width, height, tmp_path):
    page = logged_in_page
    page.set_viewport_size({'width': width, 'height': height})
    errors = []
    current_errors = []
    page.on('pageerror', lambda error: current_errors.append(str(error)))
    print(f'Screenshots: {tmp_path}')
    for index, (label, path) in enumerate(PAGES):
        current_errors.clear()
        path = path.format(period_id=browser_student["period_id"])
        try:
            response = page.goto(live_server + '/academic-dashboard/')
            assert response and response.ok
            if width < 900:
                menu = page.locator('.sw-mobile-nav')
                expect(menu).to_be_visible()
                if menu.get_attribute('open') is None:
                    menu.locator('summary').click()
                navigation = menu
            else:
                navigation = page.locator('.sw-desktop-nav')
                expect(navigation).to_be_visible()
            navigation.get_by_role('link', name=label, exact=True).click()
            page.wait_for_load_state('domcontentloaded')
            assert page.url.rstrip('/') == (live_server + path).rstrip('/'), page.url
            expect(page.locator('#main-content')).to_be_visible()
            expect(page.locator('#main-content h1').first).to_be_visible()
            for theme in ('light', 'dark'):
                page.locator(f'[data-theme-option="{theme}"]').click()
                expect(page.locator('html')).to_have_attribute('data-theme', theme)
                page.screenshot(path=str(tmp_path / f'{width}-{index:02}-{theme}.png'), full_page=True, animations='disabled')
                dimensions = page.evaluate('''() => ({width: document.documentElement.clientWidth, scroll: document.documentElement.scrollWidth})''')
                if dimensions['scroll'] > dimensions['width'] + 2:
                    errors.append(f'{label}/{theme}: horizontal overflow {dimensions}')
            page.reload(wait_until='domcontentloaded')
            expect(page.locator('html')).to_have_attribute('data-theme', 'dark')
        except Exception as exc:
            errors.append(f'{label}: {exc}')
            try:
                page.screenshot(path=str(tmp_path / f'{width}-{index:02}-failure.png'), full_page=True, timeout=5000)
            except Exception:
                pass
        errors.extend(f'{label}: JavaScript error: {e}' for e in current_errors)
    assert not errors, '\n'.join(errors)
