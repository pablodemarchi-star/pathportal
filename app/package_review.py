"""Sequential physical return checks, independently scoped to each module column."""
import hashlib
import json
import secrets
import uuid
from flask import Blueprint, current_app, has_request_context, jsonify, request, session
from sqlalchemy import event, inspect, select
from sqlalchemy.orm import Session
from app import db
from app import login_required, validate_csrf, models as m

bp=Blueprint('package_review',__name__)
LABELS={'rw':'Reading and writing','ls':'Listening and speaking'}
POINTS=[(1,'A','Verify Absent exams'),(2,'A','Store Absent exams'),(3,'B','Verify exam order and attendance'),
        (4,'B','Verify candidate list attendance'),(5,'B','Count and repack Submitted exams'),
        (6,'C','Verify the total number of Submitted exams'),(7,'C','Seal and label the return package')]
RESET_REASON='Review reset because the absence files in Attendance changed. Review this point and the following points again. Discrepancies and history have been kept.'
TOTAL_REASON='Review reset from point 5 because the total number of Submitted exams changed. Recount, reconcile and seal the package again. Discrepancies and history have been kept.'


def module_group(module):
    return 'rw' if module=='Reading and writing' else 'ls' if module in {'Listening and speaking','Speaking'} else None


def groups(record):
    from app.post_attendance import modules
    active=modules(record)
    return {key:[module for module in active if module_group(module)==key] for key in LABELS if any(module_group(module)==key for module in active)}


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,default=str).encode()).hexdigest()


def total(record,key,values=None):
    active=groups(record).get(key,[])
    if values is None:values=dict(db.session.execute(select(m.ReturnSubmittedExam.module,m.ReturnSubmittedExam.candidates).where(m.ReturnSubmittedExam.exam_session_id==record.id)).all())
    return sum(values[module] for module in active) if active and all(values.get(module) and values[module]>=1 for module in active) else None


def source(record,key):
    active=groups(record).get(key,[])
    attendance=db.session.get(m.PostAttendance,record.id)
    institutions={item.id:item for item in m.AttendanceInstitution.query.filter_by(exam_session_id=record.id).all()}
    rows=m.AttendanceModule.query.filter(m.AttendanceModule.institution_id.in_(institutions),m.AttendanceModule.module.in_(active),m.AttendanceModule.document_id.isnot(None)).order_by(m.AttendanceModule.institution_id,m.AttendanceModule.module).all() if institutions else []
    files=[];snap=[]
    for row in rows:
        document=row.document
        if document:
            files.append(dict(name=document.filename,institution=institutions[row.institution_id].name,module=row.module,url=f'https://drive.google.com/file/d/{document.file_id}/view'))
            snap.append([row.institution_id,row.module,row.document_id,document.filename])
    # Justification candidates and their decisions never alter the original absence lists.
    return dict(signature=digest([active,snap]),ready=bool(attendance and attendance.verified and attendance.submission_status=='completed'),files=files,
        no_absents=bool(attendance and attendance.verified and attendance.submission_status=='completed' and not files),total=total(record,key))


def point_signature(evidence,number):
    return evidence['signature'] if number<5 else digest([evidence['signature'],evidence['total']])
def staff_options(record):
    options={}
    for model,role in [(m.ExamSessionSupervisorAssignment,'Supervisor'),(m.ExamSessionExaminerAssignment,'Examiner'),(m.ExamSessionInternAssignment,'Intern')]:
        for assignment in model.query.filter_by(exam_session_id=record.id).all():
            member=assignment.team_member or assignment.potential_entry
            if member is None:continue
            key=f'member:{assignment.team_member_id}' if assignment.team_member_id else f'potential:{assignment.potential_entry_id}'
            if key not in options:options[key]=dict(id=key,name=member.full_name,roles=[])
            options[key]['roles'].append('Remote supervisor' if role=='Supervisor' and assignment.is_remote else role)
    return sorted(options.values(),key=lambda item:item['name'].casefold())


