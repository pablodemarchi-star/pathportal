"""Revocable external digitalisation workspace for explicitly shipped bundles."""
import hashlib
import os
import json
import secrets
import uuid
import re
import tempfile
import unicodedata
from zipfile import ZipFile, ZIP_DEFLATED
from functools import wraps
from urllib.parse import urlsplit
from flask import Blueprint, abort, current_app, jsonify, render_template, request, session, url_for, send_file
from app import db, login_required, validate_csrf, models as m
from app import attendance_drive as drive
from app.google_drive import DriveStorageError, download_document_to

bp=Blueprint('digitalisation_process',__name__)
FOLDERS={'marking':'1-rCoAGF9VuZotTo07T04pB0XxzxtdD-Q','results':'1EneZwWjkUgr9TQXoBPhDAqGK1GlMofVB'}


def permission(edit=False):
    def decorate(view):
        @wraps(view)
        @login_required
        def wrapped(**kwargs):
            from app.routes import require_menu_edit,require_menu_view
            (require_menu_edit if edit else require_menu_view)('pre_session_control_tower')
            return view(**kwargs)
        return wrapped
    return decorate


def safe_url(value):
    try:
        parsed=urlsplit(value or '')
        return value if parsed.scheme in {'https','http'} and parsed.hostname and not parsed.username and not parsed.password else ''
    except ValueError:return ''


def create_rows(bundle):
    from app.package_review import groups,LABELS
    ids=[item.exam_session_id for item in m.DigitalisationBundleSession.query.filter_by(bundle_id=bundle.id).all()]
    for record in m.ExamSession.query.filter(m.ExamSession.id.in_(ids)).order_by(m.ExamSession.session_date,m.ExamSession.id).all():
        submitted={item.module:item for item in m.ReturnSubmittedExam.query.filter_by(exam_session_id=record.id).all()}
        for key,modules in groups(record).items():
            files=[dict(name=submitted[module].document.filename,url=f'https://drive.google.com/file/d/{submitted[module].document_id}/view',module=module) for module in modules if module in submitted and submitted[module].document]
            from app.shipped_packages import files_data
            snapshot=dict(extra_help_module='RW' if key=='rw' else 'LS' if 'Listening and speaking' in modules else 'S',shipped_packages=files_data(record,key),name=record.exam_session_name,date=record.session_date.strftime('%d/%m/%Y'),module=LABELS[key],submitted=files,folder=safe_url(record.digitalised_exams_url))
            db.session.add(m.DigitalisationProcessRow(id=str(uuid.uuid4()),bundle_id=bundle.id,exam_session_id=record.id,module_group=key,snapshot=json.dumps(snapshot)))


def file_data(item):return dict(id=item.id,verified=bool(item.verified),name=item.document.filename,url=f'https://drive.google.com/file/d/{item.document_id}/view')


def extra_help_module(row):
    snapshot=json.loads(row.snapshot)
    if snapshot.get('extra_help_module') in {'RW','LS','S'}:return snapshot['extra_help_module']
    if row.module_group=='rw':return 'RW'
    modules=[file.get('module') for file in snapshot.get('submitted',[])]
    if not modules:
        from app.package_review import groups
        modules=groups(db.session.get(m.ExamSession,row.exam_session_id)).get(row.module_group,[])
    return 'LS' if 'Listening and speaking' in modules else 'S'


