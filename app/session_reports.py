"""Batch-loaded reports overview; answers and the Quality control editor load on demand."""
import json
import secrets
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy import extract
from sqlalchemy.orm import joinedload, load_only
from flask import abort, current_app, g, render_template, request, session, url_for
from app import db
from app import models as m
from app.exam_centre_feedback_text import QUESTIONS, OPEN_QUESTIONS
from app.staff_report_review import CRITERIA, assessment_criteria
from app.exam_centre_feedback import online_path_session


def decoded(value):
    try:
        result = json.loads(value or '[]')
        return result if isinstance(result, list) else []
    except (ValueError, TypeError):
        return []


def author(report):
    if report.author_name:
        return report.author_name
    ref = report.submission.share.person_ref
    model = m.PotentialEntry if ref.startswith('potential:') else m.AcademicStaff
    person = db.session.get(model, int(ref.split(':')[-1])) if ref.split(':')[-1].isdigit() else None
    return person.full_name if person else 'Staff member'


def author_names(reports):
    names = {report.id: report.author_name for report in reports if report.author_name}
    missing = [report for report in reports if not report.author_name]
    if not missing:
        return names
    refs = dict(db.session.query(m.StaffExamSessionSubmission.id, m.StaffExamSessionsShare.person_ref)
                .join(m.StaffExamSessionsShare).filter(m.StaffExamSessionSubmission.id.in_([report.submission_id for report in missing])).all())
    people = {}
    for prefix,model in [('',m.AcademicStaff),('potential:',m.PotentialEntry)]:
        ids = [int(ref.split(':')[-1]) for ref in refs.values() if ref.startswith('potential:') == bool(prefix) and ref.split(':')[-1].isdigit()]
        if ids:
            people.update({prefix+str(ident):name for ident,name in db.session.query(model.id,model.full_name).filter(model.id.in_(ids)).all()})
    names.update({report.id:people.get(refs.get(report.submission_id),'Staff member') for report in missing})
    return names


def score_average(total, count):
    return float((Decimal(str(total)) / count).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)) if count else None


