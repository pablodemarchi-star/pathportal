"""Annual staff survey, independent anonymous responses and invoice completion gates."""
import json
import secrets
import uuid
from datetime import datetime, time, timedelta, timezone
from flask import Blueprint, abort, current_app, jsonify, redirect, render_template, request, session, url_for
from sqlalchemy import extract
from app import db, login_required, validate_csrf
from app import models as m

bp = Blueprint('staff_feedback', __name__)
ACTIVE_EXCLUDED = {'Declined', 'Cancelled'}
INTRO = "Your experience matters to us! As we conclude another year of examination sessions, we would love to hear about your experience working with Path Examinations. Your feedback helps us recognise our achievements, identify areas for improvement and continue building a supportive, professional and rewarding experience for everyone involved."
SCALE_INTRO = 'Please rate the following questions on a scale from 1 to 10.'
FEEDBACK_NOTE = 'Your honest, constructive and realistic feedback, taking into account practical considerations and what can reasonably be achieved, is greatly appreciated!'
THANKS = "Thank you for sharing your experience and for being part of Path Examinations. We truly value your commitment, professionalism and contribution to making every candidate’s examination experience a positive one. Your feedback helps us continue learning, improving and growing together. Thank you for being part of Path!"


def now_local():
    from app.routes import LOCAL_TZ
    return datetime.now(LOCAL_TZ)


def person_for(ref):
    return db.session.get(m.PotentialEntry if ref.startswith('potential:') else m.AcademicStaff, int(ref.split(':')[-1]))


def eligible(person):
    return bool(person and set(person.roles_list()) & {'Examiner', 'Supervisor', 'RSG', 'RSG!'})


def invoice_profile_allowed(person):
    return bool(person and set(person.roles_list()) != {'Intern'})


def submission_deadline(year):
    from app.routes import LOCAL_TZ, staff_payment_settings
    settings = staff_payment_settings()
    if not settings or not settings.next_payment_date:
        return None
    payment_at = datetime.combine(settings.next_payment_date, time(17), tzinfo=LOCAL_TZ)
    return payment_at - timedelta(hours=27)


def deadline_label(deadline):
    return (deadline.strftime('%d/%m/%Y at %I:%M %p').lower() + ' (GMT-3)'
            if deadline else 'To be confirmed')


def deadline_exception_for(ref, year):
    return m.StaffSubmissionDeadlineException.query.filter_by(person_ref=ref, year=year).populate_existing().first()


def assignments(ref, year):
    field = 'potential_entry_id' if ref.startswith('potential:') else 'team_member_id'
    ident = int(ref.split(':')[-1])
    result = []
    for role, model in [('supervisor', m.ExamSessionSupervisorAssignment), ('examiner', m.ExamSessionExaminerAssignment), ('intern', m.ExamSessionInternAssignment)]:
        rows = (model.query.join(m.ExamSession).filter(getattr(model, field) == ident,
                extract('year', m.ExamSession.session_date) == year,
                model.participation_status.notin_(ACTIVE_EXCLUDED)).all())
        result.extend((role, item, item.exam_session) for item in rows)
    if field == 'team_member_id':
        result.extend(('emergency_contact', record, record) for record in m.ExamSession.query.filter(
            m.ExamSession.emergency_contact_member_id == ident, extract('year', m.ExamSession.session_date) == year,
            m.ExamSession.emergency_contact_participation_status.notin_(ACTIVE_EXCLUDED)).all())
    return result


def receipt_for(ref, year):
    return m.StaffFeedbackCompletion.query.filter_by(person_ref=ref, year=year).populate_existing().first()


def lock_receipt(ref, year):
    connection = db.session.connection()
    if db.engine.dialect.name == 'sqlite' and not connection.connection.driver_connection.in_transaction:
        connection.exec_driver_sql('BEGIN IMMEDIATE')
    row = m.StaffFeedbackCompletion.query.filter_by(person_ref=ref, year=year).with_for_update().populate_existing().first()
    if row is None:
        row = m.StaffFeedbackCompletion(person_ref=ref, year=year)
        db.session.add(row)
        db.session.flush()
    return row


