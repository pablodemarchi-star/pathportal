"""Management marking confirmation for Online and Online at exam centre sessions."""
from flask import abort, url_for
from sqlalchemy import extract
from app import db, models as m

FORMATS = {'Online', 'Online at exam centre'}
STATUSES = ('Pending', 'In progress', 'Completed')
MARKING_ACTION = 'Complete marking for all session modules and upload the final results to Sinapsis.'


def raw_summaries(records):
    from app.post_attendance import local_today
    ids = [record.id for record in records]
    values = {row.exam_session_id: row for row in m.OnlineResultsMarking.query.filter(
        m.OnlineResultsMarking.exam_session_id.in_(ids)).all()} if ids else {}
    result = {}
    for record in records:
        value = values.get(record.id)
        status = value.status if value else 'Pending'
        available = bool(record.session_date and record.session_date <= local_today())
        completed = int(available and status == 'Completed')
        result[record.id] = dict(online=True, enabled=available, gate='SEMI-UNBLOCKED' if available else 'BLOCKED',
            total=1, completed=completed, status=status, marking_status=status,
            management_modules=['All modules'] if available and not completed else [],
            management_action=MARKING_ACTION,
            row_keys=[f'online:{record.id}:{value.revision if value else 0}'])
    return result


def presentation(record):
    from app.digitalisation_process import safe_url
    from app.results_tracking import summaries
    from app.results_communication import contexts, presentation as communication_view, permissions
    data = summaries([record])[record.id]
    value = db.session.get(m.OnlineResultsMarking, record.id)
    events = m.OnlineResultsMarkingEvent.query.filter_by(exam_session_id=record.id).order_by(
        m.OnlineResultsMarkingEvent.id.desc()).all()
    return dict(**data, id=record.id, name=record.exam_session_name, date=record.session_date.strftime('%d/%m/%Y'),
        rows=[], bundle_url='', bundle_code='', folder=safe_url(record.digitalised_exams_url),
        marking=dict(status=data['marking_status'], revision=value.revision if value else 0,
            can_edit=data['enabled'] and permissions()['moderate'],
            history=[dict(at=e.at.isoformat()+'Z' if e.at.tzinfo is None else e.at.isoformat(),
                          actor=e.actor, action=e.action, detail=e.detail) for e in events]),
        communication=communication_view(contexts([record], {record.id: data})[record.id]))


def mutate(record, fields):
    from app.post_attendance import local_today
    from app.results_communication import actor, permissions
    if record.format not in FORMATS:
        abort(404)
    if not permissions()['moderate']:
        abort(403)
    if not record.session_date or record.session_date > local_today():
        raise ValueError('Marking is available from the exam session date.')
    status = fields.get('status')
    if status not in STATUSES:
        raise ValueError('Choose Pending, In progress or Completed.')
    value = m.OnlineResultsMarking.query.filter_by(exam_session_id=record.id).with_for_update().populate_existing().first()
    if str(fields.get('revision')) != str(value.revision if value else 0):
        raise ValueError('Marking changed in another window. Reload and try again.')
    previous = value.status if value else 'Pending'
    if previous == status:
        raise ValueError('Marking already has this status.')
    if previous == 'Completed' and fields.get('confirmed') != '1':
        raise ValueError('Confirm reopening Marking and clearing moderation, Results release and institution notification marks for the entire group.')
    if not value:
        value = m.OnlineResultsMarking(exam_session_id=record.id, status=status)
        db.session.add(value)
    else:
        value.status = status
        value.revision += 1
    detail = f'{previous} → {status}.'
    if status == 'Completed':
        detail += ' All modules marked and final results uploaded to Sinapsis.'
    db.session.add(m.OnlineResultsMarkingEvent(exam_session_id=record.id, actor=actor(),
        action='Marking reopened' if previous == 'Completed' else 'Marking updated', detail=detail))
    db.session.commit()


def action_rows(year):
    from app.post_attendance import local_today
    records = m.ExamSession.query.filter(m.ExamSession.format.in_(FORMATS),
        extract('year', m.ExamSession.session_date) == year, m.ExamSession.session_date <= local_today()).all()
    summaries = raw_summaries(records)
    rows = []
    for record in records:
        if not summaries[record.id]['management_modules']:
            continue
        action = dict(description=MARKING_ACTION, department='MANAGEMENT', overdue=False, risk=False, preserve_period=False)
        rows.append(dict(id=f'online_marking:{record.id}', session=record, sessions=[record], view={'session': record},
            section='results', section_label='Results', results_stage='Marking', actions=[action],
            url=url_for('staff.pre_online_session_control_tower', view='post', session_year=year, open_results=record.id), **action))
    return rows
