"""Annual, independently submitted ADMIN / MANAGEMENT team reviews.

All response projections and history obey the same server-side reveal rule.
"""
import hmac
import json
from datetime import datetime, timezone

from flask import Blueprint, abort, g, jsonify, make_response, render_template, request, session, url_for
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from app import db, login_required, models as m
from app.team_feedback_schema import SCALE, SECTIONS

bp = Blueprint('team_feedback', __name__)
SIDES = {'ADMIN', 'MANAGEMENT'}


def department():
    user = getattr(g, 'current_user', None)
    return user.department.upper() if user and user.is_active else ''


def is_management():
    return department() == 'MANAGEMENT'


def years():
    from app.routes import LOCAL_TZ
    existing = {year for year, in db.session.query(m.TeamFeedback.year).distinct()}
    return sorted(existing | set(range(2026, max(2026, datetime.now(LOCAL_TZ).year) + 1)), reverse=True)


def selected_year():
    value = request.args.get('year', request.args.get('session_year', str(years()[0])))
    try:
        year = int(value)
    except (ValueError, TypeError):
        abort(400)
    if year not in years():
        abort(400)
    return year


def fields_for(side):
    sections = []
    for original in SECTIONS:
        fields = [dict(field) for field in original['fields'] if field['side'] in {side, 'BOTH'}]
        if not fields:
            continue
        for field in fields:
            if side != 'MANAGEMENT':
                field.pop('note', None)
        sections.append(dict(original, fields=fields, number=len(sections) + 1))
    return sections


def flat_fields(side):
    for section in fields_for(side):
        for field in section['fields']:
            yield field
            if field.get('note'):
                yield field['note']


def normalise_answers(side, incoming, submit=False):
    if not isinstance(incoming, dict):
        raise ValueError('Las respuestas deben tener un formato válido.')
    allowed = {field['key'] for field in flat_fields(side)}
    if set(incoming) - allowed:
        raise ValueError('Solo podés completar los campos de tu departamento.')
    result = {}
    for field in flat_fields(side):
        value = incoming.get(field['key'], [] if field['kind'] == 'rows' else '')
        if field['kind'] == 'rows':
            if not isinstance(value, list) or len(value) > field['max_rows']:
                raise ValueError('Revisá la cantidad de filas en ' + field['label'] + '.')
            columns = {column['key'] for column in field['columns']}
            rows = []
            for row in value:
                if not isinstance(row, dict) or set(row) - columns:
                    raise ValueError('Revisá los campos de ' + field['label'] + '.')
                clean = {key: clean_text(row.get(key, '')) for key in columns}
                if any(clean.values()):
                    rows.append(clean)
            result[field['key']] = rows
        else:
            value = clean_text(value)
            if field['kind'] == 'rating' and value and value not in {item['value'] for item in SCALE}:
                raise ValueError('Seleccioná una valoración válida.')
            if field['kind'] == 'date':
                if len(value) > 10:
                    raise ValueError('Usá el formato dd/mm/yyyy.')
                if submit and value:
                    try:
                        if len(value) != 10:
                            raise ValueError()
                        datetime.strptime(value, '%d/%m/%Y')
                    except ValueError:
                        raise ValueError('Revisá la fecha de ' + field['label'] + ': usá dd/mm/yyyy.')
            result[field['key']] = value
    if submit and any(not item['complete'] for item in progress(side, result) if item['required']):
        raise ValueError('Completá las secciones obligatorias antes de enviar.')
    return result


def clean_text(value):
    if not isinstance(value, str) or len(value) > 8000:
        raise ValueError('Usá texto de hasta 8.000 caracteres por campo.')
    return value.strip()


def progress(side, answers):
    result = []
    for section in fields_for(side):
        required = [field for field in section['fields'] if field.get('required')]
        complete = True
        for field in required:
            value = answers.get(field['key'])
            if field['kind'] == 'rows':
                complete = complete and bool(value) and all(all(row.get(column['key']) for column in field['columns']) for row in value)
            else:
                complete = complete and bool(value)
        result.append(dict(key=section['key'], title=section['title'], required=bool(required), complete=bool(complete)))
    return result


def find_record(user_id, year):
    return m.TeamFeedback.query.filter_by(user_id=user_id, year=year).first()


def parts(record):
    return {part.department: part for part in record.parts} if record else {}


def both_submitted(record):
    values = parts(record)
    return all(values.get(side) and values[side].submitted_at for side in SIDES)