def q(key, text, kind='scale', low='Very poor', high='Excellent', **options):
    return dict(key=key, text=text, kind=kind, low=low, high=high, **options)


def questionnaire(person, rows, year, today):
    confirmed = [(role, item, record) for role, item, record in rows
                 if record.session_date <= today and (record.emergency_contact_participation_status if role == 'emergency_contact' else item.participation_status) == 'Confirmed']
    groups = [dict(number=1, title='Your experience with Path Examinations', questions=[
        q('overall_period', 'How would you rate your overall experience working with Path Examinations during this examination period?'),
        q('supported', 'How supported, valued and cared for did you feel as a member of the Path Examinations team?', low='Not at all', high='Extremely')]),
        dict(number=2, title='New examination structure – RW & LS', questions=[
        q('grouping', 'How would you rate the new grouping of skills into Reading and Writing (RW) and Listening and Speaking (LS) modules?'),
        q('both_modules', 'How comfortable did you feel being responsible for both RW and LS modules during the same exam session?', low='Not at all comfortable', high='Extremely comfortable', skip='I was not responsible for both modules.')]),
        dict(number=3, title='Sinapsis and new session portal', questions=[
        q('sinapsis', 'How would you rate the Sinapsis updates in terms of usability and efficiency?'),
        q('portal', 'How useful and user-friendly did you find the new ‘Your exam sessions’ portal?', low='Not at all useful', high='Extremely useful')])]
    if any(role == 'examiner' for role, _, _ in confirmed):
        groups.append(dict(number=4, title='Your experience as an Examiner', questions=[
            q('examiner_materials', 'How would you rate the clarity and suitability of the examination materials, instructions and marking criteria?'),
            q('examiner_organisation', 'How would you rate the scheduling, organisation and support provided during exam sessions?')]))
    if any(role == 'supervisor' and not item.is_remote and record.format in {'Onsite', 'Online at exam centre'} for role, item, record in confirmed):
        groups.append(dict(number=5, title='Your experience as a Supervisor', questions=[
            q('supervisor_planning', 'How would you rate the planning, scheduling and coordination of examination sessions?'),
            q('supervisor_resources', 'How would you rate the resources, logistics and operational support provided for your sessions?')]))
    if any(role in {'examiner', 'supervisor'} and not getattr(item, 'is_remote', False) and record.format == 'Online' for role, item, record in confirmed):
        groups.append(dict(number=6, title='Online examination experience', questions=[
            q('online_organisation', 'How would you rate the organisation and coordination of online exam sessions, including Zoom management, scheduling and communication?'),
            q('online_support', 'How would you rate the support provided by Path Examinations in handling technical difficulties or unexpected situations during online sessions?', skip='I did not require support.'),
            q('online_procedures', 'How effectively do you think our online examination procedures contribute to a positive, secure and reassuring experience for candidates?', low='Not at all effectively', high='Extremely effectively')]))
    looking = []
    if str(getattr(person, 'started_in', '') or '') != str(year):
        looking.append(q('improvements_noticed', 'Compared with last year, what improvements have you noticed at Path Examinations?', kind='text', optional=True))
    looking += [q('academic_improvements', 'What academic improvements would you suggest for next year?', kind='text', optional=True, hint='Consider examination content, assessment procedures, materials, marking criteria or academic support.'),
                q('operational_improvements', 'What administrative or operational improvements would you suggest for next year?', kind='text', optional=True, hint='Consider communication, scheduling, logistics, staff coordination, Sinapsis, the Session Portal or online exam procedures.')]
    roles = []
    profile_roles = set(person.roles_list())
    if 'Supervisor' not in profile_roles: roles.append('Supervisor')
    if 'Examiner' not in profile_roles: roles.append('Examiner')
    roles.append('Exam Session Logistics Manager')
    if not any(role == 'supervisor' and item.is_remote for role, item, _ in confirmed): roles.append('Remote Supervisor')
    if not any(role == 'emergency_contact' for role, _, _ in confirmed): roles.append('Emergency Contact')
    roles.append('Other (not listed above)')
    groups += [dict(number=7, title='Looking back and moving forward', questions=looking),
               dict(number=8, title='Overall experience and future opportunities', questions=[
                   q('overall_experience', 'Overall, how would you rate your experience working with Path Examinations?'),
                   q('continue_next_year', 'Would you like to continue working with Path Examinations next year?', kind='choice', choices=['Yes', 'No', 'Not sure yet'], identified_only=True),
                   q('explore_roles', 'Would you be interested in exploring other roles within Path Examinations?', kind='choice', choices=['Yes', 'No'], identified_only=True),
                   q('roles', 'Which role(s) would you be interested in exploring?', kind='multi', choices=roles, identified_only=True, condition='explore_roles'),
                   q('other_role', 'Please specify which other role you would be interested in taking on during our examination period. You may also suggest a role that does not currently exist at Path Examinations.', kind='text', identified_only=True, condition='roles')])]
    for group in groups:
        for index, question in enumerate(group['questions'], 1):
            question['number'] = '' if question['key'] == 'other_role' else f"{group['number']}.{index}"
    return groups


