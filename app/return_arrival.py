"""Required arrival dates for Onsite material returns, including combined sessions."""
import re
from datetime import datetime, date
from flask import Blueprint, current_app, g, has_app_context, jsonify, request, session
from sqlalchemy import event
from sqlalchemy.orm import Session
from app import db, login_required, validate_csrf
from app.models import ExamSession, ExamSessionSinapsisControl, ExamSessionSinapsisEvent

bp = Blueprint('return_arrival', __name__)
COMBINED = {'combined_dispatch', 'combined_location_drop_off'}


@event.listens_for(Session, 'before_flush')
def invalidate_group(unit, *_):
    if has_app_context() and any(isinstance(item, (ExamSession, ExamSessionSinapsisControl))
            for item in list(unit.new) + list(unit.deleted)):
        g.pop('_return_arrival_rows', None)


@event.listens_for(Session, 'after_transaction_end')
def clear_group(unit, transaction):
    if has_app_context() and transaction.parent is None:
        g.pop('_return_arrival_rows', None)


def group(record, control=None):
    unit = db.session()
    cached = getattr(g, '_return_arrival_rows', None) if has_app_context() else None
    if cached is None:
        with unit.no_autoflush:
            records = ExamSession.query.filter_by(format='Onsite').all()
            controls = ExamSessionSinapsisControl.query.join(ExamSession).filter(ExamSession.format == 'Onsite').all()
        cached = ({item.id:item for item in records}, {item.exam_session_id:item for item in controls})
        if has_app_context():
            g._return_arrival_rows = cached
    records, controls = cached
    records[record.id] = record
    for item in unit.new:
        if isinstance(item, ExamSession) and item.id and item.format == 'Onsite':
            records[item.id] = item
        if isinstance(item, ExamSessionSinapsisControl):
            controls[item.exam_session_id] = item
    if control is not None:
        controls[record.id] = control
    graph = {}
    for sid, item in controls.items():
        if item in unit.deleted or item.return_materials_method not in COMBINED:
            continue
        for peer in item.combined_return_session_ids:
            if peer in records and records[peer] not in unit.deleted:
                graph.setdefault(sid, set()).add(peer)
                graph.setdefault(peer, set()).add(sid)
    ids, queue = set(), [record.id]
    while queue:
        sid = queue.pop()
        if sid not in ids:
            ids.add(sid)
            queue.extend(graph.get(sid, set()) - ids)
    return [(records[sid], controls.get(sid)) for sid in sorted(ids) if sid in records]


def bounds(members):
    dates = [record.session_date for record, _ in members]
    if not dates or any(value is None for value in dates) or len({value.year for value in dates}) != 1:
        return None, None
    return max(dates), date(dates[0].year, 12, 31)


def valid(value, members):
    start, end = bounds(members)
    return bool(value and start and start <= value <= end)


def complete(record, control):
    members = group(record, control)
    value = control.return_estimated_arrival_date
    start, _ = bounds(members)
    extension = bool(start and value and value >= start and value.year <= start.year+1 and all(peer and peer.return_arrival_year_override for _, peer in members))
    return (valid(value, members) or extension) and all(peer and peer.return_estimated_arrival_date == value for _, peer in members)


def payload(record, control):
    members = group(record, control)
    start, end = bounds(members)
    return dict(session_ids=[item.id for item, _ in members], complete=bool(control and complete(record, control)),
        value=control.return_estimated_arrival_date.strftime('%d/%m/%Y') if control and control.return_estimated_arrival_date else '',
        minimum=start.strftime('%d/%m/%Y') if start else '', maximum=end.strftime('%d/%m/%Y') if end else '',
        incompatible=not bool(start), extended=bool(control and control.return_arrival_year_override))


def reconcile(record, control):
    """New combinations inherit the current date only when it is valid for everyone."""
    members = group(record, control)
    existing = {peer.return_estimated_arrival_date for _, peer in members if peer and peer.return_estimated_arrival_date}
    value = control.return_estimated_arrival_date or (next(iter(existing)) if len(existing) == 1 else None)
    start, _ = bounds(members)
    extension = bool(control.return_arrival_year_override or any(peer and peer.return_arrival_year_override and peer.return_estimated_arrival_date == value for _, peer in members))
    if not valid(value, members) and not (extension and start and value and value >= start and value.year <= start.year+1):
        value = None
        extension = False
    for member, peer in members:
        if peer is None:
            if value is None:
                continue
            peer = ExamSessionSinapsisControl(exam_session_id=member.id, status='Not reviewed')
            db.session.add(peer)
        peer.return_estimated_arrival_date = value
        peer.return_arrival_year_override = extension


@bp.post('/pre-session-control-tower/sessions/<int:session_id>/return-estimated-arrival')
@login_required
def save(session_id):
    from app.routes import require_menu_edit
    from app.final_checks import final_checks_state
    require_menu_edit('pre_session_control_tower')
    if not validate_csrf():
        return jsonify(ok=False, error='Security token expired. Please reopen the session.'), 403
    record = db.session.get(ExamSession, session_id)
    if not record or record.format != 'Onsite':
        return jsonify(ok=False, error='Estimated arrival dates apply only to Onsite sessions.'), 400
    if not final_checks_state(record)['return_enabled']:
        return jsonify(ok=False, error='The shipment recipient must confirm participation before configuring the return.'), 403
    text = request.form.get('estimated_arrival_date', '').strip()
    try:
        if not re.fullmatch(r'\d{2}/\d{2}/\d{4}', text):
            raise ValueError()
        value = datetime.strptime(text, '%d/%m/%Y').date()
    except ValueError:
        return jsonify(ok=False, error='Enter a valid date in dd/mm/yyyy format.'), 400
    control = ExamSessionSinapsisControl.query.filter_by(exam_session_id=session_id).first()
    members = group(record, control)
    start, end = bounds(members)
    if not start:
        return jsonify(ok=False, error='Combined sessions must have exam dates in the same year. Adjust the combination first.'), 400
    if not valid(value, members):
        return jsonify(ok=False, error=f'Use a date between {start:%d/%m/%Y} and {end:%d/%m/%Y}, inclusive.'), 400
    for member, peer in members:
        if peer is None:
            peer = ExamSessionSinapsisControl(exam_session_id=member.id, status='Not reviewed')
            db.session.add(peer)
        if peer.return_estimated_arrival_date != value:
            previous = peer.return_estimated_arrival_date.strftime('%d/%m/%Y') if peer.return_estimated_arrival_date else 'Not set'
            peer.return_estimated_arrival_date = value
            peer.updated_by = session.get('user')
            db.session.add(ExamSessionSinapsisEvent(sinapsis_control=peer, event_type='return_estimated_arrival_updated',
                new_status=peer.status or 'Not reviewed', note=f'Estimated arrival date: {previous} → {value:%d/%m/%Y}', created_by=session.get('user')))
        peer.return_arrival_year_override = False
        if member.id == record.id:
            control = peer
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Return estimated arrival date save failed')
        return jsonify(ok=False, error='The arrival date could not be saved. Please retry.'), 500
    return jsonify(ok=True, arrival=payload(record, control))