def discrepancy_data(item):
    return dict(id=item.id,description=item.description,sinapsis_changes=item.sinapsis_changes,staff=json.loads(item.staff_json or '[]'),notes=item.notes,status=item.status,deleted=item.deleted)



def clear_additions(session_id,key=None):
    query=m.DigitalisationAddition.query.filter_by(exam_session_id=session_id)
    if key:query=query.filter_by(module_group=key)
    for item in query.all():db.session.delete(item)


def addition_data(record,key,points):
    membership=db.session.get(m.DigitalisationBundleSession,record.id)
    bundle=db.session.get(m.DigitalisationBundle,membership.bundle_id) if membership else None
    if bundle and bundle.deleted:bundle=None
    saved=m.ReturnPackageReview.query.filter_by(exam_session_id=record.id,module_group=key).first()
    signatures=[(point.step_no,point.status,point.source_signature,point.reset_required) for point in m.ReturnPackageReviewPoint.query.filter_by(review_id=saved.id).order_by(m.ReturnPackageReviewPoint.step_no).all()] if saved else []
    signature=digest(signatures)
    addition=db.session.get(m.DigitalisationAddition,(record.id,key))
    ready=len(points)==7 and all(point['status']=='Checked' for point in points)
    from app.shipped_packages import files_data
    package_files=files_data(record,key)
    added=bool(ready and package_files and bundle and addition and addition.bundle_id==bundle.id and addition.signature==signature)
    from app.digitalisation_bundles import code
    return dict(bundle_id=bundle.id if bundle else None,bundle_code=code(bundle) if bundle else '',added=added,signature=signature,
        can_add=bool(ready and package_files and bundle and not added),shipped=bool(bundle and bundle.shipped_at),
        files=package_files,files_url=f'/pre-session-control-tower/post/sessions/{record.id}/shipped-packages',
        revision=digest([signature,bundle.id if bundle else None,bundle.revision if bundle else 0,added,[item['id'] for item in package_files]]))


def review_data(record,key,unlocked,can_edit):
    evidence=source(record,key)
    control=m.ReturnPackageReview.query.filter_by(exam_session_id=record.id,module_group=key).first()
    saved={point.step_no:point for point in m.ReturnPackageReviewPoint.query.filter_by(review_id=control.id).all()} if control else {}
    discrepancies=m.ReturnPackageDiscrepancy.query.filter_by(review_id=control.id,deleted=False).order_by(m.ReturnPackageDiscrepancy.created_at,m.ReturnPackageDiscrepancy.id).all() if control else []
    events=m.ReturnPackageReviewEvent.query.filter_by(review_id=control.id).order_by(m.ReturnPackageReviewEvent.id.desc()).all() if control else []
    points=[];previous_checked=True
    for number,section,title in POINTS:
        point=saved.get(number);rows=[item for item in discrepancies if item.step_no==number]
        mismatch=bool(point and point.source_signature and point.source_signature!=point_signature(evidence,number))
        reset=bool(point and (point.reset_required or mismatch))
        status='Pending' if reset and point.status!='With discrepancy' else point.status if point else 'Pending'
        if not previous_checked:status='Pending'
        if status=='Checked' and any(item.status!='Resolved' for item in rows):status='With discrepancy'
        base=bool(unlocked and can_edit)
        points.append(dict(number=number,title=title,section=section,status=status,reset=reset,
            reset_reason=(point.reset_reason or (RESET_REASON if number<5 or (saved.get(1) and saved[1].source_signature!=evidence['signature']) else TOTAL_REASON)) if reset else '',
            can_edit=bool(base and evidence['ready'] and previous_checked and status!='Checked'),
            can_reopen=bool(base and previous_checked and status=='Checked'),source_ready=evidence['ready'],
            revision=digest([control.revision if control else 0,point_signature(evidence,number),unlocked,number,[item['status'] for item in points]]),
            discrepancies=[discrepancy_data(item) for item in rows],
            history=[dict(payload=json.loads(item.payload or '{}'),note=item.note,by=item.created_by or 'System',date=item.created_at.isoformat()) for item in events if item.step_no==number]))
        previous_checked=previous_checked and status=='Checked'
    addition=addition_data(record,key,points)
    return dict(addition=addition,key=key,label=LABELS[key],modules=groups(record)[key],points=points,files=evidence['files'],no_absents=evidence['no_absents'],source_ready=evidence['ready'],total=evidence['total'],checked=sum(item['status']=='Checked' for item in points))