def load_report_rows(year, format_name=None):
    from app.routes import LOCAL_TZ
    today = datetime.now(LOCAL_TZ).date()
    query = m.ExamSession.query.options(load_only(m.ExamSession.id,m.ExamSession.exam_session_name,m.ExamSession.session_date,m.ExamSession.format,m.ExamSession.exam_session_organised_by,m.ExamSession.external_feedback_enabled)).filter(
        extract('year',m.ExamSession.session_date)==year)
    if format_name:
        query = query.filter(m.ExamSession.format == format_name)
    records = query.order_by(m.ExamSession.session_date,m.ExamSession.exam_session_name,m.ExamSession.id).all()
    ids = [record.id for record in records]
    reports = m.StaffExamSessionReport.query.options(load_only(
        m.StaffExamSessionReport.id,m.StaffExamSessionReport.exam_session_id,m.StaffExamSessionReport.submission_id,
        m.StaffExamSessionReport.author_name,m.StaffExamSessionReport.author_person_ref,m.StaffExamSessionReport.submitted_at,
        m.StaffExamSessionReport.schedule_outcome,m.StaffExamSessionReport.facilities_outcome,m.StaffExamSessionReport.emergency_pack_outcome,
        m.StaffExamSessionReport.staff_assessments)).filter(m.StaffExamSessionReport.exam_session_id.in_(ids)).all() if ids else []
    feedbacks = m.ExamCentreFeedback.query.options(load_only(
        m.ExamCentreFeedback.id,m.ExamCentreFeedback.exam_session_id,m.ExamCentreFeedback.submitted_at,
        *[getattr(m.ExamCentreFeedback,key+'_score') for key,*_ in QUESTIONS]
    )).filter(m.ExamCentreFeedback.exam_session_id.in_(ids)).all() if ids else []
    external_feedbacks=m.ExternalInstitutionFeedback.query.options(load_only(m.ExternalInstitutionFeedback.id,m.ExternalInstitutionFeedback.exam_session_id,m.ExternalInstitutionFeedback.institution_id,m.ExternalInstitutionFeedback.institution_name,m.ExternalInstitutionFeedback.submitted_at,*[getattr(m.ExternalInstitutionFeedback,key+'_score') for key,*_ in QUESTIONS])).filter(m.ExternalInstitutionFeedback.exam_session_id.in_(ids)).all() if ids else []
    institutions=m.ExamFeedbackInstitution.query.filter(m.ExamFeedbackInstitution.exam_session_id.in_(ids),m.ExamFeedbackInstitution.active.is_(True)).all() if ids else []
    external_by_id={};institutions_by_id={}
    for item in external_feedbacks:external_by_id.setdefault(item.exam_session_id,[]).append(item)
    for item in institutions:institutions_by_id.setdefault(item.exam_session_id,[]).append(item)
    supervisors = m.ExamSessionSupervisorAssignment.query.options(joinedload(m.ExamSessionSupervisorAssignment.team_member),joinedload(m.ExamSessionSupervisorAssignment.potential_entry)).filter(m.ExamSessionSupervisorAssignment.exam_session_id.in_(ids)).all() if ids else []
    by_session = {}
    for assignment in supervisors:
        by_session.setdefault(assignment.exam_session_id,[]).append(assignment)
    report_by_id = {item.exam_session_id:item for item in reports}
    names = author_names(reports)
    feedback_by_id = {item.exam_session_id:item for item in feedbacks}
    rows=[]
    for record in records:
        report,feedback = report_by_id.get(record.id),feedback_by_id.get(record.id)
        original=feedback;external=external_by_id.get(record.id,[])
        all_feedbacks=([original] if original else [])+external
        feedback=all_feedbacks[0] if all_feedbacks else None
        required=institutions_by_id.get(record.id,[]) if record.external_feedback_enabled or record.exam_session_organised_by=='Path Examinations' else []
        original_required=record.exam_session_organised_by!='Path Examinations'
        required_count=len(required)+int(original_required)
        received_ids={item.institution_id for item in external}
        feedback_done=bool(required_count and (not original_required or original) and all(item.id in received_ids for item in required))
        received_count=int(bool(original_required and original))+sum(item.id in received_ids for item in required)
        assignments=by_session.get(record.id,[])
        applicable = bool(report) or record.format in {'Online', 'Online at exam centre', 'Onsite'}
        feedback_applicable = bool(required_count) or not online_path_session(record)
        past = record.session_date < today
        status = lambda saved, applies=True: 'Submitted' if saved else 'Not applicable' if not applies else 'Not submitted — exam date passed' if past else 'Pending'
        alerts=[]
        if not report and applicable and past: alerts.append('Supervisor report not submitted')
        if feedback_applicable and not feedback_done and past:
            alerts.append('External institution feedback not submitted' if online_path_session(record) else 'Institution feedback not submitted')
        reviews=decoded(report.staff_assessments) if report else []
        if report:
            if report.schedule_outcome != 'There were no delays': alerts.append(report.schedule_outcome)
            if record.format not in {'Online','Online at exam centre'} and report.facilities_outcome != 'Satisfactory': alerts.append('Facilities: '+report.facilities_outcome)
            if record.format not in {'Online','Online at exam centre'} and report.emergency_pack_outcome != 'No, it was not needed': alerts.append('Emergency pack opened')
            concerning={'Too risky','Too doubtful','Not helpful','Needed guidance','Made mistakes','Not worn','Could improve','Inappropriate','Mother tongue','Unsatisfactory','Limited'}
            flagged=sum(any(value in concerning for value in row.get('criteria',{}).values()) for row in reviews)
            if flagged: alerts.append(f'{flagged} staff assessment(s) need attention')
        scores=[dict(key=key,label=(getattr(item,'institution_name','Exam centre')+' · ' if len(all_feedbacks)>1 else '')+title,value=getattr(item,key+'_score')) for item in all_feedbacks for key,title,*_ in QUESTIONS] if all_feedbacks else []
        low=[score['label'] for score in scores if score['value']<=7]
        alerts += [label+': score ≤ 7' for label in low]
        people=[]
        for assignment in assignments:
            person=assignment.team_member or assignment.potential_entry
            if (not assignment.is_remote or record.format in {'Onsite','Online at exam centre'}) and person and person.full_name not in people: people.append(person.full_name)
        rows.append(dict(session=record,report=report,feedback=feedback,report_status=status(report,applicable),feedback_status='Submitted' if feedback_done else f'{received_count}/{required_count} submitted' if received_count else status(False, feedback_applicable),feedback_complete=feedback_done,
            report_applicable=applicable,feedback_applicable=feedback_applicable,report_author=names[report.id] if report else '',supervisors=people,reviews_count=len(reviews),
            scores=scores,feedback_count=len(all_feedbacks),average=score_average(sum(score['value'] for score in scores), len(scores)),
            alerts=alerts,complete=bool((feedback_done or not feedback_applicable) and (report or not applicable))))
    return rows


