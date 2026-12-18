"""Evidence-led staff feedback. Original evidence never enters the public report schema."""
import hashlib
import json
import secrets
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from io import BytesIO

from flask import abort, g, redirect, render_template, request, send_file, session, url_for
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload
from sqlalchemy.orm.exc import StaleDataError

from app import db, validate_csrf, models as m

ENGINE_VERSION = 'staff-monitoring-3-senior-register'
RATINGS = {
    'strong': dict(label='Strong performance', color='#18755B'),
    'meets': dict(label='Meets expectations', color='#236A99'),
    'improvement': dict(label='Improvement required', color='#9A610C'),
    'significant': dict(label='Significant improvement required', color='#B33C4C'),
    'insufficient': dict(label='Insufficient evidence', color='#667787'),
}
DIMENSIONS = {
    'arrival': 'Preparation and punctuality', 'attitude': 'Initiative and collaboration',
    'responsibilities': 'Procedural accuracy and independence', 'staff_id': 'Staff identification',
    'dress_code': 'Professional presentation', 'language': 'English-language delivery',
    'exam_environment': 'Examination environment', 'it_skills': 'Technical readiness',
    'overall': 'Overall session execution', 'materials': 'Exam materials and return procedures',
    'institution': 'Institutional experience attributable to the staff member',
}
# Recorded options, not numerical averages. Unrecognised values are never scored.
VALUES = {
    'Early enough': (0, 'Preparation allowed an appropriate margin before the session.'),
    'Too risky': (1, 'Arrival left an insufficient preparation margin and created an avoidable delivery risk.'),
    'Truly proactive': (0, 'A proactive approach supported the team and the delivery of the session.'),
    'Satisfactory': (0, 'Performance met the expected standard in the recorded assessment.'),
    'Too doubtful': (1, 'Greater confidence and clearer decision-making are needed to fulfil the role effectively.'),
    'Not helpful': (2, 'The level of practical support fell materially short of what the team required.'),
    'Fully understood': (0, 'Role responsibilities were understood and carried out independently.'),
    'Needed guidance': (1, 'Additional guidance was needed; greater procedural independence should be a development priority.'),
    'Made mistakes': (2, 'Execution errors were recorded. Procedural accuracy requires substantial improvement before future assignments.'),
    'Worn': (0, 'Staff identification was used as required.'),
    'Not worn': (1, 'Required staff identification was not used; consistent compliance is expected.'),
    'Appropriate': (0, 'The recorded standard was appropriate for examination delivery.'),
    'Could improve': (1, 'Professional presentation should be brought fully into line with the expected standard.'),
    'Inappropriate': (2, 'The recorded standard was unsuitable for the examination setting and requires substantial improvement.'),
    'English': (0, 'English was used in accordance with the expected delivery standard.'),
    'Mother tongue': (1, 'The expected use of English was not maintained consistently.'),
    'Limited': (1, 'Limited technical confidence affected readiness; further practice with examination systems is needed.'),
    'Adequate': (0, 'Technical skills were adequate for the recorded assignment.'),
    'Proficient': (0, 'Technical proficiency supported effective examination delivery.'),
    'Remarkable': (0, 'The individual session assessment identified performance above the expected standard.'),
    'Unsatisfactory': (2, 'The individual session assessment fell below the required standard; substantial improvement is necessary.'),
}
ACTIONS = {
    'arrival': ('Build a dependable preparation routine', 'Plan arrival with sufficient contingency and complete setup before candidates arrive.', 'Arrive with the agreed preparation margin and be ready before the next session begins.'),
    'attitude': ('Contribute confidently to the team', 'Anticipate practical needs, communicate clearly and offer timely support within your role.', 'Demonstrate reliable initiative and constructive collaboration in the next observed session.'),
    'responsibilities': ('Improve procedural accuracy', 'Revisit the role procedures and rehearse the steps that required guidance or led to errors.', 'Complete the next observed assignment accurately, with the expected level of independence.'),
    'staff_id': ('Meet identification requirements', 'Include the staff ID in your preparation checklist and wear it as required.', 'Use the required identification throughout the next assignment.'),
    'dress_code': ('Align presentation with examination standards', 'Review the dress requirements before accepting the next assignment.', 'Meet the presentation standard at the next session.'),
    'language': ('Maintain English-language delivery', 'Practise the required instructions and use English consistently during examination delivery.', 'Deliver the next observed session using the expected language standard.'),
    'exam_environment': ('Prepare a suitable examination environment', 'Check the working environment against the session requirements before delivery.', 'Ensure the next examination environment meets the required standard.'),
    'it_skills': ('Strengthen technical readiness', 'Practise the required platform and escalation procedures before the next session.', 'Operate the required tools confidently and follow the agreed escalation procedure.'),
    'overall': ('Restore a dependable delivery standard', 'Review the specific assessment findings with the coordinating team and agree the preparation needed.', 'Meet the expected standard in the next observed session.'),
    'materials': ('Prevent recurrence of materials discrepancies', 'Revisit checking, reconciliation, packing and labelling procedures relevant to the recorded findings.', 'Apply the required checks accurately in future sessions. The internal team manages existing discrepancies.'),
    'institution': ('Strengthen the institutional experience', 'Review the individually attributable feedback and agree a specific change in delivery.', 'Demonstrate the agreed improvement at the next session.'),
}


