"""Immutable bilingual institutional feedback, available on each exam date only."""
from datetime import datetime, time, timezone
from flask import Blueprint, abort, jsonify, request
from sqlalchemy.exc import IntegrityError
from app import db, validate_csrf
from app.models import ExamCentreFeedback, ExamSession, ExamSessionJourneyShare, ExamFeedbackInstitution, ExternalInstitutionFeedback
from app.exam_centre_feedback_text import feedback_copy, QUESTIONS, OPEN_QUESTIONS

feedback_bp = Blueprint('exam_centre_feedback', __name__)


def feedback_available(record, now=None):
    from app.routes import LOCAL_TZ
    now = now or datetime.now(timezone.utc)
    return bool(record.session_date and now.astimezone(LOCAL_TZ).date() == record.session_date)


def external_enabled(record):
    return record.external_feedback_enabled or record.exam_session_organised_by == 'Path Examinations'


def feedback_requirements(record):
    cards=[]
    if record.exam_session_organised_by != 'Path Examinations':
        cards.append(dict(title='Exam centre feedback', submitted=ExamCentreFeedback.query.filter_by(exam_session_id=record.id).first() is not None))
    if external_enabled(record):
        submitted={row.institution_id for row in ExternalInstitutionFeedback.query.filter_by(exam_session_id=record.id).all()}
        cards += [dict(title='External feedback - '+institution.name,submitted=institution.id in submitted) for institution in ExamFeedbackInstitution.query.filter_by(exam_session_id=record.id,active=True).order_by(ExamFeedbackInstitution.id).all()]
    return cards


def feedback_complete(record):
    cards=feedback_requirements(record)
    return bool(cards and all(card['submitted'] for card in cards))


def feedback_states(cards, now=None, external=False):
    from app.routes import LOCAL_TZ
    today = (now or datetime.now(timezone.utc)).astimezone(LOCAL_TZ).date()
    result=[]
    for card in cards:
        record=db.session.get(ExamSession,card['session_id'])
        choices=[]
        if external and external_enabled(record):
            submitted={row.institution_id for row in ExternalInstitutionFeedback.query.filter_by(exam_session_id=record.id).all()}
            choices=[dict(id=item.id,name=item.name,submitted=item.id in submitted) for item in ExamFeedbackInstitution.query.filter_by(exam_session_id=record.id,active=True).order_by(ExamFeedbackInstitution.id).all()]
        allowed=bool(choices) if external else record.exam_session_organised_by!='Path Examinations'
        sent=all(item['submitted'] for item in choices) if choices else bool(ExamCentreFeedback.query.filter_by(exam_session_id=record.id).first()) if not external else False
        result.append(dict(card,feedback_allowed=allowed,external_feedback_options=choices,feedback_submitted=sent,
            feedback_available=allowed and card['session_date']==today,feedback_date_available=card['session_date']==today,
            feedback_opens_at=datetime.combine(card['session_date'],time.min,tzinfo=LOCAL_TZ).isoformat() if card['session_date'] else ''))
    return result


@feedback_bp.post('/path-session-journey/<token>/institution/feedback/<int:session_id>')
def submit(token, session_id):
    from app.routes import monthly_unified_total_session_ids
    share = ExamSessionJourneyShare.query.filter(ExamSessionJourneyShare.token==token,ExamSessionJourneyShare.audience.in_(['institution','external'])).first_or_404()
    if not share.is_enabled or share.revoked_at:
        abort(410)
    text = feedback_copy(request.form.get('language'))
    if not validate_csrf():
        return jsonify(ok=False, error=text['csrf']), 400
    if session_id not in monthly_unified_total_session_ids(share.exam_session):
        abort(404)
    record = db.session.get(ExamSession, session_id)
    if not record:
        abort(404)
    institution=None
    if share.audience=='external':
        institution=ExamFeedbackInstitution.query.filter_by(id=request.form.get('external_institution_id',type=int),exam_session_id=record.id,active=True).first()
        if not external_enabled(record) or not institution:
            return jsonify(ok=False,error=text['choose_institution']),400
        existing=ExternalInstitutionFeedback.query.filter_by(institution_id=institution.id).first()
    else:
        if record.exam_session_organised_by=='Path Examinations':return jsonify(ok=False,error=text['external_only']),403
        existing=ExamCentreFeedback.query.filter_by(exam_session_id=record.id).first()
    if not feedback_available(record):
        return jsonify(ok=False, error=text['expired']), 403
    if existing:
        return jsonify(ok=False, error=text['locked']), 409
    values, errors = {}, {}
    for key, *_ in QUESTIONS:
        raw = request.form.get(key + '_score', '')
        score = int(raw) if raw in {str(number) for number in range(1, 11)} else None
        if score is None:
            errors[key + '_score'] = text['invalid_score']
        comment = request.form.get(key + '_comment', '').strip()
        if score is not None and score <= 7 and not comment:
            errors[key + '_comment'] = text['missing_comment']
        if len(comment) > 10000:
            errors[key + '_comment'] = text['too_long']
        values[key + '_score'] = score
        values[key + '_comment'] = comment if score is not None and score <= 7 else ''
    for key, *_ in OPEN_QUESTIONS:
        values[key] = request.form.get(key, '').strip()
        if len(values[key]) > 10000:
            errors[key] = text['too_long']
    if errors:
        return jsonify(ok=False, error=text['missing'], fields=errors), 400
    model=ExternalInstitutionFeedback if institution else ExamCentreFeedback
    extra=dict(institution_id=institution.id,institution_name=institution.name) if institution else {}
    db.session.add(model(exam_session_id=record.id, share_id=share.id,**extra,
        session_year=record.session_date.year, session_name=record.exam_session_name,
        language='es' if request.form.get('language') == 'es' else 'en', **values))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify(ok=False, error=text['locked']), 409
    return jsonify(ok=True, message=text['thanks'])
