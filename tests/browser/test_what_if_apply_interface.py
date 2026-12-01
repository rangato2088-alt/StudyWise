"""Simulation-only public boundary; use the actual authenticated browser and database."""
from urllib.parse import urljoin
from playwright.sync_api import expect
from test_what_if_interface import (app, students, browser_student, student, logged_in_page,
    create, open_recovery, active_version, get, revision, get_events)
from app.extensions import db
from app.services.schedule_persistence_service import execute
from app.services.what_if_persistence_service import save_scenario_preview, get_scenario_preview
from app.services.what_if_adjustment_service import set_task_workload, set_allocation


def real_state(student):
    """Check actual academic inputs and version, not just the preview status."""
    db.session.rollback()
    params={'id':student['task_id'],'period':student['period_id'],'uid':student['user_id']}
    state=(revision(student), active_version(student), get_events(student),
        execute('SELECT remaining_focus_minutes FROM executable_tasks WHERE task_id=:id',params).scalar_one(),
        execute('SELECT allocation_percent FROM planning_periods WHERE period_id=:period',params).scalar_one(),
        execute('SELECT COUNT(*) FROM main_tasks WHERE user_id=:uid',params).scalar_one(),
        tuple(tuple(row) for row in execute('SELECT ab.* FROM approved_schedule_blocks ab JOIN approved_schedule_versions av ON av.version_id=ab.version_id WHERE av.period_id=:period ORDER BY ab.approved_block_id',params)),
        tuple(tuple(row) for row in execute('SELECT ao.* FROM availability_occurrences ao JOIN availability_rules ar ON ar.availability_rule_id=ao.availability_rule_id WHERE ar.period_id=:period ORDER BY ao.occurrence_id',params)))
    db.session.rollback()
    return state


def preview(page, student):
    sid=create(student)
    set_task_workload(student['user_id'],sid,student['task_id'],90)
    before=real_state(student)
    pid=save_scenario_preview(student['user_id'],sid)
    open_recovery(page,pid)
    expect(page.get_by_test_id('what-if-read-only')).to_be_visible()
    expect(page.get_by_test_id('what-if-apply')).to_have_count(0)
    expect(page.get_by_test_id('recommendation-approve')).to_have_count(0)
    assert real_state(student)==before
    token=page.locator('[name=csrf_token]').first.input_value()
    return sid,pid,token,before


def test_direct_apply_and_retry_are_blocked(student,logged_in_page):
    sid,pid,token,before=preview(logged_in_page,student)
    url=urljoin(logged_in_page.url,f'/what-if/preview/{pid}/apply')
    for _ in range(2):
        response=logged_in_page.request.post(url,form={'csrf_token':token,'confirmed':'yes','availability_confirmed':'yes','postponement_confirmed':'yes'})
        assert response.status==403
        assert real_state(student)==before
    assert get(student,sid)['scenario_status']=='PREVIEWED'


def test_apply_csrf_required(student,logged_in_page):
    sid,pid,token,before=preview(logged_in_page,student)
    response=logged_in_page.request.post(urljoin(logged_in_page.url,f'/what-if/preview/{pid}/apply'),form={'confirmed':'yes'})
    assert response.status==400
    assert real_state(student)==before


def test_recommendation_route_cannot_apply_normal_simulation(student,logged_in_page):
    sid,pid,token,before=preview(logged_in_page,student)
    response=logged_in_page.request.post(urljoin(logged_in_page.url,f'/recommendations/preview/{pid}/approve'),form={'csrf_token':token,'confirmed':'yes'})
    assert response.status==403
    assert real_state(student)==before


def test_stale_result_is_read_only(student,logged_in_page):
    sid,pid,token,before=preview(logged_in_page,student)
    set_allocation(student['user_id'],sid,80)
    response=logged_in_page.request.post(urljoin(logged_in_page.url,f'/what-if/preview/{pid}/apply'),form={'csrf_token':token,'confirmed':'yes'})
    assert response.status==403
    logged_in_page.reload()
    expect(logged_in_page.get_by_test_id('what-if-stale')).to_be_visible()
    assert real_state(student)==before
    assert get_scenario_preview(student['user_id'],pid)['proposal_status']=='STALE'