def part_state(part):
    return dict(answers=json.loads(part.answers_json) if part else {}, revision=part.revision if part else 0,
                submitted=bool(part and part.submitted_at), updated_by=part.updated_by if part else '',
                updated_at=part.updated_at.isoformat() if part and part.updated_at else None)


def authorised_target(user_id):
    side = department()
    if side not in SIDES or (side == 'ADMIN' and user_id != g.current_user.id):
        abort(403)
    person = db.session.get(m.User, user_id)
    if not person:
        abort(404)
    return side, person


def record_for_write(user_id, year):
    record = find_record(user_id, year)
    if record:
        return record
    person = db.session.get(m.User, user_id)
    if not person or person.department.upper() != 'ADMIN' or not person.is_active:
        abort(403)
    record = m.TeamFeedback(user_id=user_id, year=year,
                            parts=[m.TeamFeedbackPart(department=side, revision=0) for side in sorted(SIDES)])
    db.session.add(record)
    try:
        db.session.flush()
    except IntegrityError:
        # Two departments may start the same review simultaneously.
        db.session.rollback()
        record = find_record(user_id, year)
        if not record:
            raise
    return record


@bp.after_request
def private_response(response):
    response.headers['Cache-Control'] = 'private, no-store'
    return response


def dashboard_card():
    side = department()
    if side not in SIDES:
        return None
    year = years()[0]
    if side == 'MANAGEMENT':
        return dict(url=url_for('team_feedback.index', year=year), label='Review team feedback',
                    description='Complete your independent assessment and compare perceptions once both parts are submitted.', status=str(year))
    record = find_record(g.current_user.id, year)
    own = parts(record).get('ADMIN')
    submitted = bool(own and own.submitted_at)
    return dict(url=url_for('team_feedback.detail', user_id=g.current_user.id, year=year),
                label='View my feedback' if submitted else 'Continue my feedback' if own else 'Complete my feedback',
                description='Your submitted answers remain available to view.' if submitted else 'Recognise achievements, reflect on your work and share what you need for the year ahead.',
                status='Submitted · View only' if submitted else 'In progress' if own else str(year))


@bp.route('/quality-control/team-feedback')
@login_required
def index():
    return render_index()


def render_index():
    if not is_management():
        abort(403)
    year = selected_year()
    records = {record.user_id: record for record in m.TeamFeedback.query.filter_by(year=year).all()}
    query = m.User.query.filter(or_((m.User.department == 'Admin') & m.User.is_active.is_(True), m.User.id.in_(records)))
    search = request.args.get('q', '').strip()
    if search:
        query = query.filter(m.User.full_name.ilike('%' + search + '%'))
    rows = []
    status = request.args.get('status', '')
    for person in query.order_by(m.User.full_name):
        record = records.get(person.id)
        entries = parts(record)
        complete = bool(both_submitted(record))
        if status == 'complete' and not complete or status == 'pending' and complete:
            continue
        rows.append(dict(person=person, record=record, complete=complete,
                         admin=part_state_meta(entries.get('ADMIN')), management=part_state_meta(entries.get('MANAGEMENT'))))
    response = make_response(render_template('team_feedback_index.html', rows=rows, years=years(), selected_year=year,
                             tab='team_feedback', current_menu_key=None, current_user_is_view_only=False, current_menu_can_edit=True))
    response.headers['Cache-Control'] = 'private, no-store'
    return response


def part_state_meta(part):
    # List/status projections intentionally exclude answers and detailed progress.
    return dict(submitted=bool(part and part.submitted_at), started=bool(part and part.revision),
                label='Submitted' if part and part.submitted_at else 'In progress' if part and part.revision else 'Not started')


