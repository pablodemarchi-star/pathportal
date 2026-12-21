"""Read-only, cross-session counts of Confirmed absence reprogramming."""
import json
from collections import defaultdict
from datetime import datetime, timezone

from flask import jsonify
from app import db, models as m
from app.post_attendance import ATTENDANCE_FORMATS, EXAMS

MODULES = ['Speaking', 'Listening and speaking', 'Reading and writing']
PERIODS = {
    'next_july_online': ('July', 7, 'Online'),
    'next_novdec_online': ('November/December', 11, 'Online'),
    'next_novdec_onsite': ('November/December', 11, 'Onsite'),
}


def label(value, options, fallback):
    value = ' '.join(str(value or '').split())
    if not value:
        return fallback
    key = ''.join(value.split()).casefold()
    return next((option for option in options if ''.join(option.split()).casefold() == key), value)


def module_values(raw):
    try:
        values = json.loads(raw or '[]')
    except (TypeError, ValueError):
        values = []
    if not isinstance(values, list):
        values = []
    result = {label(value, MODULES, '') for value in values if isinstance(value, str) and value.strip()}
    return result or {'Modules not recorded'}


def destination(value, origin, sessions):
    if value in PERIODS:
        period, month, format_name = PERIODS[value]
        year = origin.year + 1 if origin else None
        return dict(key=f'period:{year}:{value}', name=f'{period} {year}' if year else f'{period} · Source year not recorded',
                    date='', year=year, format=format_name, date_pending=True,
                    sort_date=f'{year:04d}-{month:02d}-01' if year else '9999-12-31')
    if value.isdigit():
        target = sessions.get(int(value))
        if target:
            return dict(key=f'session:{target.id}', name=target.exam_session_name,
                date=target.session_date.isoformat() if target.session_date else '',
                year=target.session_date.year if target.session_date else None,
                format=target.format or 'Not recorded', date_pending=not bool(target.session_date),
                sort_date=target.session_date.isoformat() if target.session_date else '9999-12-31')
        return dict(key=f'unavailable:{value}', name='Rescheduling session no longer available',
                    date='', year=None, format='Not recorded', date_pending=False, sort_date='9999-12-31')
    return dict(key='unselected' if not value else f'unknown:{value}',
                name='Rescheduling destination not selected' if not value else 'Unrecognised rescheduling destination',
                date='', year=None, format='Not recorded', date_pending=False, sort_date='9999-12-31')


def selected(row):
    return (row.rescheduled_for or '').strip() or (row.requested_rescheduled_for or '').strip()


def approved_rows():
    from app.post_attendance import RESCHEDULING_FIELDS
    candidates = (db.session.query(m.AbsenceCandidate.id,
        *(getattr(m.AbsenceCandidate, key) for key in RESCHEDULING_FIELDS),
        m.AbsenceCandidate.sinapsis_updated_at, m.AbsenceCandidate.sinapsis_fingerprint,
        m.ExamSession.session_date)
        .join(m.ExamSession, m.ExamSession.id == m.AbsenceCandidate.exam_session_id)
        .filter(m.AbsenceCandidate.review_status == 'Confirmed', m.ExamSession.format.in_(ATTENDANCE_FORMATS))
        .order_by(m.AbsenceCandidate.id).all())
    target_ids = {int(selected(row)) for row in candidates if selected(row).isdigit()}
    sessions = {row.id: row for row in db.session.query(m.ExamSession.id, m.ExamSession.exam_session_name,
        m.ExamSession.session_date, m.ExamSession.format).filter(m.ExamSession.id.in_(target_ids)).all()} if target_ids else {}
    return candidates, sessions


def consolidated_counts():
    """Two read-only SELECTs; private candidate details never enter the summary response."""
    from app.post_attendance import rescheduling_updated
    candidates, sessions = approved_rows()
    groups = {}
    for row in candidates:
        info = destination(selected(row), row.session_date, sessions)
        group = groups.setdefault(info['key'], dict(info, pending_sinapsis=0, candidates=set(), levels=defaultdict(set), cells=defaultdict(set), modules=defaultdict(set)))
        if not rescheduling_updated(row):
            group['pending_sinapsis'] += 1
        identity = row.number.strip().casefold() if row.number and row.number.strip() else f'missing-number:{row.id}'
        exam = label(row.exam, EXAMS, 'Level not recorded')
        group['candidates'].add(identity)
        group['levels'][exam].add(identity)
        for module in module_values(row.absent_modules):
            group['cells'][(exam, module)].add(identity)
            group['modules'][module].add(identity)
    result = []
    level_order = {value: index for index, value in enumerate(EXAMS)}
    module_order = {value: index for index, value in enumerate(MODULES)}
    for group in sorted(groups.values(), key=lambda item: (item['sort_date'], item['format'], item['name'], item['key'])):
        modules = sorted(group['modules'], key=lambda value: (module_order.get(value, 99), value.casefold()))
        levels = sorted(group['levels'], key=lambda value: (level_order.get(value, 99), value.casefold()))
        result.append(dict(key=group['key'], name=group['name'], date=group['date'], year=group['year'],
            format=group['format'], date_pending=group['date_pending'], modules=modules,
            pending_sinapsis=group['pending_sinapsis'],
            pdf_available=group['pending_sinapsis']==0 and group['key'].startswith(('session:', 'period:')),
            levels=[dict(level=exam, total=len(group['levels'][exam]),
                         module_counts={module: len(group['cells'][(exam, module)]) for module in modules}) for exam in levels],
            module_totals={module: len(group['modules'][module]) for module in modules}, total=len(group['candidates'])))
    return dict(groups=result, destination_count=len(result),
                updated_at=datetime.now(timezone.utc).isoformat(), scope='all_origin_sessions')


def response():
    from app.routes import require_menu_view
    require_menu_view('pre_session_control_tower')
    from flask import url_for
    data = consolidated_counts()
    for group in data['groups']:
        group['pdf_url'] = url_for('attendance.rescheduling_considerations_pdf', destination=group['key'])
    result = jsonify(ok=True, **data)
    result.headers['Cache-Control'] = 'private, no-store'
    result.headers['X-Content-Type-Options'] = 'nosniff'
    return result