def portal_state(ref, year, include_form=False):
    from app.routes import LOCAL_TZ
    person = person_for(ref)
    rows = assignments(ref, year)
    current = now_local()
    from app.senior_feedback import is_senior
    senior = is_senior(person)
    invoice_last = max((record.session_date for _, _, record in rows), default=None)
    last = max((record.session_date for _, _, record in rows
                if not senior or record.format in {'Onsite', 'Online at exam centre'}), default=None)
    opens = datetime.combine(last, time(17), tzinfo=LOCAL_TZ) if last else None
    deadline = submission_deadline(year)
    exception = deadline_exception_for(ref, year)
    exception_enabled = bool(exception and exception.enabled)
    expired = bool(deadline and current > deadline)
    within_window = bool(opens and current >= opens and deadline and (not expired or exception_enabled))
    profile_allowed = invoice_profile_allowed(person)
    available = within_window and profile_allowed
    receipt = receipt_for(ref, year)
    required = (senior or eligible(person)) and bool(rows)
    complete = bool(receipt and receipt.completed)
    if not profile_allowed:
        timing_reason = 'Invoice uploads are not available for profiles with only the Intern role.'
    elif not opens:
        timing_reason = ('No active Onsite or Online at exam centre assignments are recorded for this year.' if senior else 'No active exam session assignments are recorded for this year.')
    elif current < opens:
        timing_reason = f'Available from {opens:%d/%m/%Y} at 17:00 (GMT-3), after your last assigned {"Onsite or Online at exam centre session" if senior else "exam session"}.'
    elif expired and not exception_enabled:
        timing_reason = f'The submission deadline was {deadline_label(deadline)}. Staff feedback and invoice uploads are closed. Please contact Path Examinations to confirm the next scheduled payment date.'
    elif not deadline:
        timing_reason = 'The invoice submission deadline has not been configured.'
    else:
        timing_reason = ''
    invoice_timing_ready = bool(invoice_last and current >= datetime.combine(invoice_last, time(17), tzinfo=LOCAL_TZ))
    result = dict(senior=senior, required=required, completed=complete, revision=receipt.revision if receipt else 0,
                  invoice_profile_allowed=profile_allowed, available=available,
                  opens_at=opens.isoformat() if opens else None, reason=timing_reason,
                  submission_deadline=deadline.isoformat() if deadline else None,
                  submission_deadline_label=deadline_label(deadline),
                  deadline_expired=expired, deadline_exception=exception_enabled,
                  exception_revision=exception.revision if exception else 0,
                  exception_actor=exception.updated_by if exception else '',
                  invoice_allowed=available and invoice_timing_ready and (not required or complete),
                  invoice_reason=timing_reason or ('Invoice uploads open after your last assigned exam session at 17:00 (GMT-3).' if not invoice_timing_ready else '') or ('Complete Staff feedback before uploading your invoice.' if required and not complete else ''))
    if include_form and required and not complete and senior:
        from app.senior_feedback import questionnaire as senior_questionnaire, draft_for
        result['groups'] = senior_questionnaire()
        draft = draft_for(ref, year)
        result['values'] = json.loads(draft.answers_json) if draft else {}
        return result
    if include_form and required and not complete:
        result['groups'] = questionnaire(person, rows, year, current.date())
        result['values'] = {}
        if receipt and not receipt.last_anonymous:
            previous = m.StaffFeedbackResponse.query.filter_by(person_ref=ref, year=year).order_by(m.StaffFeedbackResponse.submitted_on.desc(), m.StaffFeedbackResponse.id.desc()).all()
            # Identified response sequence is stored only inside identified answers.
            if previous:
                latest = max(previous, key=lambda item: json.loads(item.answers_json).get('_revision', 0))
                result['values'] = json.loads(latest.answers_json)
                result['values']['identity_mode'] = 'profile'
    return result


