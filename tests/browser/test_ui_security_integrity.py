"""Security smoke checks against temporary student records and live Flask routes."""
import pytest
from sqlalchemy.exc import IntegrityError, OperationalError
from playwright.sync_api import expect
from test_study_progress_browser import browser_student, logged_in_page
from app.extensions import db
from app.services.schedule_persistence_service import execute


def main_id(student):
    db.session.rollback()
    result = execute("SELECT main_task_id FROM executable_tasks WHERE task_id=:id", {'id': student['task_id']}).scalar_one()
    db.session.rollback()
    return result


def test_anonymous_workspace_denied(page, live_server):
    for path in ('/auth/workspace', '/tasks/', '/academic-dashboard/'):
        response = page.request.get(live_server + path, max_redirects=0)
        assert response.status in (302, 303, 401, 403), (path, response.status)
        if response.status in (302, 303):
            assert '/auth/login' in response.headers.get('location', '')


def test_csrf_required(logged_in_page, live_server, browser_student):
    page = logged_in_page
    mid = main_id(browser_student)
    for path in (f'/tasks/{mid}/delete', '/auth/logout'):
        response = page.request.post(live_server + path, form={}, max_redirects=0)
        assert response.status == 400, (path, response.status)
    db.session.rollback()
    assert execute('SELECT deleted_at_utc FROM main_tasks WHERE main_task_id=:id', {'id': mid}).scalar_one() is None
    db.session.rollback()
    response = page.goto(live_server + '/auth/workspace')
    assert response and response.ok
    assert '/academic-dashboard/' in page.url
    expect(page.locator('#main-content h1')).to_have_text('Academic dashboard')


def test_foreign_task_denied(logged_in_page, live_server, browser_student, students):
    page = logged_in_page
    mid = main_id(browser_student)
    other = next(uid for uid in students if uid != browser_student['user_id'])
    # Create a parent-only fixture under the second test student. No real user records touched.
    foreign = None
    try:
        foreign = execute("""INSERT INTO main_tasks (user_id, task_type_id, other_task_type_name, title, task_kind, importance)
            SELECT :other, task_type_id, other_task_type_name, 'Security isolation fixture', task_kind, importance
            FROM main_tasks WHERE main_task_id=:id""", {'other': other, 'id': mid}).lastrowid
        db.session.commit()
        assert foreign
        assert page.request.get(f'{live_server}/tasks/{foreign}', max_redirects=0).status == 404
        page.goto(live_server + '/academic-dashboard/')
        token = page.locator('input[name="csrf_token"]').first.input_value()
        response = page.request.post(f'{live_server}/tasks/{foreign}/delete', form={'csrf_token': token}, max_redirects=0)
        assert response.status == 404
        db.session.rollback()
        assert execute('SELECT deleted_at_utc FROM main_tasks WHERE main_task_id=:id', {'id': foreign}).scalar_one() is None
    finally:
        db.session.rollback()
        if foreign:
            execute('DELETE FROM main_tasks WHERE main_task_id=:id AND user_id=:uid', {'id': foreign, 'uid': other})
            db.session.commit()


def test_task_title_escaped(logged_in_page, live_server, browser_student):
    page = logged_in_page
    mid = main_id(browser_student)
    payload = '<img src=x onerror="window.swSecurityProbe=1">'
    original = execute('SELECT title FROM main_tasks WHERE main_task_id=:id', {'id': mid}).scalar_one()
    try:
        execute('UPDATE main_tasks SET title=:title WHERE main_task_id=:id', {'title': payload, 'id': mid})
        db.session.commit()
        response = page.goto(f'{live_server}/tasks/{mid}')
        assert response and response.ok
        assert payload in page.locator('body').inner_text()
        assert page.locator('img[onerror*="swSecurityProbe"]').count() == 0
        assert page.evaluate('window.swSecurityProbe === undefined')
    finally:
        db.session.rollback()
        execute('UPDATE main_tasks SET title=:title WHERE main_task_id=:id', {'title': original, 'id': mid})
        db.session.commit()


def test_database_constraint_rollback(browser_student):
    params = {'id': browser_student['task_id']}
    db.session.rollback()
    original = tuple(execute('SELECT difficulty, remaining_focus_minutes FROM executable_tasks WHERE task_id=:id', params).one())
    try:
        with pytest.raises((IntegrityError, OperationalError)) as caught:
            execute('UPDATE executable_tasks SET difficulty=0 WHERE task_id=:id', params)
        assert caught.value.orig.args[0] == 3819
        assert "executable_tasks_chk_1" in str(caught.value.orig)
    finally:
        db.session.rollback()
    try:
        assert tuple(execute('SELECT difficulty, remaining_focus_minutes FROM executable_tasks WHERE task_id=:id', params).one()) == original
    finally:
        db.session.rollback()