def row_data(row,external,can_edit):
    files=m.DigitalisationProcessFile.query.filter_by(row_id=row.id).order_by(m.DigitalisationProcessFile.id).all()
    blocked=row.status=='Completed in Sinapsis' or external and not row.external_open
    status=row.status
    data=dict(id=row.id,**json.loads(row.snapshot),marking_status=row.marking_status,status=status,can_edit=bool(can_edit and not blocked),
        revision=hashlib.sha256(json.dumps([row.revision,[(item.id,item.document_id) for item in files]]).encode()).hexdigest(),
        marking=[file_data(item) for item in files if item.kind=='marking'],results=[file_data(item) for item in files if item.kind=='results'])
    data['started']=bool(row.status!='Pending' or row.marking_status!='Pending' or files or json.loads(row.extra_help or '[]'))
    data['extra_help']=json.loads(row.extra_help or '[]')
    data['extra_help_module']=extra_help_module(row)
    data['extra_help_pending']=any(not item['reviewed'] for item in data['extra_help'])
    data['can_complete']=bool(not data['extra_help_pending'] and data['can_edit'] and row.marking_status=='Completed' and data['marking'] and data['results'])
    from app.results_tracking import next_action
    data['results_action']=next_action(row.marking_status,row.status)
    if not external:data.update(can_reopen=bool(can_edit and (row.status=='Completed in Sinapsis' or not row.external_open)),external_open=row.external_open)
    return data


def bundle_overview(records,counts,confirmed_ids=None,submitted_counts=None):
    from app.post_attendance import modules
    names=['Reading and writing','Listening and speaking','Speaking']
    confirmed_ids=confirmed_ids or set();submitted_counts=submitted_counts or {}
    sessions=[];totals={name:0 for name in names}
    for record in sorted(records,key=lambda record:(record.session_date,record.exam_session_name,record.id)):
        active=modules(record)
        confirmed=record.id in confirmed_ids
        source=submitted_counts if confirmed else counts
        values={name:source.get(record.id,{}).get(name) for name in names if name in active}
        for name,value in values.items():
            if value is None:totals[name]=None
            elif totals[name] is not None:totals[name]+=value
        sessions.append(dict(confirmed=confirmed,name=record.exam_session_name,date=record.session_date.strftime('%d/%m/%Y'),counts=values))
    return dict(sessions=sessions,totals=totals,confirmed=bool(sessions and all(item['confirmed'] for item in sessions)))


def state(external=False,year=None,bundle_id=None):
    from app.routes import user_can_edit
    can_edit=True if external else user_can_edit('pre_session_control_tower')
    from sqlalchemy import or_
    from app.return_package import local_today
    from app.routes import latest_monthly_registration_counts
    query=m.DigitalisationBundle.query.filter(m.DigitalisationBundle.deleted.is_(False),or_(m.DigitalisationBundle.shipped_at.isnot(None),m.DigitalisationBundle.shipment_date>=local_today(),m.DigitalisationBundle.id==bundle_id if not external and bundle_id else False))
    if year:query=query.filter_by(year=year)
    from app.digitalisation_bundles import code,bundle_has_pen
    bundles=[];upcoming=[]
    visible=query.order_by(m.DigitalisationBundle.year.desc(),m.DigitalisationBundle.number.desc()).all()
    links=m.DigitalisationBundleSession.query.filter(m.DigitalisationBundleSession.bundle_id.in_([bundle.id for bundle in visible])).all() if visible else []
    ids={link.exam_session_id for link in links}
    records={record.id:record for record in m.ExamSession.query.filter(m.ExamSession.id.in_(ids)).order_by(m.ExamSession.session_date,m.ExamSession.id).all()} if ids else {}
    counts=latest_monthly_registration_counts(list(ids))
    submitted_counts={}
    for item in m.ReturnSubmittedExam.query.filter(m.ReturnSubmittedExam.exam_session_id.in_(ids)).all() if ids else []:
        submitted_counts.setdefault(item.exam_session_id,{})[item.module]=item.candidates
    for bundle in visible:
        members=[records[link.exam_session_id] for link in links if link.bundle_id==bundle.id and link.exam_session_id in records]
        from app.package_review import presentation as review_presentation
        confirmed_ids={record.id for record in members if bundle.shipped_at or review_presentation(record,False,False)['completed']}
        overview=bundle_overview(members,counts,confirmed_ids,submitted_counts)
        if not bundle.shipped_at:
            upcoming.append(dict(id=bundle.id,code=code(bundle),shipment_date=bundle.shipment_date.strftime('%d/%m/%Y'),shipment_iso=bundle.shipment_date.isoformat(),overview=overview))
            continue
        rows=[row_data(row,external,can_edit) for row in m.DigitalisationProcessRow.query.filter_by(bundle_id=bundle.id).order_by(m.DigitalisationProcessRow.exam_session_id,m.DigitalisationProcessRow.module_group.desc()).all()]
        from app.results_tracking import pending_groups
        bundles.append(dict(pending_actions=pending_groups(rows),overview=overview,has_pen=bundle_has_pen(bundle),pen_marking_criteria_rw=safe_url(bundle.pen_marking_criteria_rw),exam_set_number=bundle.exam_set_number,marking_criteria_l=safe_url(bundle.marking_criteria_l),marking_criteria_rw=safe_url(bundle.marking_criteria_rw),id=bundle.id,code=code(bundle),shipment_date=bundle.shipment_date.strftime('%d/%m/%Y'),status='Completed' if rows and all(row['status']=='Completed in Sinapsis' for row in rows) else 'In progress' if any(row['started'] for row in rows) else 'Pending',rows=rows))
    result=dict(upcoming_bundles=sorted(upcoming,key=lambda item:(item['shipment_iso'],item['id'])),external=external,can_edit=can_edit,bundles=bundles,marker_access=dict(username=current_app.config.get('DIGITALISATION_MARKER_USERNAME') or os.environ.get('DIGITALISATION_MARKER_USERNAME','sil.bonacalza@gmail.com'),password=current_app.config.get('DIGITALISATION_MARKER_PASSWORD') or os.environ.get('DIGITALISATION_MARKER_PASSWORD','dataprima2026')))
    if not external:
        share=db.session.get(m.DigitalisationProcessShare,1)
        result['share']=dict(enabled=bool(share and share.enabled),url=url_for('digitalisation_process.shared',token=share.token,_external=True) if share and share.enabled else '')
    return result