def validate_answers(groups, incoming):
    if not isinstance(incoming, dict): raise ValueError('Complete the feedback form before submitting.')
    mode = incoming.get('identity_mode')
    if mode not in {'anonymous', 'profile'}:
        raise ValueError('Choose anonymous feedback or feedback linked to your profile.')
    anonymous = mode == 'anonymous'
    answers = {}
    for group in groups:
        for question in group['questions']:
            key = question['key']
            if anonymous and question.get('identified_only'): continue
            if question.get('condition') == 'explore_roles' and answers.get('explore_roles') != 'Yes': continue
            if question.get('condition') == 'roles' and 'Other (not listed above)' not in answers.get('roles', []): continue
            value = incoming.get(key)
            if question['kind'] == 'scale':
                if value == 'not_applicable' and question.get('skip'):
                    answers[key] = value; continue
                if type(value) is not int or not 1 <= value <= 10:
                    raise ValueError(f"Choose a rating from 1 to 10 for question {question['number']}.")
            elif question['kind'] == 'choice':
                if value not in question['choices']: raise ValueError(f"Select an answer for question {question['number']}.")
            elif question['kind'] == 'multi':
                if not isinstance(value, list) or not value or any(not isinstance(item, str) or item not in question['choices'] for item in value):
                    raise ValueError('Select at least one role you would like to explore.')
                value = list(dict.fromkeys(value))
            else:
                if value is None: value = ''
                if not isinstance(value, str): raise ValueError('Enter a valid written answer.')
                value = value.strip()
                if len(value) > 5000: raise ValueError('Written answers must not exceed 5,000 characters.')
                if not value and not question.get('optional'): raise ValueError('Please specify the other role you are interested in.')
            answers[key] = value
    return mode, answers


