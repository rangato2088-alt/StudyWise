from urllib.parse import urljoin
from playwright.sync_api import expect
from test_what_if_scenario_management import app, students, browser_student, student, create, get, revision
from test_study_progress_browser import logged_in_page
from test_recovery_interface import open_calendar, open_recovery
from test_recovery_approval_service import active_version, get_events
from app.extensions import db
from app.services.what_if_persistence_service import save_scenario_preview, get_scenario_preview
from app.services.what_if_adjustment_service import get_adjustments, set_allocation


def detail(page, student):
    sid=create(student)
    page.goto(urljoin(page.url,f'/what-if/scenario/{sid}'))
    return sid


def test_calendar_entry(student,logged_in_page):
    open_calendar(logged_in_page,student)
    logged_in_page.get_by_test_id('what-if-entry').click()
    expect(logged_in_page.get_by_role('heading',name='What-if simulator')).to_be_visible()


def test_create_scenario_ui(student,logged_in_page):
    open_calendar(logged_in_page,student)
    logged_in_page.get_by_test_id('what-if-entry').click()
    form=logged_in_page.get_by_test_id('scenario-create')
    form.locator('[name=title]').fill('Browser scenario')
    form.get_by_role('button').click()
    expect(logged_in_page.get_by_role('heading',name='Browser scenario')).to_be_visible()


def test_allocation_ui(student,logged_in_page):
    sid=detail(logged_in_page,student)
    form=logged_in_page.get_by_test_id('scenario-allocation')
    form.locator('select').select_option('80')
    form.get_by_role('button').click()
    db.session.rollback()
    assert get_adjustments(student['user_id'],sid)['allocation'][0]['proposed_allocation_percent']==80


def test_workload_ui(student,logged_in_page):
    sid=detail(logged_in_page,student)
    logged_in_page.locator('#wi-workload > summary').click()
    form=logged_in_page.get_by_test_id('scenario-workload')
    form.locator('[name=task_id]').select_option(str(student['task_id']))
    form.locator('[data-sw-duration-part=hours]').fill('1')
    form.locator('[data-sw-duration-part=minutes]').fill('30')
    form.get_by_role('button').click()
    db.session.rollback()
    assert get_adjustments(student['user_id'],sid)['workload'][0]['proposed_remaining_focus_minutes']==90


def test_hypothetical_ui(student,logged_in_page):
    sid=detail(logged_in_page,student)
    logged_in_page.locator('#wi-task > summary').click()
    form=logged_in_page.get_by_test_id('scenario-hypothetical')
    form.locator('[name=title]').fill('New assignment')
    form.locator('[name=task_type_id]').select_option('1')
    form.locator('[data-sw-duration-part=hours]').fill('1')
    form.locator('[data-sw-duration-part=minutes]').fill('30')
    form.get_by_role('button').click()
    db.session.rollback()
    assert get_adjustments(student['user_id'],sid)['hypothetical_tasks'][0]['title']=='New assignment'
    assert get_adjustments(student['user_id'],sid)['hypothetical_tasks'][0]['estimated_focus_minutes']==90


def test_missed_ui(student,logged_in_page):
    sid=detail(logged_in_page,student)
    logged_in_page.locator('#wi-missed > summary').click()
    form=logged_in_page.get_by_test_id('scenario-missed')
    form.get_by_role('button').click()
    db.session.rollback()
    assert len(get_adjustments(student['user_id'],sid)['missed_blocks'])==1


def test_generate_ui(student,logged_in_page):
    before=(revision(student),active_version(student),get_events(student))
    db.session.rollback()
    detail(logged_in_page,student)
    logged_in_page.get_by_test_id('scenario-generate').get_by_role('button').click()
    expect(logged_in_page.get_by_test_id('what-if-preview')).to_be_visible(timeout=10000)
    db.session.rollback()
    assert (revision(student),active_version(student),get_events(student))==before


def test_saved_preview_redirect(student,logged_in_page):
    sid=create(student)
    pid=save_scenario_preview(student['user_id'],sid)
    open_recovery(logged_in_page,pid)
    expect(logged_in_page.get_by_test_id('what-if-preview')).to_be_visible()
    assert logged_in_page.locator('.calendar-start-form,.calendar-lock-form').count()==0


def test_stale_preview(student,logged_in_page):
    sid=create(student)
    pid=save_scenario_preview(student['user_id'],sid)
    set_allocation(student['user_id'],sid,80)
    open_recovery(logged_in_page,pid)
    expect(logged_in_page.get_by_test_id('what-if-stale')).to_be_visible()


def test_discard_ui(student,logged_in_page):
    sid=detail(logged_in_page,student)
    logged_in_page.get_by_test_id('scenario-discard').get_by_role('button').click()
    db.session.rollback()
    assert get(student,sid)['scenario_status']=='DISCARDED'
    expect(logged_in_page.get_by_test_id('scenario-generate')).to_have_count(0)


def test_missing_csrf(student,logged_in_page):
    sid=detail(logged_in_page,student)
    response=logged_in_page.request.post(logged_in_page.url,form={'action':'discard'})
    assert response.status==400


def test_ordinary_approval_blocked(student,logged_in_page):
    sid=detail(logged_in_page,student)
    token=logged_in_page.locator('[name=csrf_token]').first.input_value()
    pid=save_scenario_preview(student['user_id'],sid)
    before=active_version(student)
    db.session.rollback()
    response=logged_in_page.request.post(urljoin(logged_in_page.url,f'/schedules/proposal/{pid}/approve'),form={'csrf_token':token})
    assert response.status==403
    db.session.rollback()
    assert active_version(student)==before
    assert get_scenario_preview(student['user_id'],pid)['proposal_status']=='READY'