def public_share(token,lock=False):
    query=m.DigitalisationProcessShare.query.filter_by(id=1,token=token,enabled=True)
    if lock:query=query.with_for_update()
    return query.first_or_404()


@bp.after_request
def private(response):
    response.headers['Cache-Control']='private, no-store';response.headers['Referrer-Policy']='no-referrer';response.headers['X-Robots-Tag']='noindex, nofollow'
    return response


@bp.get('/pre-session-control-tower/post/digitalisation-process/data')
@permission()
def internal_data():
    return jsonify(ok=True,state=state(year=request.args.get('year',type=int),
                                       bundle_id=request.args.get('bundle_id',type=int)))


@bp.post('/pre-session-control-tower/post/digitalisation-process/share')
@permission(edit=True)
def share():
    if not validate_csrf():return jsonify(ok=False,error='Security token expired.'),403
    action=request.form.get('action')
    if action not in {'generate','regenerate','revoke'}:return jsonify(ok=False,error='Select a valid link action.'),400
    from app.digitalisation_bundles import lock_year
    lock_year(0)  # One lock for this single, revocable external link.
    item=m.DigitalisationProcessShare.query.filter_by(id=1).with_for_update().first()
    if item is None:
        item=m.DigitalisationProcessShare(id=1,token=secrets.token_urlsafe(32));db.session.add(item)
    if action in {'generate','regenerate'}:item.token=secrets.token_urlsafe(32)
    item.enabled=action!='revoke';db.session.commit()
    return jsonify(ok=True,state=state(year=request.form.get('year',type=int)))


@bp.get('/digitalisation-process/shared/<token>')
def shared(token):
    public_share(token);session.setdefault('csrf_token',secrets.token_urlsafe(32))
    return render_template('digitalisation_process_public.html',token=token,csrf_token=session['csrf_token'])


@bp.get('/digitalisation-process/shared/<token>/data')
def shared_data(token):public_share(token);return jsonify(ok=True,state=state(external=True))


