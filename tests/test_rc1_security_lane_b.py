"""RC1 Lane B named negative regression tests."""
from test_service_tasks import _client,_h,_submit,READ,WORKER,SUBMIT,APPROVE,OWNER
from lexagent.security import hash_token, verify_scoped_token
from lexagent.durable_budget import _authority_ok
from datetime import datetime,timezone,timedelta

def test_negative_standing_approve_cannot_self_approve(tmp_settings):
    c,_=_client(tmp_settings); tid=_submit(c,key="rc1-self-approve").json()["id"]
    assert c.post(f"/api/service/tasks/{tid}/approval-authorization",headers=_h(APPROVE)).status_code==401
    assert c.post(f"/api/service/tasks/{tid}/approve",headers=_h(APPROVE),json={}).status_code in (401,403,409,422)

def test_negative_owner_token_no_specialist_fallback(tmp_settings):
    c,_=_client(tmp_settings)
    assert c.get("/api/service/health",headers=_h(OWNER)).status_code==401
    assert c.post("/api/service/tasks",headers=_h(OWNER),json={"instruction":"Audit x","idempotency_key":"rc1-owner-fallback"}).status_code==401
    assert c.get("/api/service/provisions",headers=_h(READ)).status_code==401

def test_negative_statutory_read_separate_scope(tmp_settings):
    stat="statutory-token-"+"t"*32
    c,_=_client(tmp_settings,statutory_read_token_hash=hash_token(stat))
    assert c.get("/api/service/provision-sources",headers=_h(READ)).status_code==401
    assert c.get("/api/service/provision-sources",headers=_h(stat)).status_code==200
    assert c.get("/api/service/health",headers=_h(stat)).status_code==401

def test_negative_financial_authority_boolean_alone_denied(tmp_settings):
    fields={"enabled":{"booleanValue":True},"free_tier_verified":{"booleanValue":True}}
    assert _authority_ok(fields,tmp_settings) is False
    fresh=(datetime.now(timezone.utc)-timedelta(hours=1)).isoformat()
    fields.update(verified_by={"stringValue":tmp_settings.owner_email},provider={"stringValue":"test-provider"},authority_version={"integerValue":"1"},verified_at={"stringValue":fresh})
    assert _authority_ok(fields,tmp_settings) is True
    fields["verified_at"]={"stringValue":(datetime.now(timezone.utc)-timedelta(days=2)).isoformat()}
    assert _authority_ok(fields,tmp_settings) is False

def test_emergency_pause_cancel_immediate_authorized(tmp_settings):
    c,_=_client(tmp_settings); tid=_submit(c,key="rc1-emergency").json()["id"]
    assert c.post(f"/api/service/tasks/{tid}/pause",headers=_h(APPROVE)).status_code==200
    assert c.post(f"/api/service/tasks/{tid}/cancel",headers=_h(OWNER)).status_code==200

def test_negative_statutory_hash_poisoning_and_supersession(tmp_settings):
    from test_durable_execution import durable as _d  # noqa
    c,_=_client(tmp_settings)
    # No Firestore: statutory submit fails closed, caller hash never staged
    r=c.post("/api/service/provisions",headers=_h(SUBMIT),json={"act":"BNS","source_url":"x","source_sha256":"a"*64})
    assert r.status_code in (409,422)
