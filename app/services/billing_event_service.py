"""Internal sandbox event verification; caller owns commit/rollback. No grants."""
import hashlib
import hmac
import json
import re
from datetime import timezone
from flask import current_app
from app.services.billing_checkout_service import PROVIDER
from app.services.schedule_persistence_service import execute, utc_now


def verify_event(raw, timestamp, signature):
    config = current_app.config
    secret = config.get('STUDYWISE_SANDBOX_WEBHOOK_SECRET')
    if config.get('STUDYWISE_SANDBOX_BILLING') is not True or not isinstance(secret,str) or len(secret.encode()) < 32:
        raise PermissionError('Sandbox event verification disabled.')
    if not isinstance(raw,bytes) or not 0 < len(raw) <= 65536:
        raise ValueError('Invalid payload size.')
    if not isinstance(timestamp,str) or not re.fullmatch(r'[0-9]{10}',timestamp):
        raise ValueError('Invalid timestamp.')
    now = utc_now().replace(tzinfo=timezone.utc).timestamp()
    if abs(now-int(timestamp)) > 300:
        raise ValueError('Expired event timestamp.')
    expected = hmac.new(secret.encode(),timestamp.encode()+b'.'+raw,hashlib.sha256).hexdigest()
    if not isinstance(signature,str) or not re.fullmatch(r'[0-9a-f]{64}',signature) or not hmac.compare_digest(expected,signature):
        raise PermissionError('Invalid event signature.')
    def unique(pairs):
        result = {}
        for k,v in pairs:
            if k in result: raise ValueError('Duplicate JSON key.')
            result[k]=v
        return result
    def invalid_constant(value):
        raise ValueError('Invalid JSON constant.')
    try:
        event=json.loads(raw.decode('utf-8'),object_pairs_hook=unique,parse_constant=invalid_constant)
    except (UnicodeError,ValueError,RecursionError) as exc:
        raise ValueError('Invalid event JSON.') from exc
    if not isinstance(event,dict): raise ValueError('Invalid event object.')
    for key,limit in [('id',255),('type',120)]:
        value=event.get(key)
        if not isinstance(value,str) or not re.fullmatch(r'[a-z0-9][a-z0-9_.:-]{0,'+str(limit-1)+r'}',value):
            raise ValueError('Invalid event identity.')
    return event,hashlib.sha256(raw).hexdigest()


def stage_verified_event(raw,timestamp,signature):
    event,digest=verify_event(raw,timestamp,signature)
    params=dict(provider=PROVIDER,ref=event['id'],kind=event['type'],digest=digest,now=utc_now())
    # Unique key serializes concurrent retries. Do not overwrite original evidence.
    execute("""INSERT INTO payment_provider_events
      (provider_name,external_event_ref,event_type,signature_verified,payload_sha256,received_at_utc,processing_state)
      VALUES (:provider,:ref,:kind,1,:digest,:now,'VERIFIED')
      ON DUPLICATE KEY UPDATE provider_event_id=provider_event_id""",params)
    row=execute("""SELECT provider_event_id,event_type,signature_verified,payload_sha256,processing_state
      FROM payment_provider_events WHERE provider_name=:provider AND external_event_ref=:ref FOR UPDATE""",params).mappings().one()
    if row['signature_verified']!=1 or row['payload_sha256']!=digest or row['event_type']!=event['type'] or row['processing_state'] not in ('VERIFIED','APPLIED','IGNORED'):
        raise ValueError('Conflicting or rejected event reference.')
    return dict(row)
