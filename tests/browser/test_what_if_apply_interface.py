import pytest
from urllib.parse import urljoin
from playwright.sync_api import expect
from test_what_if_interface import (app, students, browser_student, student, logged_in_page,
    create, open_recovery, active_version, get)
from app.extensions import db
from app.services.schedule_persistence_service import execute
from app.services.what_if_persistence_service import save_scenario_preview, get_scenario_preview
from app.services.what_if_adjustment_service import set_task_workload, set_allocation


@pytest.fixture
def committed_student(student):
    # The existing scenario fixture deletes proposals before versions. Remove only
    # test-created WHAT_IF calendar versions and dependent rows before its teardown.
    try:
        yield student
    finally:
        db.session.rollback()
        params={'period':student['period_id']}
        join=" JOIN approved_schedule_versions av ON av.version_id=ab.version_id JOIN schedule_proposals sp ON sp.proposal_id=av.approved_proposal_id WHERE av.period_id=:period AND sp.proposal_reason='WHAT_IF'"
        execute('DELETE le FROM capacity_ledger_events le JOIN approved_schedule_blocks ab ON ab.approved_block_id=le.approved_block_id'+join,params)
        execute('DELETE le FROM schedule_block_lock_events le JOIN approved_schedule_blocks ab ON ab.approved_block_id=le.approved_block_id'+join,params)
        execute('DELETE ab FROM approved_schedule_blocks ab'+join,params)
        execute("DELETE av FROM approved_schedule_versions av JOIN schedule_proposals sp ON sp.proposal_id=av.approved_proposal_id WHERE av.period_id=:period AND sp.proposal_reason='WHAT_IF'",params)
        db.session.commit()


def preview(page, student):
    sid=create(student)
    set_task_workload(student['user_id'],sid,student['task_id'],90)
    pid=save_scenario_preview(student['user_id'],sid)
    open_recovery(page,pid)
    form=page.get_by_test_id('what-if-apply')
    expect(form).to_be_visible()
    return sid,pid,form


def test_committed_approval_and_retry(committed_student,logged_in_page):
    s=committed_student
    sid,pid,form=preview(logged_in_page,s)
    token=form.locator('[name=csrf_token]').input_value()
    url=urljoin(logged_in_page.url,f'/what-if/preview/{pid}/apply')
    form.locator('[name=confirmed]').check()
    form.get_by_role('button').click()
    expect(logged_in_page.get_by_test_id('what-if-applied')).to_be_visible()
    expect(logged_in_page.get_by_test_id('what-if-apply')).to_have_count(0)
    db.session.rollback()
    assert get(s,sid)['scenario_status']=='APPLIED'
    assert execute('SELECT remaining_focus_minutes FROM executable_tasks WHERE task_id=:id',{'id':s['task_id']}).scalar_one()==90
    version=active_version(s)
    db.session.rollback()
    response=logged_in_page.request.post(url,form={'csrf_token':token,'confirmed':'yes'})
    assert response.ok
    db.session.rollback()
    assert active_version(s)==version


def test_apply_csrf_required(student,logged_in_page):
    sid,pid,form=preview(logged_in_page,student)
    response=logged_in_page.request.post(urljoin(logged_in_page.url,f'/what-if/preview/{pid}/apply'),form={'confirmed':'yes'})
    assert response.status==400
    db.session.rollback()
    assert get(student,sid)['scenario_status']=='PREVIEWED'


def test_apply_confirmation_required(student,logged_in_page):
    sid,pid,form=preview(logged_in_page,student)
    token=form.locator('[name=csrf_token]').input_value()
    response=logged_in_page.request.post(urljoin(logged_in_page.url,f'/what-if/preview/{pid}/apply'),form={'csrf_token':token})
    assert response.ok
    db.session.rollback()
    assert get(student,sid)['scenario_status']=='PREVIEWED'


def test_stale_apply_rejected(student,logged_in_page):
    sid,pid,form=preview(logged_in_page,student)
    token=form.locator('[name=csrf_token]').input_value()
    set_allocation(student['user_id'],sid,80)
    response=logged_in_page.request.post(urljoin(logged_in_page.url,f'/what-if/preview/{pid}/apply'),form={'csrf_token':token,'confirmed':'yes'})
    assert response.ok
    logged_in_page.reload()
    expect(logged_in_page.get_by_test_id('what-if-apply')).to_have_count(0)
    db.session.rollback()
    assert get_scenario_preview(student['user_id'],pid)['proposal_status']=='STALE'

