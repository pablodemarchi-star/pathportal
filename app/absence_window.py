"""Session-scoped institutional upload overrides and internal audit history."""
import json
from datetime import datetime, timezone
from app import models as m

ACTION = 'absence_window_changed'


def latest(record):
    return (m.AttendanceEvent.query.filter_by(exam_session_id=record.id, action=ACTION)
            .order_by(m.AttendanceEvent.id.desc()).populate_existing().first())


def apply(record, now, starts_at, expires_at):
    event = latest(record)
    if event:
        payload = json.loads(event.payload)
        if payload['forced_closed']:
            expires_at = min(expires_at, datetime.fromisoformat(payload['closed_at']))
    state = 'pending' if now < starts_at else 'expired' if now >= expires_at else 'open'
    if event and payload['forced_closed']:
        state = 'expired'
    return state, expires_at


def internal_state(record):
    from app.routes import LOCAL_TZ
    event = latest(record)
    if not event:
        return dict(forced_closed=False, version=0, actor='', changed_at='')
    payload = json.loads(event.payload)
    changed = event.created_at.replace(tzinfo=event.created_at.tzinfo or timezone.utc).astimezone(LOCAL_TZ)
    return dict(forced_closed=payload['forced_closed'], version=event.id,
                actor=payload.get('actor', ''), changed_at=changed.strftime('%d/%m/%Y %H:%M (GMT-3)'))


def update(record):
    from flask import abort, jsonify, request, g
    from app import db
    from app.routes import current_user_is_superadmin, journey_absence_upload_window, LOCAL_TZ
    from app.post_attendance import lock_session, touch, workflow_state
    from app.attendance_tracking import sync_milestones
    if not current_user_is_superadmin(): abort(403)
    if request.form.get('confirmed') != '1':
        return jsonify(ok=False, error='Please confirm this deadline change.'), 400
    action = request.form.get('action')
    if action not in {'force_end', 'reactivate'}:
        return jsonify(ok=False, error='Select a valid deadline action.'), 400
    lock_session(record)
    previous = internal_state(record)
    if request.form.get('window_version') != str(previous['version']):
        db.session.rollback()
        return jsonify(ok=False, error='The submission window changed. Reopen Attendance and try again.'), 409
    window = journey_absence_upload_window(record)
    if action == 'force_end' and (previous['forced_closed'] or window['state'] != 'open'):
        db.session.rollback()
        return jsonify(ok=False, error='Only an open institution submission window can be ended.'), 400
    if action == 'reactivate' and not previous['forced_closed']:
        db.session.rollback()
        return jsonify(ok=False, error='This submission window has not been ended manually.'), 400
    before = workflow_state(record)
    now = datetime.now(LOCAL_TZ)
    payload = dict(forced_closed=action == 'force_end', actor=g.current_user.full_name, actor_id=g.current_user.id,
                   closed_at=now.isoformat() if action == 'force_end' else None)
    db.session.add(m.AttendanceEvent(exam_session_id=record.id, source='internal', action=ACTION,
                                    payload=json.dumps(payload), created_at=now.astimezone(timezone.utc)))
    # Reopening invalidates final confirmations while preserving all candidate reviews and documents.
    value = touch(record)
    if action == 'reactivate':
        value.review_results_notified = False
        value.no_documentation_received = False
    db.session.flush()
    sync_milestones(record, before, True, action)
    db.session.commit()
    return None