def discrepancy_action(record,today):
    from app.routes import argentina_add_business_days,LOCAL_TZ
    from app.attendance_tracking import aware
    pending=m.ReturnPackageDiscrepancy.query.join(m.ReturnPackageReview,m.ReturnPackageReview.id==m.ReturnPackageDiscrepancy.review_id).filter(m.ReturnPackageReview.exam_session_id==record.id,m.ReturnPackageDiscrepancy.deleted.is_(False),m.ReturnPackageDiscrepancy.status!='Resolved').all()
    due=min((argentina_add_business_days(aware(item.created_at).astimezone(LOCAL_TZ).date(),1) for item in pending),default=None)
    return dict(active=bool(pending),department='ADMIN' if pending else '',description='Resolve discrepancy with Logistics/Management',overdue=bool(due and today>due),deadline=due.strftime('%d/%m/%Y') if due else '')


def presentation(record,unlocked,can_edit):
    controls=[review_data(record,key,unlocked,can_edit) for key in groups(record)]
    return dict(enabled=unlocked,can_edit=can_edit,completed=bool(controls and all(item['addition']['added'] for item in controls)),started=any(item['checked'] or any(point['discrepancies'] for point in item['points']) for item in controls),
        controls=controls,staff=staff_options(record),url=f'/pre-session-control-tower/post/sessions/{record.id}/package-review')


def audit(control,number,note,payload=None):
    db.session.add(m.ReturnPackageReviewEvent(review_id=control.id,step_no=number,note=note,payload=json.dumps(payload or {},default=str),created_by=session.get('user') if has_request_context() else None))


def cascade_reset(control,start,reason):
    clear_additions(control.exam_session_id,control.module_group)
    for point in m.ReturnPackageReviewPoint.query.filter(m.ReturnPackageReviewPoint.review_id==control.id,m.ReturnPackageReviewPoint.step_no>=start).all():
        before=point.status
        point.status='Pending';point.reset_required=True;point.reset_reason=reason
        audit(control,point.step_no,reason,{'from_point':start,'previous_status':before})
    control.revision+=1


