"""Immutable bilingual institutional feedback with audience-specific submission windows."""
from datetime import date, datetime, time, timezone, timedelta
from flask import Blueprint, abort, jsonify, request, has_request_context
from sqlalchemy.exc import IntegrityError
from app import db, validate_csrf
from app.models import ExamCentreFeedback, ExamSession, ExamSessionJourneyShare, ExamFeedbackInstitution, ExternalInstitutionFeedback
from app.exam_centre_feedback_text import feedback_copy, QUESTIONS, OPEN_QUESTIONS

feedback_bp = Blueprint('exam_centre_feedback', __name__)


ONLINE_FEEDBACK_EXCEPTION_END = date(2026,12,11)


def feedback_window(record, external=False):
    from app.routes import LOCAL_TZ,argentina_next_business_day
    if not record.session_date:return None,None
    last_date=record.session_date
    if record.format=='Online' and not external:
        last_date=max(argentina_next_business_day(record.session_date),ONLINE_FEEDBACK_EXCEPTION_END)
    return (datetime.combine(record.session_date,time.min,tzinfo=LOCAL_TZ),
            datetime.combine(last_date+timedelta(days=1),time.min,tzinfo=LOCAL_TZ))


def feedback_available(record, now=None, external=False):
    from app.routes import LOCAL_TZ
    opens,closes=feedback_window(record,external=external)
    current=(now or datetime.now(timezone.utc)).astimezone(LOCAL_TZ)
    return bool(opens and opens<=current<closes)


def external_enabled(record):
    return record.external_feedback_enabled or record.exam_session_organised_by == 'Path Examinations'


def online_path_session(record):
    return record.format in {'Online','Online at exam centre'} and record.exam_session_organised_by == 'Path Examinations'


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
    return all(card['submitted'] for card in cards) if cards else online_path_session(record)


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
        opens,closes=feedback_window(record,external=external)
        date_available=feedback_available(record,now=now,external=external)
        from app.session_form_access import opened
        reopened = opened(record,'feedback') if not external else False
        for choice in choices:choice['reopened']=opened(record,'external',choice['id'])
        any_reopened=reopened or any(choice['reopened'] for choice in choices)
        copy=None
        if record.format=='Online' and not external:
            copy=feedback_copy(request.args.get('lang') if has_request_context() else 'en')
            spanish=bool(has_request_context() and request.args.get('lang')=='es')
            deadline=(closes-timedelta(days=1)).strftime('%d/%m/%Y') if closes else ''
            copy['expired']=('La evaluación solo puede enviarse dentro del plazo indicado (hora argentina).' if spanish else 'Feedback can only be submitted within the indicated period (Argentina time).')
            copy['deadline_note']=(f'Fecha límite: {deadline}, 23:59 (hora argentina).' if spanish else f'Submission deadline: {deadline}, 23:59 (Argentina time).')
            copy['closed']='Plazo de envío finalizado' if spanish else 'Submission period closed'
            if closes and today>=closes.date():copy['unavailable']=copy['closed']
        result.append(dict(card,feedback_copy=copy,feedback_allowed=allowed,external_feedback_options=choices,feedback_submitted=sent,
            feedback_available=allowed and (date_available or any_reopened),feedback_date_available=date_available or any_reopened,
            feedback_locked=sent and not any_reopened,feedback_reopened=reopened,
            feedback_reopenings={str(choice['id']):choice['reopened'] for choice in choices},
            feedback_opens_at=opens.isoformat() if opens else '',feedback_closes_at=closes.isoformat() if closes else ''))
    return result


@feedback_bp.route('/path-session-journey/<token>/institution/feedback/<int:session_id>',methods=['GET','POST'])
def submit(token, session_id):
    from app.routes import monthly_unified_total_session_ids
    share = ExamSessionJourneyShare.query.filter(ExamSessionJourneyShare.token==token,ExamSessionJourneyShare.audience.in_(['institution','external'])).first_or_404()
    if not share.is_enabled or share.revoked_at:
        abort(410)
    text = feedback_copy(request.form.get('language'))
    if request.method=='POST' and not validate_csrf():
        return jsonify(ok=False, error=text['csrf']), 400
    if session_id not in monthly_unified_total_session_ids(share.exam_session):
        abort(404)
    record = db.session.get(ExamSession, session_id)
    if not record:
        abort(404)
    from app.post_attendance import lock_session
    from app.session_form_access import opened,version as access_version,snapshot as form_snapshot,submitted as form_submitted
    if request.method=='POST':lock_session(record)
    institution=None
    if share.audience=='external':
        institution=ExamFeedbackInstitution.query.filter_by(id=request.values.get('external_institution_id',type=int),exam_session_id=record.id,active=True).first()
        if not external_enabled(record) or not institution:
            return jsonify(ok=False,error=text['choose_institution']),400
        existing=ExternalInstitutionFeedback.query.filter_by(institution_id=institution.id).first()
    else:
        if record.exam_session_organised_by=='Path Examinations':return jsonify(ok=False,error=text['external_only']),403
        existing=ExamCentreFeedback.query.filter_by(exam_session_id=record.id).first()
    kind='external' if institution else 'feedback'
    ident=institution.id if institution else 0
    reopened=opened(record,kind,ident)
    if request.method=='GET':
        response=jsonify(ok=True,reopened=reopened,access_revision=access_version(record,kind,ident),
            submitted=bool(existing),values=feedback_values(existing) if existing and reopened else {})
        response.headers['Cache-Control']='private, no-store'
        return response
    if not reopened and not feedback_available(record,external=share.audience=='external'):
        message=('La evaluación solo puede enviarse dentro del plazo indicado (hora argentina).' if request.form.get('language')=='es' else 'Feedback can only be submitted within the indicated period (Argentina time).') if record.format=='Online' and share.audience=='institution' else text['expired']
        return jsonify(ok=False, error=message), 403
    if existing and not reopened:
        return jsonify(ok=False, error=text['locked']), 409
    if reopened and request.form.get('_access_revision')!=access_version(record,kind,ident):
        return jsonify(ok=False,code='stale_form',error='Form access changed. Reload this journey before submitting.'),409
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
    before=form_snapshot(existing)
    if existing:
        for key,value in values.items():setattr(existing,key,value)
        existing.language='es' if request.form.get('language')=='es' else 'en'
        existing.submitted_at=datetime.now(timezone.utc)
        saved=existing
    else:
        saved=model(exam_session_id=record.id, share_id=share.id,**extra,
            session_year=record.session_date.year,session_name=record.exam_session_name,
            language='es' if request.form.get('language')=='es' else 'en',**values)
        db.session.add(saved)
    try:
        db.session.flush()
        form_submitted(record,kind,ident,institution.name if institution else record.exam_session_name,before,form_snapshot(saved))
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify(ok=False, error=text['locked']), 409
    return jsonify(ok=True, message=text['thanks'])


def feedback_values(saved):
    return {key:str(getattr(saved,key)) for key in
        [field for question,*_ in QUESTIONS for field in (question+'_score',question+'_comment')]+[key for key,*_ in OPEN_QUESTIONS]}
