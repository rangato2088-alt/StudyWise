from types import SimpleNamespace
import pytest
from app.services.recommendation_application_service import matching_percentage_options, validate_percentage_adjustments

def sample():
    return SimpleNamespace(period={'allocation_percent':100},active_version={},pending_activity_count=0,adjustments={'allocation':({'proposed_allocation_percent':80},),'availability':(), 'workload':(), 'hypothetical_tasks':(), 'missed_blocks':()})

def test_valid_percentage():
    validate_percentage_adjustments(sample(),80)

def test_extra_workload():
    s=sample();s.adjustments['workload']=({},)
    with pytest.raises(ValueError): validate_percentage_adjustments(s,80)

def test_changed_percentage():
    with pytest.raises(ValueError): validate_percentage_adjustments(sample(),90)

def test_pending_activity():
    s=sample();s.pending_activity_count=1
    with pytest.raises(ValueError): validate_percentage_adjustments(s,80)

def options():
    rows=[dict(tested_allocation_percent=p,projected_unplaced_minutes=0,calculated_normal_minutes=p,calculated_reserve_minutes=100-p) for p in (70,80,90,100)]
    candidate={'options':{p:dict(valid=True,metrics=dict(unscheduled_focus_minutes=0,normal_minutes=p,reserve_minutes=100-p)) for p in (70,80,90,100)}}
    return candidate,rows

def test_matching_options():
    assert matching_percentage_options(*options())

def test_changed_options():
    c,r=options();r[0]['calculated_reserve_minutes']=0
    assert not matching_percentage_options(c,r)