@bp.post('/pre-session-control-tower/post/sessions/<int:session_id>/package-review')
@login_required
def update(session_id):
    from app.routes import require_menu_edit
    from app.return_package import presentation as package_presentation
    require_menu_edit('pre_session_control_tower')
    if not validate_csrf():return jsonify(ok=False,error='Security token expired. Reload this page and try again.'),403
    try:
        if db.engine.dialect.name=='sqlite':
            connection=db.session.connection()
            if not connection.connection.driver_connection.in_transaction:connection.exec_driver_sql('BEGIN IMMEDIATE')
        record=m.ExamSession.query.filter_by(id=session_id,format='Onsite').with_for_update().first_or_404()
        unlocked=package_presentation(record,history=False)['gate']=='UNBLOCKED'
        key=request.form.get('group');number=request.form.get('step',type=int);action=request.form.get('action')
        if key in groups(record) and action=='add_to_bundle':
            column=review_data(record,key,unlocked,True);addition=column['addition']
            if not unlocked or not column['source_ready'] or not addition['can_add']:return jsonify(ok=False,error='Complete all seven points, upload at least one package file and assign a digitalisation bundle first.'),403
            if request.form.get('revision')!=addition['revision']:return jsonify(ok=False,error='The review or bundle assignment changed. Review the current information and try again.'),409
            item=db.session.get(m.DigitalisationAddition,(record.id,key))
            if item is None:item=m.DigitalisationAddition(exam_session_id=record.id,module_group=key);db.session.add(item)
            item.bundle_id=addition['bundle_id'];item.signature=addition['signature'];item.added_by=session.get('user')
            from datetime import datetime,timezone
            item.added_at=datetime.now(timezone.utc)
            control=m.ReturnPackageReview.query.filter_by(exam_session_id=record.id,module_group=key).one()
            audit(control,7,'Module added to digitalisation bundle '+addition['bundle_code']+'.')
            db.session.commit();return jsonify(ok=True,review=presentation(record,unlocked,True),return_package=package_presentation(record,history=False))
        if key not in groups(record) or number not in range(1,8):raise ValueError('Select an enabled module and a valid review point.')
        current=next(item for item in review_data(record,key,unlocked,True)['points'] if item['number']==number)
        if not (current['can_reopen'] if action=='reopen' else current['can_edit']):
            return jsonify(ok=False,error='This point is locked. Complete the previous points in this column, verify Attendance, or use Reopen for a Checked point.'),403
        if request.form.get('revision')!=current['revision']:return jsonify(ok=False,error='The review or its source records changed. Close and reopen the modal to review the latest information.'),409
        control=m.ReturnPackageReview.query.filter_by(exam_session_id=record.id,module_group=key).first()
        if control is None:
            control=m.ReturnPackageReview(exam_session_id=record.id,module_group=key)
            db.session.add(control);db.session.flush()
        point=m.ReturnPackageReviewPoint.query.filter_by(review_id=control.id,step_no=number).first()
        if point is None:
            point=m.ReturnPackageReviewPoint(review_id=control.id,step_no=number,source_signature=point_signature(source(record,key),number))
            db.session.add(point);db.session.flush()
        rows=m.ReturnPackageDiscrepancy.query.filter_by(review_id=control.id,step_no=number,deleted=False).all()
        if action=='reopen':
            if not secrets.compare_digest(request.form.get('password','').encode(),b'EditOK'):
                return jsonify(ok=False,error='Incorrect authorisation password. No review points have been reopened.'),403
            reason=f'Point {number} reopened by {session.get("user") or "Management"}. This point and all subsequent points in this column require a new review. Discrepancies and history have been kept.'
            cascade_reset(control,number,reason)
        elif action=='checked':
            if any(item.status!='Resolved' for item in rows):raise ValueError('Resolve every discrepancy before selecting Checked.')
            point.status='Checked';point.reset_required=False;point.reset_reason='';point.source_signature=point_signature(source(record,key),number)
            audit(control,number,f'Point {number}: {dict((n,title) for n,_,title in POINTS)[number]} marked Checked.')
        elif action in {'discrepancy','delete'}:
            ident=request.form.get('id','');item=next((item for item in rows if item.id==ident),None)
            if action=='delete':
                if request.form.get('confirmed')!='1':raise ValueError('Reconfirm deletion of this discrepancy.')
                if item is None:raise ValueError('This discrepancy no longer exists in this point.')
                before=discrepancy_data(item);item.deleted=True;audit(control,number,'Discrepancy deleted.',{'before':before})
            else:
                if ident and item is None:raise ValueError('This discrepancy no longer exists in this point.')
                description=request.form.get('description','').strip();changes=request.form.get('sinapsis_changes','');status=request.form.get('status','In process')
                staff=list(dict.fromkeys(request.form.getlist('staff')));notes=request.form.get('notes','').strip()
                if not description or len(description)>10000:raise ValueError('Discrepancy description is required (maximum 10,000 characters).')
                if changes not in {'Required','Not required','Changed'}:raise ValueError('Select the Sinapsis changes status.')
                if status not in {'In process','Resolved'}:raise ValueError('Select a valid discrepancy status.')
                if status=='Resolved' and changes=='Required':raise ValueError('Resolve required Sinapsis changes before marking this discrepancy Resolved.')
                if not set(staff).issubset({option['id'] for option in staff_options(record)}):raise ValueError('Select staff members assigned to this session.')
                if len(notes)>10000:raise ValueError('Additional notes cannot exceed 10,000 characters.')
                before=discrepancy_data(item) if item else None
                if item is None:
                    item=m.ReturnPackageDiscrepancy(id=str(uuid.uuid4()),review_id=control.id,step_no=number,description=description,sinapsis_changes=changes)
                    db.session.add(item);rows.append(item)
                item.description=description;item.sinapsis_changes=changes;item.staff_json=json.dumps(staff);item.notes=notes;item.status=status;item.deleted=False
                audit(control,number,'Discrepancy resolved.' if status=='Resolved' else 'Discrepancy saved in process.',{'before':before,'after':discrepancy_data(item),'staff_names':{option['id']:option['name'] for option in staff_options(record)}})
            active=[item for item in rows if not item.deleted]
            point.reset_required=current['reset']
            if current['reset']:point.reset_reason=point.reset_reason or RESET_REASON
            point.status='Checked' if active and all(item.status=='Resolved' for item in active) and not current['reset'] else 'With discrepancy' if any(item.status!='Resolved' for item in active) else 'Pending'
        else:raise ValueError('Select a valid package review action.')
        control.revision+=1
        db.session.commit()
        return jsonify(ok=True,review=presentation(record,unlocked,True),return_package=package_presentation(record,history=False))
    except ValueError as error:
        db.session.rollback();return jsonify(ok=False,error=str(error)),400
    except Exception as error:
        from werkzeug.exceptions import HTTPException
        db.session.rollback()
        if isinstance(error,HTTPException):raise
        current_app.logger.exception('Package review update failed')
        return jsonify(ok=False,error='The review could not be saved. Your entries have been kept; please retry.'),500