@bp.route('/team-feedback/<int:year>/<int:user_id>')
@login_required
def detail(year, user_id):
    side, person = authorised_target(user_id)
    if year not in years():
        abort(404)
    record = find_record(user_id, year)
    if person.department.upper() != 'ADMIN' and not record:
        abort(404)
    entries = parts(record)
    own = part_state(entries.get(side))
    revealed = bool(side == 'MANAGEMENT' and both_submitted(record))
    history = []
    if record:
        query = m.TeamFeedbackHistory.query.filter_by(feedback_id=record.id)
        if not revealed:
            query = query.filter_by(department=side)
        for event in query.order_by(m.TeamFeedbackHistory.id.desc()).limit(100):
            history.append(dict(event=event, answers=json.loads(event.answers_json)))
    comparison = {key: json.loads(part.answers_json) for key, part in entries.items()} if revealed else None
    review_needed = bool(revealed and entries['ADMIN'].reopen_count > entries['MANAGEMENT'].reviewed_reopen_count)
    config = dict(side=side, own=own, sections=fields_for(side), scale=SCALE, year=year,
                  save_url=url_for('team_feedback.update', year=year, user_id=user_id), csrf=session.get('csrf_token', ''),
                  exit_url=url_for('team_feedback.index', year=year) if side == 'MANAGEMENT' else url_for('staff.dashboard'))
    return render_template('team_feedback_form.html', person=person, year=year, feedback_years=years(), side=side, own=own,
                           sections=fields_for(side), scale=SCALE, config=config, comparison=comparison,
                           all_sections=SECTIONS, revealed=revealed, review_needed=review_needed, history=history,
                           admin_revision=entries['ADMIN'].revision if entries.get('ADMIN') else 0,
                           admin_submitted=bool(entries.get('ADMIN') and entries['ADMIN'].submitted_at),
                           current_menu_key=None, current_user_is_view_only=False, current_menu_can_edit=True)


@bp.route('/team-feedback/<int:year>/<int:user_id>', methods=['POST'])
@login_required
def update(year, user_id):
    side, person = authorised_target(user_id)
    if year not in years():
        abort(400)
    if request.content_length and request.content_length > 1500000:
        abort(413)
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get('csrf'), str) or not session.get('csrf_token') or not hmac.compare_digest(payload['csrf'], session['csrf_token']):
        return jsonify(error='La sesión expiró. Recargá la página e intentá nuevamente.'), 403
    action = payload.get('action', 'save')
    if action not in {'save', 'submit', 'edit', 'reopen', 'acknowledge'}:
        abort(400)
    if action in {'edit', 'reopen', 'acknowledge'} and side != 'MANAGEMENT':
        abort(403)
    if type(payload.get('revision')) is not int:
        return jsonify(error='Falta la versión de la ficha. Recargá la página.'), 400
    try:
        # Validate before creating a row or changing any saved responses.
        answers = normalise_answers(side, payload.get('answers'), submit=action == 'submit') if action in {'save', 'submit'} else None
    except ValueError as error:
        return jsonify(error=str(error)), 400
    record = record_for_write(user_id, year)
    entries = parts(record)
    target = entries['ADMIN' if action == 'reopen' else side]
    if target.revision != payload['revision']:
        db.session.rollback()
        return conflict()
    if action in {'save', 'submit'} and target.submitted_at:
        db.session.rollback()
        return jsonify(error='Esta parte ya fue enviada y está en modo lectura.'), 409
    if action in {'edit', 'reopen'}:
        if not target.submitted_at:
            db.session.rollback()
            return conflict()
        target.submitted_at = None
        if action == 'reopen':
            target.reopen_count += 1
    elif action == 'acknowledge':
        if not both_submitted(record):
            db.session.rollback()
            return conflict()
        target.reviewed_reopen_count = entries['ADMIN'].reopen_count
    else:
        encoded = json.dumps(answers, ensure_ascii=False, sort_keys=True)
        if action == 'save' and target.answers_json == encoded:
            db.session.rollback()
            return jsonify(ok=True, revision=target.revision, submitted=False)
        target.answers_json = encoded
        if action == 'submit':
            target.submitted_at = datetime.now(timezone.utc)
            if side == 'MANAGEMENT':
                # A submission while ADMIN is still revising cannot acknowledge unseen changes.
                target.reviewed_reopen_count = entries['ADMIN'].reopen_count if entries['ADMIN'].submitted_at else max(0, entries['ADMIN'].reopen_count - 1)
    target.revision += 1
    target.updated_at = datetime.now(timezone.utc)
    target.updated_by = g.current_user.full_name
    db.session.add(m.TeamFeedbackHistory(feedback_id=record.id, department=target.department,
                   revision=target.revision, action=action, answers_json=target.answers_json, actor=g.current_user.full_name))
    revision = target.revision
    try:
        db.session.commit()
    except (StaleDataError, IntegrityError):
        db.session.rollback()
        return conflict()
    return jsonify(ok=True, revision=revision, submitted=action == 'submit')


def conflict():
    return jsonify(error='Otra persona o pestaña actualizó esta parte. Tus cambios siguen en pantalla; copialos antes de recargar.', conflict=True), 409
