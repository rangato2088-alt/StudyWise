"""Exercise the new proof-collection query against the real migrated database."""
from test_recommendation_mysql_checks import app, students, browser_student, evidence, paid
from app.services.confirmed_postponement_service import collect_verified_postponements
from app.services.recommendation_smaller_persistence_service import stage_smaller_step_recommendations
from app.services.schedule_persistence_service import utc_now


def test_real_proof_query(evidence):
    uid,_=evidence
    assert collect_verified_postponements(uid,utc_now())==()


def test_real_smaller_not_ready(evidence):
    uid,now=evidence
    paid(uid,now)
    assert stage_smaller_step_recommendations(uid)==()
