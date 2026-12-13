"""Audited, session-scoped reopening grants. Writers serialize on the session row."""
import json
from datetime import datetime, timezone
from flask import abort, g, jsonify, request, session
from app import db, validate_csrf
from app import models as m


def access(record, kind, institution_id=0):
    return m.SessionFormAccess.query.filter_by(exam_session_id=record.id,kind=kind,institution_id=institution_id).populate_existing().first()


def opened(record, kind, institution_id=0):
    from app.routes import LOCAL_TZ
    if not record.session_date or datetime.now(LOCAL_TZ).date()<record.session_date:
        return False
    row=access(record,kind,institution_id)
    return bool(row and row.is_open)


def version(record, kind, institution_id=0):
    row=access(record,kind,institution_id)
    return str(row.revision if row else 0)


def snapshot(row):
    if not row:return None
    return {col.name:(getattr(row,col.name).isoformat() if isinstance(getattr(row,col.name),datetime) else getattr(row,col.name))
            for col in row.__table__.columns if col.name!='edit_history'}


def event(record,kind,institution_id,action,actor,**payload):
    db.session.add(m.SessionFormEvent(exam_session_id=record.id,kind=kind,institution_id=institution_id,
        action=action,actor=actor,payload=json.dumps(payload,ensure_ascii=False)))


def submitted(record,kind,institution_id,actor,before,after):
    row=access(record,kind,institution_id)
    if row and row.is_open:
        row.is_open=False
        row.revision+=1
    event(record,kind,institution_id,'resubmitted' if before else 'submitted',actor,before=before,after=after)


def targets(record):
    from app.exam_centre_feedback import external_enabled
    result=[('report',0,'End-of-session report')]
    if record.exam_session_organised_by!='Path Examinations':result.append(('feedback',0,'Institution feedback'))
    if external_enabled(record):
        result += [('external',item.id,'External feedback · '+item.name) for item in m.ExamFeedbackInstitution.query.filter_by(exam_session_id=record.id,active=True).order_by(m.ExamFeedbackInstitution.id)]
    return result


def controls(record):
    rows={(row.kind,row.institution_id):row for row in m.SessionFormAccess.query.filter_by(exam_session_id=record.id)}
    from app.routes import LOCAL_TZ
    can_open=bool(record.session_date and record.session_date<=datetime.now(LOCAL_TZ).date())
    return [dict(kind=kind,institution_id=ident,label=label,is_open=bool(rows.get((kind,ident)) and rows[(kind,ident)].is_open),
                 revision=rows[(kind,ident)].revision if (kind,ident) in rows else 0,can_open=can_open) for kind,ident,label in targets(record)]


def toggle(session_id):
    from app.routes import require_menu_edit
    from app.post_attendance import lock_session
    require_menu_edit('quality_control')
    if not validate_csrf():return jsonify(ok=False,error='Security token expired. Reload this page.'),400
    record=db.get_or_404(m.ExamSession,session_id)
    lock_session(record)
    kind=request.form.get('kind');ident=request.form.get('institution_id',type=int)
    if (kind,ident) not in {(k,i) for k,i,_ in targets(record)}:abort(404)
    row=access(record,kind,ident)
    if request.form.get('revision')!=str(row.revision if row else 0):return jsonify(ok=False,error='This switch changed. Reload the session details.'),409
    if request.form.get('is_open') not in {'0','1'}:abort(400)
    enabled=request.form['is_open']=='1'
    from app.routes import LOCAL_TZ
    if enabled and (not record.session_date or record.session_date>datetime.now(LOCAL_TZ).date()):
        return jsonify(ok=False,error='Forms can only be reopened from the exam date.'),400
    if row is None:
        row=m.SessionFormAccess(exam_session_id=record.id,kind=kind,institution_id=ident,revision=0)
        db.session.add(row)
    row.is_open=enabled;row.revision+=1
    user=getattr(g,'current_user',None)
    actor=user.full_name if user else session.get('user','Quality control')
    event(record,kind,ident,'reopened' if enabled else 'closed',actor,
          user_id=user.id if user else None,email=user.email if user else '',
          label=next(label for key,target,label in targets(record) if (key,target)==(kind,ident)))
    if kind=='report' and enabled:
        from app.routes import staff_shared_onsite_report
        report=m.StaffExamSessionReport.query.filter_by(exam_session_id=record.id).first()
        if report and staff_shared_onsite_report(record):
            draft=db.session.get(m.StaffSharedSessionReportDraft,record.id)
            if draft is None:
                draft=m.StaffSharedSessionReportDraft(exam_session_id=record.id)
                db.session.add(draft)
            values=browser_report_values(report)
            draft.values_json=json.dumps(values)
            draft.revision=(draft.revision or 0)+1
    db.session.commit()
    return jsonify(ok=True)


def browser_report_values(report):
    from app.session_report_edit import report_values
    values=report_values(report)
    radio={'component_completion','it_issues'}
    for key,value in list(values.items()):
        if isinstance(value,bool):values[key]=['1'] if value else []
        elif key in radio:
            values[key]=[str(value)] if value is not None else []
        elif key=='return_verification':values[key]=value
        elif isinstance(value,(list,dict)):values[key]=json.dumps(value)
        elif value is None:values[key]=''
        else:values[key]=str(value)
    if report.submission.exam_session.format=='Onsite':
        from app.routes import staff_shared_onsite_report,staff_submission_assignment
        from app.staff_return_materials import report_return_view
        record=report.submission.exam_session
        if staff_shared_onsite_report(record):
            from app.shared_report_roles import return_view
            info=return_view(record,report.submission.share)
            values['return_materials_verified']=['1']
            values['return_package_reviewed']=['1']
        else:
            assignment,_=staff_submission_assignment(record,report.submission.assignment_type,report.submission.assignment_id)
            info=report_return_view(record,assignment,report.submission.share)
        values['_return_instructions_version']=info['version'] if json.loads(report.return_instructions_context or '{}')==info['context'] else ''
    return values


def history(record):
    from app.routes import LOCAL_TZ
    labels={(kind,ident):label for kind,ident,label in targets(record)}
    result=[]
    for item in m.SessionFormEvent.query.filter_by(exam_session_id=record.id).order_by(m.SessionFormEvent.id.desc()):
        payload=json.loads(item.payload)
        before,after=payload.get('before') or {},payload.get('after') or {}
        excluded={'id','exam_session_id','submission_id','share_id','session_year','session_name','submitted_at','author_name','author_person_ref','institution_id','institution_name'}
        changes=[dict(label=key.replace('_',' ').capitalize(),before=before.get(key),after=value)
                 for key,value in after.items() if key not in excluded and (not before or before.get(key)!=value)]
        created=item.created_at.replace(tzinfo=timezone.utc) if item.created_at.tzinfo is None else item.created_at
        result.append(dict(label=payload.get('label') or labels.get((item.kind,item.institution_id),item.kind+' #'+str(item.institution_id)),
            action={'reopened':'Reopened','closed':'Closed manually','submitted':'Submitted','resubmitted':'Updated and closed'}.get(item.action,item.action),
            actor=item.actor,at=created.astimezone(LOCAL_TZ),changes=changes))
    return result