def summarise_scores(rows):
    """Weight each submitted rating equally, without averaging rounded session means."""
    criteria = {key:dict(key=key, label=label, total=0, count=0) for key,label,*_ in QUESTIONS}
    sessions = responses = 0
    for row in rows:
        valid = False
        for score in row['scores']:
            value = score['value']
            if score['key'] not in criteria or not isinstance(value, (int, float)) or not 1 <= value <= 10:
                continue
            group = criteria[score['key']]
            group['total'] += value
            group['count'] += 1
            valid = True
        if valid:
            sessions += 1
            responses += row['feedback_count']
    scores = [dict(group, average=score_average(group['total'], group['count'])) for group in criteria.values()]
    return dict(average=score_average(sum(item['total'] for item in scores), sum(item['count'] for item in scores)),
                sessions=sessions, responses=responses, scores=scores)


def render_index(year, years, selected_format='Onsite'):
    from app.quality_control import FORMATS, format_navigation
    rows=load_report_rows(year, selected_format)
    urls={key:url_for('quality_control.index',session_year=year,tab=key,format=selected_format) for key in ('readiness','timing','reports')}
    response=current_app.make_response(render_template('session_reports.html',csrf_token=session.setdefault('csrf_token', secrets.token_urlsafe(32)),rows=rows,score_summary=summarise_scores(rows),years=years,selected_year=year,formats=FORMATS,urls=urls,selected_format=selected_format,show_feedback=True, format_tabs=format_navigation(selected_format, year, 'reports')))
    response.headers['Cache-Control']='private, no-store'
    return response


def render_detail(session_id):
    from app.routes import require_menu_view
    require_menu_view('quality_control')
    record=db.session.get(m.ExamSession,session_id)
    if not record: abort(404)
    reports=m.StaffExamSessionReport.query.join(m.StaffExamSessionSubmission).filter(m.StaffExamSessionSubmission.exam_session_id==record.id).order_by(m.StaffExamSessionReport.id).all()
    report_views=[]
    for report in reports:
        file_ids=decoded(report.marketing_media)
        files=m.StaffSessionReportMedia.query.filter(m.StaffSessionReportMedia.file_id.in_(file_ids)).all() if file_ids else []
        reviews = decoded(report.staff_assessments)
        criteria = assessment_criteria(record) if any('exam_environment' in row.get('criteria', {}) for row in reviews) else CRITERIA
        report_views.append(dict(return_context=json.loads(report.return_instructions_context or '{}'), edits=json.loads(report.edit_history or '[]'), considerations=json.loads(report.important_considerations or "{}"), module_comments=json.loads(report.module_comments) if report.module_comments else {}, it_absences=decoded(report.it_absences), component_absences=decoded(report.component_absences), criteria=criteria, record=report,author=author(report),reviews=reviews,return_steps=decoded(report.return_verification),files=files,historical=report.exam_session_id is None))
    feedback=m.ExamCentreFeedback.query.filter_by(exam_session_id=record.id).first()
    external=m.ExternalInstitutionFeedback.query.filter_by(exam_session_id=record.id).order_by(m.ExternalInstitutionFeedback.id).all()
    from app.exam_centre_feedback import feedback_requirements
    requirements=feedback_requirements(record)
    feedback_not_required=online_path_session(record) and not requirements
    views={item['title']:dict(title=item['title'],feedback=None) for item in requirements}
    if feedback:views['Exam centre feedback']=dict(title='Exam centre feedback',feedback=feedback)
    for item in external:views['External feedback - '+item.institution_name]=dict(title='External feedback - '+item.institution_name,feedback=item)
    feedback_views=list(views.values())
    from app.session_form_access import controls, history
    from app.routes import user_can_edit
    events=history(record)
    response=current_app.make_response(render_template('_session_reports_detail.html',form_controls=controls(record),form_events=events,can_reopen=user_can_edit('quality_control'),session_record=record,reports=report_views,feedback=feedback,feedback_views=feedback_views,feedback_not_required=feedback_not_required,criteria=CRITERIA,questions=QUESTIONS,open_questions=OPEN_QUESTIONS))
    response.headers['Cache-Control']='private, no-store'
    return response
