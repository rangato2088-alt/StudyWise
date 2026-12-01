from types import SimpleNamespace
import pytest
from app.services.recommendation_application_service import matching_candidate, validate_adjustments

def test_matching():
    assert matching_candidate([dict(task_id=1,proposed_remaining_focus_minutes=90,work_log_ids=(2,3))],1,90,[3,2])

def test_changed_evidence():
    assert not matching_candidate([dict(task_id=1,proposed_remaining_focus_minutes=90,work_log_ids=(2,3))],1,90,[2])

def snapshot():
    return SimpleNamespace(adjustments=dict(allocation=None,availability=[],hypothetical_tasks=[],missed_blocks=[],workload=[dict(task_id=1,proposed_remaining_focus_minutes=90)]),units={1:dict(progress_state='NOT_STARTED',remaining_focus_minutes=60)},active_version={},pending_activity_count=0)

def test_valid():
    validate_adjustments(snapshot(),1,90)

def test_changed_task():
    s=snapshot();s.units[1]['progress_state']='COMPLETED'
    with pytest.raises(ValueError): validate_adjustments(s,1,90)

def test_extra_adjustment():
    s=snapshot();s.adjustments['availability']=[{}]
    with pytest.raises(ValueError): validate_adjustments(s,1,90)

def test_pending_activity():
    s=snapshot();s.pending_activity_count=1
    with pytest.raises(ValueError): validate_adjustments(s,1,90)