def archive_filename(value, fallback):
    # Keep original names where possible, but never let a ZIP entry be a path.
    name=unicodedata.normalize('NFC',str(value or ''))
    name=re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*]','_',name).strip(' .') or fallback
    stem,suffix=os.path.splitext(name)
    stem=stem.encode('utf-8')[:180].decode('utf-8',errors='ignore').strip(' .') or 'Marking record'
    if stem.upper() in {'CON','PRN','AUX','NUL',*[f'{prefix}{number}' for prefix in ('COM','LPT') for number in range(1,10)]}:stem='_'+stem
    return stem+suffix[:20]


def marking_archive(row_id):
    row=db.get_or_404(m.DigitalisationProcessRow,row_id)
    bundle=db.session.get(m.DigitalisationBundle,row.bundle_id)
    if not bundle or not bundle.shipped_at or bundle.deleted:abort(404)
    files=m.DigitalisationProcessFile.query.filter_by(row_id=row.id,kind='marking').order_by(m.DigitalisationProcessFile.id).all()
    if not files:return jsonify(ok=False,error='There are no Marking records to download for this row.'),400
    temporary=None
    try:
        temporary=tempfile.TemporaryFile(mode='w+b')
        used=set()
        with ZipFile(temporary,'w',compression=ZIP_DEFLATED,compresslevel=1) as archive:
            for index,item in enumerate(files,1):
                if not item.document:raise DriveStorageError('A Marking record is unavailable. No ZIP was downloaded. Please retry.')
                original=archive_filename(item.document.filename,f'Marking record {index}.xlsx')
                name=original;stem,suffix=os.path.splitext(original);number=2
                while name.casefold() in used:
                    name=f'{stem} ({number}){suffix}';number+=1
                used.add(name.casefold())
                with archive.open(name,'w',force_zip64=True) as target:download_document_to(item.document,target)
        temporary.seek(0)
        snapshot=json.loads(row.snapshot)
        filename=archive_filename(f'{snapshot["name"]} - {snapshot["module"]} - Marking records.zip','Marking records.zip')
        response=send_file(temporary,mimetype='application/zip',as_attachment=True,download_name=filename,conditional=False,etag=False)
        response.headers['X-Content-Type-Options']='nosniff'
        response.call_on_close(temporary.close)
        return response
    except (OSError,ValueError) as error:
        if temporary:temporary.close()
        current_app.logger.warning('Could not prepare Marking records ZIP for row %s: %s',row.id,type(error).__name__)
        return jsonify(ok=False,error='The Marking records ZIP could not be prepared. No ZIP was downloaded. Please retry.'),503
    except Exception:
        if temporary:temporary.close()
        raise


@bp.get('/pre-session-control-tower/post/digitalisation-process/rows/<row_id>/marking-records.zip')
@permission()
def internal_marking_archive(row_id):return marking_archive(row_id)


@bp.get('/digitalisation-process/shared/<token>/rows/<row_id>/marking-records.zip')
def external_marking_archive(token,row_id):
    public_share(token)
    return marking_archive(row_id)


@bp.post('/pre-session-control-tower/post/digitalisation-process/rows/<row_id>')
@permission(edit=True)
def internal_update(row_id):return update(row_id)


@bp.post('/digitalisation-process/shared/<token>/rows/<row_id>')
def external_update(token,row_id):return update(row_id,token)


