"""Per-session submitted Sinapsis exam lists, independent of combined returns."""
import hashlib
import json
import re
import zipfile
from pathlib import PurePosixPath
from flask import Blueprint, current_app, jsonify, request, session, has_request_context
from app import db, login_required, validate_csrf
from app import attendance_drive as drive
from app.models import ExamSession, ExamSessionSupervisorAssignment, ReturnSubmittedExam

bp = Blueprint('submitted_exams', __name__)
FOLDER = '1NvRpJSvcxkVhnG3ib7DHYnK7grf5v__f'
ACTION_DESCRIPTION = "Complete session's submitted exam records"


def shipped_bundle(record,lock=False):
    from app import models as m
    membership=db.session.get(m.DigitalisationBundleSession,record.id)
    query=m.DigitalisationBundle.query.filter_by(id=membership.bundle_id) if membership else None
    bundle=(query.populate_existing().with_for_update().first() if lock else query.first()) if query is not None else None
    return bundle if bundle and bundle.shipped_at and not bundle.deleted else None


def revision(item):
    return hashlib.sha256(json.dumps([item.document_id,item.candidates,item.updated_at.isoformat() if item.updated_at else None] if item else [],default=str).encode()).hexdigest()


def presentation(record, today=None):
    from app.post_attendance import modules
    from app.return_package import local_today
    from app.routes import user_can_edit
    from app.return_arrival import group
    today=today or local_today()
    items={item.module:item for item in ReturnSubmittedExam.query.filter_by(exam_session_id=record.id).all()}
    cards=[]
    for module in modules(record):
        item=items.get(module)
        document=item.document if item else None
        cards.append(dict(module=module,count=item.candidates if item else None,revision=revision(item),
            file=dict(name=document.filename,url=f'https://drive.google.com/file/d/{document.file_id}/view') if document else None))
    supervisors=ExamSessionSupervisorAssignment.query.filter_by(exam_session_id=record.id).all()
    names=list(dict.fromkeys(assignment.team_member.full_name for assignment in supervisors if assignment.team_member))
    enabled=all(today>member.session_date for member,_ in group(record))
    completed=bool(cards and all(card['file'] and card['count'] and card['count']>=1 for card in cards))
    return dict(shipped=bool(shipped_bundle(record)),action=tracking(record,today=today,enabled=enabled,completed=completed),enabled=enabled,name=record.exam_session_name,supervisors=names,cards=cards,
        completed=completed,
        can_edit=bool(has_request_context() and user_can_edit('pre_session_control_tower') and enabled),
        url=f'/pre-session-control-tower/post/sessions/{record.id}/submitted-exams')


def tracking(record, today=None, enabled=None, completed=None):
    from app.return_package import local_today
    from app.return_arrival import group
    from app.post_attendance import modules
    from app.routes import argentina_add_business_days, LOCAL_TZ
    from datetime import datetime, time
    today=today or local_today()
    if enabled is None:enabled=all(today>member.session_date for member,_ in group(record))
    items={item.module:item for item in ReturnSubmittedExam.query.filter_by(exam_session_id=record.id).all()}
    required=modules(record)
    if completed is None:
        completed=bool(required and all(module in items and items[module].document_id and items[module].candidates and items[module].candidates>=1 for module in required))
    due=argentina_add_business_days(record.session_date,1)
    active=bool(enabled and not completed)
    overdue=bool(active and today>due)
    from app.attendance_tracking import aware
    finished=max((aware(items[module].updated_at) for module in required if module in items and items[module].updated_at),default=None) if completed else None
    deadline_status=('met' if finished.astimezone(LOCAL_TZ).date()<=due else 'missed') if completed and finished else 'unknown' if completed else 'overdue' if overdue else 'on-track'
    return dict(active=active,department='ADMIN' if active else '',description=ACTION_DESCRIPTION if active else '',
        overdue=overdue,deadline=due.strftime('%d/%m/%Y'),due_at=datetime.combine(due,time.max,tzinfo=LOCAL_TZ).isoformat(),
        deadline_status=deadline_status,completed=completed)


def validate_excel(file):
    suffix=PurePosixPath(file.filename.replace('\\','/')).suffix.lower()
    if suffix not in {'.xlsx','.xls'}:
        raise ValueError('Upload a single Excel file (.xlsx or .xls).')
    magic=file.stream.read(8);file.stream.seek(0)
    if suffix=='.xlsx':
        try:
            with zipfile.ZipFile(file.stream) as workbook:
                if not {'[Content_Types].xml','xl/workbook.xml'}.issubset(workbook.namelist()):
                    raise ValueError('The selected file is not a valid Excel workbook.')
        except zipfile.BadZipFile:
            raise ValueError('The selected file is not a valid Excel workbook.')
        finally:file.stream.seek(0)
    elif magic!=b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1':
        raise ValueError('The selected file is not a valid Excel workbook.')
    return suffix