@bp.route('/my-exam-sessions/<token>/staff-feedback/<int:year>', methods=['GET', 'POST'])
def feedback(token, year):
    share = m.StaffExamSessionsShare.query.filter_by(token=token).first_or_404()
    state = portal_state(share.person_ref, year, include_form=request.method == 'GET')
    if not state['required']: abort(404)
    if request.method == 'GET':
        response = jsonify(ok=True, state=state, intro=INTRO, scale_intro=SCALE_INTRO, feedback_note=FEEDBACK_NOTE)
        response.headers['Cache-Control'] = 'private, no-store'
        return response
    if not validate_csrf(): return jsonify(ok=False, error='Security token expired. Reload this page.'), 400
    if not state['available']: return jsonify(ok=False, error=state['reason']), 403
    row = lock_receipt(share.person_ref, year)
    if row.completed or request.form.get('revision') != str(row.revision):
        db.session.rollback()
        return jsonify(ok=False, error='This feedback has changed. Reopen the form to refresh its status.'), 409
    # Recheck the deadline and questionnaire after acquiring the annual receipt lock.
    state = portal_state(share.person_ref, year)
    if not state['available']:
        db.session.rollback(); return jsonify(ok=False, error=state['reason']), 403
    person = person_for(share.person_ref)
    if state['senior']:
        from app.senior_feedback import save
        return save(share.person_ref, year, row, person)
    groups = questionnaire(person, assignments(share.person_ref, year), year, now_local().date())
    try:
        incoming = json.loads(request.form.get('answers', '{}'))
        mode, answers = validate_answers(groups, incoming)
    except (ValueError, TypeError) as error:
        db.session.rollback(); return jsonify(ok=False, error=str(error)), 400
    anonymous = mode == 'anonymous'
    if not anonymous: answers['_revision'] = row.revision
    db.session.add(m.StaffFeedbackResponse(id=uuid.uuid4().hex, year=year,
        person_ref=None if anonymous else share.person_ref, profile_name=None if anonymous else person.full_name,
        entered_name='' if anonymous else person.full_name, submitted_on=now_local().date(), answers_json=json.dumps(answers, ensure_ascii=False),
        questionnaire_json=json.dumps(groups, ensure_ascii=False)))
    row.completed = True
    row.last_anonymous = anonymous
    row.revision += 1
    db.session.commit()
    return jsonify(ok=True, message=THANKS)


def qc_rows(year):
    refs = {str(row.team_member_id) if row.team_member_id else f'potential:{row.potential_entry_id}'
            for model in (m.ExamSessionSupervisorAssignment, m.ExamSessionExaminerAssignment, m.ExamSessionInternAssignment)
            for row in model.query.join(m.ExamSession).filter(extract('year', m.ExamSession.session_date) == year,
                model.participation_status.notin_(ACTIVE_EXCLUDED)).all() if row.team_member_id or row.potential_entry_id}
    refs.update(str(record.emergency_contact_member_id) for record in m.ExamSession.query.filter(
        extract('year', m.ExamSession.session_date) == year, m.ExamSession.emergency_contact_member_id.isnot(None),
        m.ExamSession.emergency_contact_participation_status.notin_(ACTIVE_EXCLUDED)))
    refs.update(row.person_ref for row in m.StaffFeedbackCompletion.query.filter_by(year=year))
    result = []
    for ref in refs:
        person = person_for(ref)
        if not invoice_profile_allowed(person): continue
        state = portal_state(ref, year)
        result.append(dict(ref=ref, name=person.full_name, roles=', '.join(person.roles_list()), **state))
    return sorted(result, key=lambda row: (row['completed'], row['name'].casefold()))


def render_admin(year, years):
    from app.routes import require_menu_view, user_can_edit
    require_menu_view('quality_control')
    status = request.args.get('status', '')
    query = request.args.get('q', '').strip().casefold()
    rows = qc_rows(year)
    if query: rows = [row for row in rows if query in row['name'].casefold()]
    if status in {'pending', 'completed'}: rows = [row for row in rows if row['required'] and row['completed'] == (status == 'completed')]
    responses = m.StaffFeedbackResponse.query.filter_by(year=year).order_by(m.StaffFeedbackResponse.submitted_on.desc(), m.StaffFeedbackResponse.id).all()
    drafts = [item for item in responses if json.loads(item.answers_json).get('_senior_draft')]
    responses = [item for item in responses if not json.loads(item.answers_json).get('_senior_draft')]
    versions = {}
    for ref in {item.person_ref for item in responses if item.person_ref}:
        history = sorted((item for item in responses if item.person_ref == ref),
                         key=lambda item: json.loads(item.answers_json).get('_revision', 0))
        versions.update({item.id: index for index, item in enumerate(history, 1)})
    response = current_app.make_response(render_template('staff_feedback_admin.html', rows=rows, responses=responses, drafts=drafts, versions=versions,
        selected_year=year, years=years, can_edit=user_can_edit('quality_control'),
        deadline=submission_deadline(year), deadline_label=deadline_label, csrf_token=session.setdefault('csrf_token', secrets.token_urlsafe(32))))
    response.headers['Cache-Control'] = 'private, no-store'
    return response


