"""Admin follow-up for expired or manually reopened session forms."""
from datetime import datetime, time, timedelta, timezone
from flask import url_for
from sqlalchemy import extract
from sqlalchemy.orm import load_only
from app import db, models as m
from app.exam_centre_feedback import feedback_window, external_enabled

FORMATS={'Onsite','Online','Online at exam centre'}
EXPIRED_ACTION='Ask Management to reopen the form and contact session staff to resolve the issue'
EXPIRED_ACTIONS={
    'report':EXPIRED_ACTION,
    'feedback':'Ask Management to reopen the feedback form and contact the institution to resolve the issue',
    'external':'Ask Management to reopen the feedback form and contact the external institution to resolve the issue',
}
REOPENED_ACTIONS={
    'report':'Contact session staff to complete and submit the reopened form',
    'feedback':'Contact the institution to complete and submit the reopened feedback form',
    'external':'Contact the external institution to complete and submit the reopened feedback form',
}


def action_rows(year, now=None, views=None):
    """Load only saved states, in batches; never load answers or external services."""
    from app.routes import LOCAL_TZ
    now=(now or datetime.now(timezone.utc)).astimezone(LOCAL_TZ)
    records=m.ExamSession.query.options(load_only(m.ExamSession.id,m.ExamSession.exam_session_name,m.ExamSession.session_date,m.ExamSession.format,m.ExamSession.exam_session_organised_by,m.ExamSession.external_feedback_enabled)).filter(extract('year',m.ExamSession.session_date)==year,
        m.ExamSession.format.in_(FORMATS),m.ExamSession.session_date<=now.date()).all()
    ids=[record.id for record in records]
    if not ids:return []
    reports={sid for sid, in db.session.query(m.StaffExamSessionReport.exam_session_id).filter(m.StaffExamSessionReport.exam_session_id.in_(ids))}
    feedbacks={sid for sid, in db.session.query(m.ExamCentreFeedback.exam_session_id).filter(m.ExamCentreFeedback.exam_session_id.in_(ids))}
    external_feedbacks={ident for ident, in db.session.query(m.ExternalInstitutionFeedback.institution_id).filter(m.ExternalInstitutionFeedback.exam_session_id.in_(ids))}
    institutions={}
    for institution in m.ExamFeedbackInstitution.query.filter(m.ExamFeedbackInstitution.exam_session_id.in_(ids),m.ExamFeedbackInstitution.active.is_(True)):
        institutions.setdefault(institution.exam_session_id,[]).append(institution)
    grants={(row.exam_session_id,row.kind,row.institution_id):row.is_open for row in m.SessionFormAccess.query.filter(m.SessionFormAccess.exam_session_id.in_(ids))}
    rows=[]
    for record in records:
        report_close=datetime.combine(record.session_date+timedelta(days=2 if record.format=='Online at exam centre' else 1),time.min,tzinfo=LOCAL_TZ)
        targets=[('report',0,'End-of-session report',record.id in reports,report_close)]
        if record.exam_session_organised_by!='Path Examinations':
            targets.append(('feedback',0,'Institution feedback',record.id in feedbacks,feedback_window(record)[1]))
        if external_enabled(record):
            targets.extend(('external',institution.id,'External feedback · '+institution.name,institution.id in external_feedbacks,
                feedback_window(record,external=True)[1]) for institution in institutions.get(record.id,[]))
        for kind,ident,label,saved,closes_at in targets:
            reopened=grants.get((record.id,kind,ident),False)
            expired=bool(closes_at and now>=closes_at)
            if not reopened and (saved or not expired):continue
            description=REOPENED_ACTIONS[kind] if reopened else EXPIRED_ACTIONS[kind]
            overdue=expired and not saved
            action=dict(department='ADMIN',description=description,overdue=overdue,risk=False,preserve_period=False)
            rows.append(dict(id=f'session-form:{record.id}:{kind}:{ident}',session=record,sessions=[record],
                view=(views or {}).get(record.id,{'session':record}),department='ADMIN',description=description,
                section='session_forms',section_label=label,form_kind=kind,institution_id=ident,
                overdue=overdue,risk=False,preserve_period=False,actions=[action],
                url=url_for('quality_control.index',tab='reports',session_year=record.session_date.year,format=record.format,open_report=record.id)))
    return rows