def update(row_id,token=None):
    from app.post_attendance import restore
    from app.submitted_exams import validate_excel
    external=token is not None;trashed=[]
    if not validate_csrf():return jsonify(ok=False,error='Security token expired. Open your portal link again and retry.'),403
    try:
        if db.engine.dialect.name=='sqlite':
            connection=db.session.connection()
            if not connection.connection.driver_connection.in_transaction:connection.exec_driver_sql('BEGIN IMMEDIATE')
        if external:public_share(token,lock=True)
        row=m.DigitalisationProcessRow.query.filter_by(id=row_id).populate_existing().with_for_update().first_or_404()
        bundle=db.session.get(m.DigitalisationBundle,row.bundle_id)
        if not bundle or not bundle.shipped_at or bundle.deleted:abort(404)
        action=request.form.get('action');current=row_data(row,external,True)
        if action=='reopen' and external:return jsonify(ok=False,error='Only the internal team can reopen completed records.'),403
        request_key=request.form.get('request_key','')
        if request_key:
            if len(request_key)>100:raise ValueError('Invalid request identifier.')
            if any(json.loads(event.payload).get('request_key')==request_key for event in m.DigitalisationProcessEvent.query.filter_by(row_id=row.id).all()):return jsonify(ok=True,row=current)
        if not current['can_edit'] and action!='reopen':return jsonify(ok=False,error='This row is Completed in Sinapsis and is locked.',row=current),403
        if request.form.get('revision')!=current['revision']:return jsonify(ok=False,error='This row changed. Review the latest files before retrying.',row=current),409
        payload={'request_key':request_key}
        if action=='reopen':
            if not current.get('can_reopen'):raise ValueError('This row is already open.')
            row.status='Pending';row.external_open=request.form.get('external_open')=='1';payload['external_open']=row.external_open
        elif action=='marking_status':
            value=request.form.get('marking_status')
            if value not in {'Pending','In progress','Partially completed','Completed'}:raise ValueError('Select a valid Marking status.')
            if value=='Completed' and current['extra_help_pending']:raise ValueError('Review all Extra help records before completing Marking status.')
            if value in {'Partially completed','Completed'} and not current['marking']:raise ValueError('Upload at least one Marking record first.')
            if value!=row.marking_status:row.status='Pending'
            row.marking_status=value
        elif action=='marking_file_verify':
            item=m.DigitalisationProcessFile.query.filter_by(id=request.form.get('file_id'),row_id=row.id,kind='marking').first()
            if item is None:raise ValueError('This Marking record does not belong to this row.')
            value=request.form.get('verified')
            if value not in {'0','1'}:raise ValueError('Select a valid verification status.')
            item.verified=value=='1'
            payload.update(file_id=item.id,verified=item.verified)
        elif action=='results_pending':row.status='Pending'
        elif action in {'complete','complete_in_sinapsis'}:
            if current['extra_help_pending'] or row.marking_status!='Completed' or not current['marking'] or not current['results']:raise ValueError('Complete Marking status and upload at least one Results record before completing this row.')
            row.status='Completed in Sinapsis' if action=='complete_in_sinapsis' else 'Completed'
            if action=='complete_in_sinapsis':row.external_open=False
        elif action in {'extra_help_add','extra_help_review','extra_help_delete'}:
            items=json.loads(row.extra_help or '[]')
            if action=='extra_help_add':
                candidate=request.form.get('candidate_number','').strip()
                link=request.form.get('exam_url','').strip()
                if not candidate or len(candidate)>80:raise ValueError('Enter a candidate number (up to 80 characters).')
                if len(link)>2000 or not safe_url(link):raise ValueError('Enter a valid http or https exam link.')
                item=dict(id=str(uuid.uuid4()),candidate_number=candidate,url=link,module=extra_help_module(row),reviewed=False)
                items.append(item)
            else:
                item=next((item for item in items if item['id']==request.form.get('extra_help_id')),None)
                if item is None:raise ValueError('This Extra help record does not belong to this row.')
                if action=='extra_help_delete':
                    if request.form.get('confirmed')!='1':raise ValueError('Reconfirm Extra help deletion.')
                    items.remove(item)
                else:
                    value=request.form.get('reviewed')
                    if value not in {'0','1'}:raise ValueError('Select a valid Extra help review status.')
                    if value=='0' and request.form.get('confirmed')!='1':raise ValueError('Reconfirm returning Extra help to pending review.')
                    item['reviewed']=value=='1'
            payload['extra_help']=dict(item)
            row.extra_help=json.dumps(items)
            if action=='extra_help_add' or action=='extra_help_review' and not item['reviewed']:
                row.status='Pending'
                if row.marking_status=='Completed':row.marking_status='In progress'
        elif action in {'upload','replace','delete'}:
            kind=request.form.get('kind')
            if kind not in FOLDERS:raise ValueError('Select Marking record or Results record.')
            previous=None
            if action in {'replace','delete'}:
                previous=m.DigitalisationProcessFile.query.filter_by(id=request.form.get('file_id'),row_id=row.id,kind=kind).first()
                if previous is None:raise ValueError('This file does not belong to this row.')
                if request.form.get('confirmed')!='1':raise ValueError('Reconfirm file deletion or replacement.')
            if action!='delete':
                files=[file for file in request.files.getlist('documents') if file.filename]
                if not files or action=='replace' and len(files)!=1:raise ValueError('Select one or more Excel files, or one file to replace an existing record.')
                for file in files:validate_excel(file)
                names=[]
                for file in files:
                    original=(file.filename or '').replace('\\','/').split('/')[-1]
                    basename=f'{kind.title()} record - {current["name"]} - {current["module"]} - {original.rsplit(".",1)[0]}'
                    document=drive.upload(file,FOLDERS[kind],basename)
                    db.session.add(m.DigitalisationProcessFile(id=str(uuid.uuid4()),row_id=row.id,kind=kind,document=document));names.append(document.filename)
                payload['files']=names
            if previous:
                document=previous.document;payload['previous_file']=document.filename
                trashed.append(document.file_id);drive.trash(document.file_id);db.session.delete(previous);db.session.delete(document)
        else:raise ValueError('Select a valid process action.')
        if action in {'upload','replace','delete'}:
            row.status='Pending'
            remaining=m.DigitalisationProcessFile.query.filter_by(row_id=row.id,kind='marking').count()
            if not remaining and row.marking_status in {'Partially completed','Completed'}:row.marking_status='In progress'
        row.revision+=1
        db.session.add(m.DigitalisationProcessEvent(row_id=row.id,action=action,payload=json.dumps(payload),actor='External digitalisation partner' if external else session.get('user') or 'Internal team'))
        db.session.commit()
        return jsonify(ok=True,row=row_data(row,external,True))
    except ValueError as error:
        db.session.rollback();restore(trashed);return jsonify(ok=False,error=str(error)),400
    except Exception as error:
        from werkzeug.exceptions import HTTPException
        db.session.rollback();restore(trashed)
        if isinstance(error,HTTPException):raise
        current_app.logger.exception('Digitalisation process update failed')
        return jsonify(ok=False,error='The record could not be saved. Your files have been kept; please retry.'),500