def decoded(value, default):
    try:
        result = json.loads(value or '')
        return result if isinstance(result, type(default)) else default
    except (TypeError, ValueError):
        return default


def signature(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def period_arg(default=None):
    raw = request.args.get('period', str(default or datetime.now().year))
    if raw == 'all':
        return 0
    if not raw.isdigit() or not 1900 <= int(raw) <= 2200:
        abort(400, 'Select a valid monitoring period.')
    return int(raw)


def period_label(period):
    return str(period) if period else 'Complete history'


def period_value(period):
    return str(period) if period else 'all'


def require_view():
    from app.routes import require_menu_view
    require_menu_view('quality_control')


def load_evidence(period, member_id=None, today=None):
    """Fixed query batches, no per-member queries and no external calls."""
    from app.routes import LOCAL_TZ
    today = today or datetime.now(LOCAL_TZ).date()
    people = m.AcademicStaff.query.filter_by(status='Active')
    if member_id is not None:
        people = people.filter_by(id=member_id)
    people = [p for p in people.order_by(m.AcademicStaff.full_name, m.AcademicStaff.id)
              if set(p.roles_list()) & {'RSG', 'RSG!', 'Examiner', 'Supervisor'}]
    query = m.ExamSession.query.filter(m.ExamSession.session_date <= today,
                                     m.ExamSession.format.in_(['Onsite', 'Online', 'Online at exam centre']))
    if period:
        query = query.filter(m.ExamSession.session_date >= date(period, 1, 1),
                             m.ExamSession.session_date < date(period + 1, 1, 1))
    records = {r.id: r for r in query.all()}
    ids = list(records)
    people_ids = [p.id for p in people]
    participations = defaultdict(dict)
    for model, role in [(m.ExamSessionExaminerAssignment, 'Examiner'), (m.ExamSessionSupervisorAssignment, 'Supervisor')]:
        assignments = model.query.filter(model.exam_session_id.in_(ids), model.team_member_id.in_(people_ids),
                                         model.participation_status == 'Confirmed').all() if ids and people_ids else []
        for assignment in assignments:
            actual_role = 'Remote supervisor' if role == 'Supervisor' and assignment.is_remote else role
            # A session is counted once per person, including malformed legacy duplicate assignments.
            participations[assignment.team_member_id][assignment.exam_session_id] = actual_role
    report_query = (m.StaffExamSessionReport.query.options(joinedload(m.StaffExamSessionReport.submission))
                    .join(m.StaffExamSessionSubmission).filter(m.StaffExamSessionSubmission.exam_session_id.in_(ids)))
    reports = defaultdict(list)
    if ids:
        for report in report_query.order_by(m.StaffExamSessionReport.id).all():
            reports[report.submission.exam_session_id].append(report)
    # Prefer the current canonical report. Legacy records are used only when no canonical report exists.
    reports = {sid: ([next(r for r in reversed(items) if r.exam_session_id == sid)]
                     if any(r.exam_session_id == sid for r in items) else [items[-1]]) for sid, items in reports.items()}
    discrepancies = defaultdict(list)
    if ids:
        for item, review in (db.session.query(m.ReturnPackageDiscrepancy, m.ReturnPackageReview)
                .join(m.ReturnPackageReview, m.ReturnPackageReview.id == m.ReturnPackageDiscrepancy.review_id)
                .filter(m.ReturnPackageReview.exam_session_id.in_(ids), m.ReturnPackageDiscrepancy.deleted.is_(False))):
            discrepancies[review.exam_session_id].append((item, review))
    feedbacks = defaultdict(list)
    for model in (m.ExamCentreFeedback, m.ExternalInstitutionFeedback):
        for feedback in model.query.filter(model.exam_session_id.in_(ids)).all() if ids else []:
            feedbacks[feedback.exam_session_id].append(feedback)
    saved = {r.member_id: r for r in m.StaffMonitoringReview.query.filter(
        m.StaffMonitoringReview.member_id.in_(people_ids), m.StaffMonitoringReview.period == period)} if people_ids else {}
    result = []
    for person in people:
        evidence, sessions, private_names = [], [], set()
        for sid, role in sorted(participations[person.id].items(), key=lambda pair: (records[pair[0]].session_date, pair[0])):
            record = records[sid]
            session_data = dict(id=sid, name=record.exam_session_name, date=record.session_date.isoformat(),
                                format=record.format, role=role)
            sessions.append(session_data)
            base = dict(session_id=sid, session_name=record.exam_session_name, date=record.session_date.isoformat(), format=record.format)
            for report in reports.get(sid, []):
                if report.author_name and report.author_name != person.full_name:
                    private_names.add(report.author_name)
                for assessment in decoded(report.staff_assessments, []):
                    if str(assessment.get('person_ref')) not in {str(person.id), f'member:{person.id}'}:
                        continue
                    evidence.append(dict(key=f'report:{report.id}:{person.id}', kind='assessment', title='Individual staff assessment',
                        criteria=assessment.get('criteria', {}), raw_notes=assessment.get('notes', ''),
                        raw_comments=assessment.get('comments', {}), **base))
                comments = '\n'.join(filter(None, [report.optional_comments, report.reasons, report.facilities_comments,
                             *[str(value) for value in decoded(report.module_comments, {}).values()]]))
                if comments:
                    evidence.append(dict(key=f'context:{report.id}', kind='report_context', title='Session report context',
                                         raw_notes=comments, **base))
            if record.format == 'Onsite':
                for item, review in discrepancies.get(sid, []):
                    if f'member:{person.id}' not in decoded(item.staff_json, []):
                        continue
                    from app.package_review import POINTS, LABELS
                    evidence.append(dict(key=f'discrepancy:{item.id}', kind='discrepancy', title='Linked return-package discrepancy',
                        step=item.step_no, step_label=dict((n, label) for n, _, label in POINTS).get(item.step_no, 'Return procedures'),
                        module=LABELS.get(review.module_group, review.module_group), raw_notes=item.description,
                        raw_comments={'Internal notes': item.notes}, status=item.status, sinapsis_changes=item.sinapsis_changes, **base))
            for feedback in feedbacks.get(sid, []):
                from app.exam_centre_feedback_text import QUESTIONS, OPEN_QUESTIONS
                evidence.append(dict(key=f'feedback:{feedback.__tablename__}:{feedback.id}', kind='institution_context',
                    title='Institution feedback · ' + getattr(feedback, 'institution_name', record.exam_session_name),
                    institution_name=getattr(feedback, 'institution_name', ''),
                    scores={title: getattr(feedback, key + '_score') for key, title, *_ in QUESTIONS},
                    raw_comments={title: getattr(feedback, key + '_comment') for key, title, *_ in QUESTIONS},
                    raw_notes='\n'.join(f'{title}: {getattr(feedback, key)}' for key, title, *_ in OPEN_QUESTIONS), **base))
        evidence.sort(key=lambda e: (e['date'], e['key']))
        source_signature = signature([ENGINE_VERSION, period, person.full_name, person.roles, bool(person.seniority), sessions, evidence, sorted(private_names)])
        generated = analyse(person, sessions, evidence, period)
        review = saved.get(person.id)
        result.append(dict(member=person, sessions=sessions, evidence=evidence, private_names=sorted(private_names), generated=generated,
            source_signature=source_signature, review=review, stale=bool(review and review.source_signature != source_signature)))
    return result


def analyse(person, sessions, evidence, period):
    observations = defaultdict(list)
    assessed_sessions, reports = set(), set()
    for source in evidence:
        if source['kind'] == 'assessment':
            known = False
            for key, value in source['criteria'].items():
                if key not in DIMENSIONS or value not in VALUES:
                    continue
                severity, text = VALUES[value]
                observations[key].append(dict(severity=severity, value=value, text=text, source=source))
                known = True
            if known:
                assessed_sessions.add(source['session_id']); reports.add(source['key'])
        elif source['kind'] == 'discrepancy':
            procedure = {1:'checking absence records',2:'storing absence records',3:'reconciling exam order and attendance',
                         4:'verifying candidate attendance lists',5:'counting and repacking submitted exams',
                         6:'reconciling submitted-exam totals',7:'sealing and labelling the return package'}.get(source['step'], 'return-materials checks')
            text = ('A discrepancy linked to your work was recorded while ' + procedure +
                    ' (' + source['module'] + '). Greater checking accuracy is required to prevent recurrence. '
                    'The internal team manages correction of the existing discrepancy.')
            observations['materials'].append(dict(severity=1, value='Linked discrepancy', text=text, source=source))
    dimensions, strengths, priorities, plans = [], [], [], []
    critical = False
    repeated = False
    formats = {s['format'] for s in sessions}
    applicable = set(DIMENSIONS)
    if formats and 'Onsite' not in formats:
        applicable -= {'materials', 'staff_id', 'language'}
    if formats <= {'Onsite'}:
        applicable -= {'exam_environment', 'it_skills'}
    for key, label in DIMENSIONS.items():
        if key not in applicable:
            continue
        items = observations[key]
        negatives = [item for item in items if item['severity']]
        negative_sessions = {item['source']['session_id'] for item in negatives}
        severity = max([item['severity'] for item in items] or [0])
        rating = 'insufficient' if not items else 'significant' if severity == 2 or len(negative_sessions) >= 2 else 'improvement' if negatives else 'meets'
        if key == 'overall' and items and all(item['value'] == 'Remarkable' for item in items):
            rating = 'strong'
        critical |= severity == 2
        repeated |= len(negative_sessions) >= 2
        if not items:
            conclusion = 'No attributable individual evidence is available for this dimension in the selected period. No positive or negative conclusion has been inferred.'
        elif negatives:
            count = len(negative_sessions)
            conclusion = f'An improvement need was documented in {count} session' + ('s.' if count != 1 else '.')
            if count >= 2:
                conclusion += ' Recurrence indicates a pattern that requires a deliberate change in preparation or execution.'
            conclusion += ' ' + max(negatives, key=lambda item: item['severity'])['text']
            priority = label + ': ' + ACTIONS[key][1]
            priorities.append(priority)
            focus, action, success = ACTIONS[key]
            plans.append(dict(focus=focus, action=action, success=success))
        else:
            count = len({i['source']['session_id'] for i in items})
            conclusion = f'The recorded evidence met the expected standard in {count} assessed session' + ('s. ' if count != 1 else '. ') + items[-1]['text']
            if key != 'overall':
                strengths.append(label + ': ' + items[-1]['text'])
        examples = [dict(source_key=item['source']['key'], session_id=item['source']['session_id'],
                         name=item['source']['session_name'], date=item['source']['date'],
                         format=item['source']['format'], detail=item['text']) for item in items]
        dimensions.append(dict(key=key, label=label, rating=rating, conclusion=conclusion, examples=examples))
    if critical or repeated:
        rating = 'significant'
    elif priorities:
        rating = 'improvement'
    elif assessed_sessions:
        overall = observations['overall']
        rating = 'strong' if len(assessed_sessions) >= 2 and overall and all(i['value'] == 'Remarkable' for i in overall) else 'meets'
    else:
        rating = 'insufficient'
    summaries = {
        'strong': 'The recorded individual assessments show a strong contribution to examination delivery. Maintain these standards while continuing to build consistency across assignments.',
        'meets': 'The available individual assessments meet the expected standard. Continue to consolidate the documented strengths and apply the same level of preparation to future assignments.',
        'improvement': 'The available evidence identifies specific areas where performance needs to improve. Addressing these findings should be a clear priority in preparation for future examination sessions.',
        'significant': 'The recorded evidence identifies a serious shortfall or recurring weaknesses in examination delivery. Substantial improvement is needed. The priorities below should guide preparation and follow-up before future assignments.',
        'insufficient': 'There is not enough attributable individual evidence to reach an overall performance conclusion. Session participation alone does not establish either strong or weak performance.',
    }
    totals = Counter((s['role'], s['format']) for s in sessions)
    linked = [e for e in evidence if e['kind'] == 'discrepancy']
    report = dict(rating=rating, overview=summaries[rating], strengths=strengths, priorities=priorities,
        dimensions=dimensions, development_plan=plans, findings=[], senior_staff=bool(person.seniority),
        scope_note=('This assessment reflects recorded individual criteria and explicitly linked return-package discrepancies. '
                    'Institutional and session-wide comments require individual attribution during moderation. '
                    'Missing assessments and the absence of discrepancies are not evidence of strong performance.'),
        participation=[dict(role=role, format=fmt, count=count) for (role, fmt), count in sorted(totals.items())],
        sessions=sessions, period=period_label(period),
        coverage=dict(total_sessions=len(sessions), assessed_sessions=len(assessed_sessions),
                      assessment_records=len(reports), discrepancies=len(linked),
                      institutional_feedback=len([e for e in evidence if e['kind'] == 'institution_context'])))
    from app.staff_monitoring_brief import make_brief
    report['pdf_brief'] = make_brief(report)
    return report


def member_data(member_id, period):
    data = load_evidence(period, member_id)
    if not data:
        abort(404)
    return data[0]


def render_index(year, years):
    require_view()
    period = period_arg(year)
    rows = load_evidence(period)
    q = request.args.get('q', '').strip().casefold()
    status = request.args.get('rating', '')
    if status and status not in RATINGS:
        abort(400)
    for row in rows:
        row['current'] = decoded(row['review'].content_json, {}) if row['review'] else row['generated']
    counts = Counter(row['current']['rating'] for row in rows)
    total = len(rows)
    rows = [row for row in rows if (not q or q in row['member'].full_name.casefold()) and
            (not status or row['current']['rating'] == status)]
    return render_template('staff_monitoring.html', rows=rows, total=total, counts=counts, ratings=RATINGS,
        selected_year=year, years=years, period=period_value(period), period_label=period_label(period), tab='staff_monitoring'), 200, {'Cache-Control': 'private, no-store'}


def field(name, limit=12000, required=False):
    text = request.form.get(name, '').strip()
    if len(text) > limit or (required and not text):
        raise ValueError(f'Complete {name.replace("_", " ")} using no more than {limit:,} characters.')
    return text


def lines(name):
    return [value.strip() for value in field(name).splitlines() if value.strip()]


def submitted_content(data, base):
    content = json.loads(json.dumps(base))
    rating = field('rating', 30, True)
    if rating not in RATINGS:
        raise ValueError('Select a valid overall assessment.')
    content.update(rating=rating, overview=field('overview', required=True), strengths=lines('strengths'),
                   priorities=lines('priorities'), scope_note=field('scope_note', required=True))
    for dimension in content['dimensions']:
        key = dimension['key']
        value = field('rating_' + key, 30, True)
        if value not in RATINGS:
            raise ValueError('Select a valid dimension assessment.')
        dimension.update(rating=value, conclusion=field('conclusion_' + key, required=True))
    content['development_plan'] = []
    for index in range(len(DIMENSIONS)):
        focus, action, success = (field(f'plan_{key}_{index}', 5000) for key in ('focus', 'action', 'success'))
        if any((focus, action, success)):
            if not all((focus, action, success)):
                raise ValueError('Complete the focus, action and success measure for each development priority.')
            content['development_plan'].append(dict(focus=focus, action=action, success=success))
    content['findings'] = []
    for source in data['evidence']:
        text = field('finding_' + source['key'], 5000)
        if not text:
            continue
        dimension = field('dimension_' + source['key'], 40, True)
        if dimension not in DIMENSIONS:
            raise ValueError('Select a dimension for the attributable observation.')
        content['findings'].append(dict(source_key=source['key'], dimension=dimension, text=text,
            name=source['session_name'], date=source['date'], format=source['format']))
    from app.staff_monitoring_brief import validate_brief
    brief = dict(overview=field('pdf_overview', 550, True), strengths=lines('pdf_strengths'),
                 priorities=lines('pdf_priorities'), development_plan=[],
                 senior_context=field('pdf_senior_context', 500, True) if data['member'].seniority else '')
    for index in range(3):
        focus = field(f'pdf_plan_focus_{index}', 70)
        action = field(f'pdf_plan_action_{index}', 210)
        success = field(f'pdf_plan_success_{index}', 150)
        if any((focus, action, success)):
            brief['development_plan'].append(dict(focus=focus, action=action, success=success))
    validate_brief(brief, data)
    content['pdf_brief'] = brief
    return content


def detail(member_id):
    require_view()
    from app.routes import user_can_edit, require_menu_edit
    period = period_arg()
    data = member_data(member_id, period)
    review = data['review']
    saved = decoded(review.content_json, {}) if review else None
    mode = request.args.get('mode', 'moderated' if review else 'automatic')
    if mode not in {'automatic', 'moderated', 'edit', 'refresh', 'evidence'}:
        abort(400)
    if request.method == 'POST':
        require_menu_edit('quality_control')
        if not validate_csrf():
            return 'Security token expired. Reload the report before saving.', 400
        try:
            if request.form.get('revision') != str(review.revision if review else 0):
                return 'This moderated report changed. Reload before saving; your submission has not overwritten it.', 409
            if request.form.get('source_signature') != data['source_signature']:
                return 'The source evidence changed. Reload and review the latest automatic analysis before saving.', 409
            fresh = request.form.get('base') == 'automatic' or not saved
            base = data['generated'] if fresh else saved
            if data['stale'] and not fresh:
                return 'New evidence is available. Start from the latest analysis and review your saved version before saving.', 409
            content = submitted_content(data, base)
            notes = field('internal_notes')
            actor = getattr(g, 'current_user', None)
            actor_name = actor.full_name if actor else session.get('user', 'Quality control')
            if not review:
                review = m.StaffMonitoringReview(member_id=member_id, period=period)
                db.session.add(review)
            review.content_json = json.dumps(content, ensure_ascii=False)
            review.internal_notes = notes
            review.source_signature = data['source_signature']
            review.updated_by = actor_name
            review.updated_at = datetime.now(timezone.utc)
            db.session.flush()
            db.session.add(m.StaffMonitoringHistory(review_id=review.id, revision=review.revision,
                content_json=review.content_json, internal_notes=notes, source_signature=review.source_signature, actor=actor_name))
            db.session.commit()
            return redirect(url_for('quality_control.staff_monitoring_detail', member_id=member_id, period=period_value(period), saved='1'))
        except ValueError as error:
            db.session.rollback()
            return str(error), 400
        except (IntegrityError, StaleDataError):
            db.session.rollback()
            return 'This report changed while saving. Reload before trying again.', 409
    from app.staff_monitoring_brief import make_brief
    if saved and 'pdf_brief' not in saved:
        saved['pdf_brief'] = make_brief(saved)
    editable = user_can_edit('quality_control')
    if mode in {'edit', 'refresh'} and not editable:
        abort(403)
    content = data['generated'] if mode in {'automatic', 'refresh'} or not saved else saved
    history = m.StaffMonitoringHistory.query.filter_by(review_id=review.id).order_by(m.StaffMonitoringHistory.id.desc()).all() if review else []
    findings = {finding['source_key']: finding for finding in (saved or content).get('findings', [])}
    history = [dict(event=event, content=decoded(event.content_json, {})) for event in history]
    return render_template('staff_monitoring_detail.html', data=data, report=content, saved_report=saved,
        ratings=RATINGS, dimensions=DIMENSIONS, mode=mode, can_edit=editable, history=history,
        period=period_value(period), selected_year=period or datetime.now().year, findings=findings,
        plan_slots=range(len(DIMENSIONS)), tab='staff_monitoring',
        csrf_token=session.setdefault('csrf_token', secrets.token_urlsafe(32))), 200, {'Cache-Control': 'private, no-store'}


def download(member_id):
    require_view()
    period = period_arg()
    data = member_data(member_id, period)
    if not data['review']:
        abort(409, 'Save a moderated report before downloading the PDF.')
    if data['stale']:
        abort(409, 'Source evidence changed. Review and save the updated report before downloading.')
    from app.staff_monitoring_pdf import build_pdf
    content = decoded(data['review'].content_json, {})
    from app.staff_monitoring_brief import validate_brief
    from app.staff_monitoring_photo import profile_photo
    if not content.get('pdf_brief'):
        abort(409, 'Review and save the PDF brief before downloading.')
    try:
        validate_brief(content['pdf_brief'], data)
        member = data['member']
        output = build_pdf(member.full_name, content, data['review'].updated_at,
                           profile=dict(roles=member.roles_list(), city=member.city or '', seniority=bool(member.seniority)),
                           photo=profile_photo(member.profile_picture))
    except ValueError as error:
        return str(error), 400
    from werkzeug.utils import secure_filename
    name = secure_filename(data['member'].full_name) or f'staff-{member_id}'
    response = send_file(BytesIO(output), mimetype='application/pdf', as_attachment=True,
                         download_name=f'Path-Staff-Feedback-{name}-{period_value(period)}.pdf', max_age=0)
    response.headers['Cache-Control'] = 'private, no-store'
    return response