@bp.post('/quality-control/staff-feedback/<int:year>/reopen')
@login_required
def reopen(year):
    from app.routes import require_menu_edit
    require_menu_edit('quality_control')
    if not validate_csrf(): abort(400)
    ref = request.form.get('person_ref', '')
    if not (ref.isdigit() or ref.startswith('potential:') and ref.split(':')[-1].isdigit()): abort(404)
    row = lock_receipt(ref, year)
    if not row.completed or request.form.get('revision') != str(row.revision):
        db.session.rollback(); abort(409)
    row.completed = False
    row.revision += 1
    db.session.add(m.StaffFeedbackReopenEvent(person_ref=ref, year=year, actor=session.get('user', 'Quality control')))
    db.session.commit()
    return redirect(url_for('quality_control.index', tab='staff_feedback', session_year=year))


@bp.post('/quality-control/staff-feedback/<int:year>/deadline-exception')
@login_required
def deadline_exception(year):
    from app.routes import require_menu_edit
    require_menu_edit('quality_control')
    if not validate_csrf(): abort(400)
    ref = request.form.get('person_ref', '')
    if not (ref.isdigit() or ref.startswith('potential:') and ref.split(':')[-1].isdigit()): abort(404)
    person = person_for(ref)
    if not invoice_profile_allowed(person) or not assignments(ref, year): abort(404)
    desired = request.form.get('enabled')
    if desired not in {'0', '1'}: abort(400)
    connection = db.session.connection()
    if db.engine.dialect.name == 'sqlite' and not connection.connection.driver_connection.in_transaction:
        connection.exec_driver_sql('BEGIN IMMEDIATE')
    row = m.StaffSubmissionDeadlineException.query.filter_by(person_ref=ref, year=year).with_for_update().populate_existing().first()
    if request.form.get('revision') != str(row.revision if row else 0):
        db.session.rollback(); abort(409)
    if row is None:
        row = m.StaffSubmissionDeadlineException(person_ref=ref, year=year)
        db.session.add(row)
        db.session.flush()
    row.enabled = desired == '1'
    row.revision += 1
    row.updated_by = session.get('user', 'Quality control')
    row.updated_at = datetime.now(timezone.utc)
    db.session.add(m.StaffSubmissionDeadlineExceptionEvent(person_ref=ref, year=year,
        enabled=row.enabled, actor=row.updated_by))
    db.session.commit()
    return redirect(url_for('quality_control.index', tab='staff_feedback', session_year=year))


@bp.get('/quality-control/staff-feedback/responses/<response_id>')
@login_required
def response_detail(response_id):
    from app.routes import require_menu_view
    require_menu_view('quality_control')
    item = db.get_or_404(m.StaffFeedbackResponse, response_id)
    response = current_app.make_response(render_template('_staff_feedback_response.html', item=item,
        groups=json.loads(item.questionnaire_json), answers=json.loads(item.answers_json)))
    response.headers['Cache-Control'] = 'private, no-store'
    return response


@bp.get('/my-exam-sessions/<token>/senior-feedback/<int:year>')
def senior_form(token, year):
    from app.senior_feedback import INTRO as senior_intro
    share = m.StaffExamSessionsShare.query.filter_by(token=token).first_or_404()
    state = portal_state(share.person_ref, year, include_form=True)
    if not state['senior'] or not state['required']: abort(404)
    if state['completed'] or not state['available']:
        return redirect(url_for('staff.staff_exam_sessions', token=token, session_year=year))
    response = current_app.make_response(render_template('senior_feedback_form.html',
        state=state, intro=senior_intro, person=person_for(share.person_ref), year=year,
        exit_url=url_for('staff.staff_exam_sessions', token=token, session_year=year),
        api=url_for('staff_feedback.feedback', token=token, year=year),
        csrf_token=session.setdefault('csrf_token', secrets.token_urlsafe(32))))
    response.headers['Cache-Control'] = 'private, no-store'
    return response
