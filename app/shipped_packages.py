"""Evidence files for each module's physical digitalisation return packages."""
import uuid
from flask import Blueprint, jsonify, request, current_app
from app import db, login_required, validate_csrf, models as m
from app import attendance_drive as drive

bp=Blueprint('shipped_packages',__name__)
FOLDER='15FrVypkDavpXHu8P9GcCpe6NDD3D1eJt'


@bp.after_request
def private(response):
    response.headers['Cache-Control']='private, no-store'
    return response


def files_data(record,key):
    return [dict(id=item.id,name=item.document.filename,url=f'https://drive.google.com/file/d/{item.document_id}/view',preview=f'https://drive.google.com/file/d/{item.document_id}/preview') for item in m.ReturnPackageFile.query.filter_by(exam_session_id=record.id,module_group=key,deleted=False).order_by(m.ReturnPackageFile.number).all()]


@bp.post('/pre-session-control-tower/post/sessions/<int:session_id>/shipped-packages')
@login_required
def update(session_id):
    from app.routes import require_menu_edit
    from app.package_review import groups,review_data,clear_additions,presentation,LABELS
    from app.return_package import presentation as package_state
    require_menu_edit('pre_session_control_tower')
    if not validate_csrf():return jsonify(ok=False,error='Security token expired. Please reload.'),403
    uploaded=[];trashed=[]
    try:
        if db.engine.dialect.name=='sqlite':
            connection=db.session.connection()
            if not connection.connection.driver_connection.in_transaction:connection.exec_driver_sql('BEGIN IMMEDIATE')
        record=m.ExamSession.query.filter_by(id=session_id,format='Onsite').with_for_update().first_or_404()
        key=request.form.get('group');action=request.form.get('action')
        if key not in groups(record) or action not in {'upload','delete'}:raise ValueError('Select a valid module and file action.')
        membership=db.session.get(m.DigitalisationBundleSession,record.id)
        bundle=m.DigitalisationBundle.query.filter_by(id=membership.bundle_id).with_for_update().first() if membership else None
        if bundle and bundle.shipped_at:return jsonify(ok=False,error='Shipped bundles are locked.'),403
        unlocked=package_state(record,history=False)['gate']=='UNBLOCKED'
        column=review_data(record,key,unlocked,True)
        if not unlocked or not column['source_ready'] or column['checked']!=7:return jsonify(ok=False,error='Complete all seven review points before changing package files.'),403
        if request.form.get('revision')!=column['addition']['revision']:return jsonify(ok=False,error='The review or package files changed. Review the latest information and try again.'),409
        existing=files_data(record,key)
        if action=='upload':
            files=[file for file in request.files.getlist('documents') if file.filename]
            if not files or len(files)>20:raise ValueError('Select between 1 and 20 files per upload.')
            number=db.session.query(db.func.max(m.ReturnPackageFile.number)).filter_by(exam_session_id=record.id,module_group=key).scalar() or 0
            for file in files:
                number+=1
                basename=f'Submitted {LABELS[key]}'+(f' {number}' if number>1 else '')+f' - {record.exam_session_name} - {record.session_date:%d-%m-%Y}'
                document=drive.upload(file,FOLDER,basename);uploaded.append(document.file_id)
                db.session.add(m.ReturnPackageFile(id=str(uuid.uuid4()),exam_session_id=record.id,module_group=key,number=number,document=document))
            if not existing:clear_additions(record.id,key)
        else:
            item=m.ReturnPackageFile.query.filter_by(id=request.form.get('file_id'),exam_session_id=record.id,module_group=key,deleted=False).first()
            if not item:raise ValueError('This file no longer belongs to this module.')
            if request.form.get('confirmed')!='1':raise ValueError('Reconfirm file deletion.')
            trashed.append(item.document_id);drive.trash(item.document_id);item.deleted=True
            if len(existing)==1:clear_additions(record.id,key)
        db.session.commit()
        return jsonify(ok=True,review=presentation(record,unlocked,True),return_package=package_state(record,history=False))
    except Exception as error:
        from werkzeug.exceptions import HTTPException
        db.session.rollback()
        for ident in uploaded:
            try:drive.trash(ident)
            except Exception:current_app.logger.exception('Could not clean up package upload')
        for ident in trashed:
            try:drive.trash(ident,False)
            except Exception:current_app.logger.exception('Could not restore package file')
        if isinstance(error,HTTPException):raise
        if isinstance(error,ValueError):return jsonify(ok=False,error=str(error)),400
        current_app.logger.exception('Package file save failed')
        return jsonify(ok=False,error='The files could not be saved. Please retry.'),500