def marking_action_rows(year):
    records=(db.session.query(m.DigitalisationProcessRow,m.ExamSession,m.DigitalisationBundle)
        .join(m.ExamSession,m.ExamSession.id==m.DigitalisationProcessRow.exam_session_id)
        .join(m.DigitalisationBundle,m.DigitalisationBundle.id==m.DigitalisationProcessRow.bundle_id)
        .filter(m.DigitalisationProcessRow.marking_status=='Partially completed',
                m.DigitalisationBundle.year==year,m.DigitalisationBundle.deleted.is_(False),
                m.DigitalisationBundle.shipped_at.isnot(None))
        .order_by(m.ExamSession.session_date,m.ExamSession.exam_session_name,m.DigitalisationProcessRow.module_group.desc()).all())
    grouped={}
    for row,record,bundle in records:
        group=grouped.setdefault(record.id,dict(record=record,bundle=bundle,first_row=row.id,modules=[]))
        group['modules'].append(json.loads(row.snapshot)['module'])
    rows=[]
    for group in grouped.values():
        record,bundle=group['record'],group['bundle']
        modules=', '.join(group['modules'])
        action=dict(description='Proceed with open-ended task marking: '+modules,department='MANAGEMENT',
                    overdue=False,risk=False,preserve_period=False)
        rows.append(dict(id='digitalisation_marking:session:'+str(record.id),session=record,sessions=[record],
            view={'session':record,'marking_module':modules},
            section='digitalisation_process',section_label='Digitalisation process',actions=[action],
            url=url_for('staff.pre_session_control_tower',view='post',session_year=bundle.year,
                        open_digitalisation_process=group['first_row']),**action))
    return rows