@event.listens_for(Session,'before_flush')
def reset_after_source_changes(unit,flush_context,instances):
    files={};totals=set()
    def changed(obj,fields):
        return obj in unit.new or obj in unit.deleted or any(inspect(obj).attrs[field].history.has_changes() for field in fields)
    def mark(sid,key):
        if sid and key:files.setdefault(sid,set()).add(key)
    for obj in list(unit.new)+list(unit.dirty)+list(unit.deleted):
        if isinstance(obj,m.AttendanceModule) and changed(obj,['module','document_id','document']):
            if obj.document_id or obj.document is not None or inspect(obj).attrs.document_id.history.deleted or inspect(obj).attrs.document.history.deleted:
                institution=unit.get(m.AttendanceInstitution,obj.institution_id)
                if institution:
                    for value in [obj.module]+list(inspect(obj).attrs.module.history.deleted):mark(institution.exam_session_id,module_group(value))
        elif isinstance(obj,m.AttendanceInstitution) and obj in unit.deleted:
            for row in unit.query(m.AttendanceModule).filter_by(institution_id=obj.id).all():
                if row.document_id:mark(obj.exam_session_id,module_group(row.module))
        elif isinstance(obj,m.DigitalisationBundleSession):clear_additions(obj.exam_session_id)
        elif isinstance(obj,m.ReturnSubmittedExam) and changed(obj,['candidates']):totals.add(obj.exam_session_id)
        elif isinstance(obj,m.ExamSession) and obj not in unit.new and changed(obj,['modules']):
            for key in LABELS:mark(obj.id,key)
    for sid in set(files)|totals:
        record=unit.get(m.ExamSession,sid)
        if not record:continue
        previous=dict(unit.execute(select(m.ReturnSubmittedExam.module,m.ReturnSubmittedExam.candidates).where(m.ReturnSubmittedExam.exam_session_id==sid)).all())
        latest=dict(previous)
        for obj in list(unit.new)+list(unit.dirty)+list(unit.deleted):
            if isinstance(obj,m.ReturnSubmittedExam) and obj.exam_session_id==sid:
                if obj in unit.deleted:latest.pop(obj.module,None)
                else:latest[obj.module]=obj.candidates
        for control in unit.query(m.ReturnPackageReview).filter_by(exam_session_id=sid).all():
            if control.module_group in files.get(sid,set()):cascade_reset(control,1,RESET_REASON)
            elif sid in totals and total(record,control.module_group,previous)!=total(record,control.module_group,latest):cascade_reset(control,5,TOTAL_REASON)