@bp.post('/pre-session-control-tower/post/sessions/<int:session_id>/submitted-exams')
@login_required
def update(session_id):
    from app.routes import require_menu_edit
    from app.post_attendance import modules, restore
    require_menu_edit('pre_session_control_tower')
    if not validate_csrf():return jsonify(ok=False,error='Security token expired. Reload this page and try again.'),403
    trashed=[]
    try:
        if db.engine.dialect.name=='sqlite':
            connection=db.session.connection()
            if not connection.connection.driver_connection.in_transaction:connection.exec_driver_sql('BEGIN IMMEDIATE')
        record=ExamSession.query.filter_by(id=session_id,format='Onsite').with_for_update().first_or_404()
        state=presentation(record)
        if not state['can_edit']:return jsonify(ok=False,error='Submitted exam records are blocked until Return package is SEMI-UNBLOCKED.'),403
        bundle=shipped_bundle(record,lock=True)
        if bundle:
            import secrets
            if not secrets.compare_digest(request.form.get('password','').encode(),b'EditOK'):
                return jsonify(ok=False,password_required=True,error='A valid authorisation password is required to change Submitted records after shipment.'),403
        if request.form.get('action')=='authorise':return jsonify(ok=True,submitted_exams=state)
        module=request.form.get('module','')
        if module not in modules(record):raise ValueError('Select a module enabled for this exam session.')
        item=ReturnSubmittedExam.query.filter_by(exam_session_id=record.id,module=module).populate_existing().first()
        if request.form.get('revision')!=revision(item):return jsonify(ok=False,error='This module was updated by another user. Close and reopen the modal to review it.'),409
        action=request.form.get('action')
        if action not in {'upload','count','delete'}:raise ValueError('Select a valid submitted exam records action.')
        count=request.form.get('count','').strip()
        if count and (not re.fullmatch(r'[0-9]+',count) or len(count)>10 or not 1<=int(count)<=2147483647):
            raise ValueError('Total number of candidates must be a whole number of at least 1.')
        if bundle and (not count or action=='delete'):
            raise ValueError('Shipped records must retain a candidate total and an Excel file. Replace the file instead of deleting it.')
        if item is None:
            item=ReturnSubmittedExam(exam_session_id=record.id,module=module);db.session.add(item)
        before=dict(count=item.candidates,file=item.document.filename if item.document else None)
        if bundle and action=='count' and not item.document:raise ValueError('Upload the required Submitted Excel file before changing its total.')
        item.candidates=int(count) if count else None
        old=item.document
        if action=='upload':
            files=[file for file in request.files.getlist('document') if file.filename]
            if len(files)!=1:raise ValueError('Upload exactly one Excel file per module.')
            file=files[0];suffix=validate_excel(file)
            file.filename='submitted'+suffix
            item.document=drive.upload(file,FOLDER,f'Submitted exams - {record.exam_session_name} - {record.session_date:%d-%m-%Y} - {module}')
        elif action=='delete':item.document=None
        if action in {'upload','delete'} and old:
            trashed.append(old.file_id);drive.trash(old.file_id);db.session.delete(old)
        from datetime import datetime, timezone
        item.updated_at=datetime.now(timezone.utc);item.updated_by=session.get('user')
        if bundle:
            from app import models as m
            db.session.add(m.DigitalisationBundleEvent(bundle_id=bundle.id,action='submitted_correction',created_by=session.get('user'),payload=json.dumps(dict(session_id=record.id,module=module,action=action,before=before,count=item.candidates,file=item.document.filename if item.document else None))))
            # Update the shipped row's file link when replacing its Submitted list.
            for row in m.DigitalisationProcessRow.query.filter_by(bundle_id=bundle.id,exam_session_id=record.id).all():
                snapshot=json.loads(row.snapshot)
                if module in [file.get('module') for file in snapshot.get('submitted',[])]:
                    snapshot['submitted']=[dict(module=module,name=item.document.filename,url=f'https://drive.google.com/file/d/{item.document.file_id}/view') if file.get('module')==module else file for file in snapshot['submitted']]
                    row.snapshot=json.dumps(snapshot);row.revision+=1
        db.session.commit()
    except ValueError as error:
        db.session.rollback();restore(trashed)
        return jsonify(ok=False,error=str(error)),400
    except Exception as error:
        from werkzeug.exceptions import HTTPException
        db.session.rollback();restore(trashed)
        if isinstance(error,HTTPException):raise
        current_app.logger.exception('Submitted exam records update failed')
        return jsonify(ok=False,error='The submitted exam records could not be saved. Your entries have been kept; please retry.'),500
    from app.return_package import presentation as return_presentation
    from app.package_review import presentation as review_presentation
    package_state=return_presentation(record,history=False)
    package_state['package_review']=review_presentation(record,package_state['gate']=='UNBLOCKED',True)
    response=jsonify(ok=True,submitted_exams=presentation(record),return_package=package_state);response.headers['Cache-Control']='private, no-store'
    return response
