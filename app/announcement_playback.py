"""Session-wide announcement routing and a fenced, short-lived playback device."""
import hashlib
import json
import time
import math
from flask import Blueprint, abort, jsonify, request, url_for
from werkzeug.exceptions import HTTPException
from app import db, login_required, validate_csrf
from app import models as m

bp=Blueprint('announcement_playback',__name__)
LEASE_SECONDS=30


def roster(record):
    from app.routes import staffing_assignment_person_ref
    people={}
    for model,role in [(m.ExamSessionSupervisorAssignment,'Supervisor'),(m.ExamSessionExaminerAssignment,'Examiner'),(m.ExamSessionInternAssignment,'Intern')]:
        for assignment in model.query.filter_by(exam_session_id=record.id,participation_status='Confirmed'):
            person=assignment.team_member or assignment.potential_entry
            if not person:continue
            ref=staffing_assignment_person_ref(assignment)
            if ref not in people:people[ref]=dict(ref=ref,name=person.full_name,roles=[])
            if role not in people[ref]['roles']:people[ref]['roles'].append(role)
    return sorted(people.values(),key=lambda item:item['name'].lower())


def stored(record):
    row=db.session.get(m.SessionAnnouncementPlayback,record.id)
    return row,json.loads(row.data) if row else {}


def config(record):
    row,data=stored(record)
    return dict(owner_ref=data.get('owner',''),people=roster(record),revision=row.revision if row else 0)


def eligible(record,share):
    control=db.session.get(m.ExamSessionAnnouncementControl,record.id)
    if record.format!='Onsite' or not control or not control.enabled or not control.ready:return False
    people=roster(record)
    if not any(person['ref']==share.person_ref for person in people):return False
    _,data=stored(record)
    if not data.get('owner'):
        return any(person['ref']==share.person_ref and 'Supervisor' in person['roles'] for person in people)
    return data['owner']==share.person_ref or any(share.person_ref in refs for refs in data.get('permissions',{}).values())


def available(record,share):
    _,data=stored(record)
    rows=m.ExamSessionAnnouncement.query.filter_by(exam_session_id=record.id).order_by(m.ExamSessionAnnouncement.created_at,m.ExamSessionAnnouncement.id).all()
    return [row for row in rows if data.get('owner')==share.person_ref or share.person_ref in data.get('permissions',{}).get(row.id,[]) or not data.get('owner')]


def lock(record):
    if db.engine.dialect.name=='sqlite':
        connection=db.session.connection()
        if not connection.connection.driver_connection.in_transaction:connection.exec_driver_sql('BEGIN IMMEDIATE')
    db.session.query(m.ExamSession.id).filter_by(id=record.id).with_for_update().first()
    db.session.expire_all()


def now():return time.time()


def live(data):
    return bool(data.get('device') and data.get('expires',0)>now())


def device_hash():
    token=request.form.get('device','') or request.args.get('device','')
    if not 32<=len(token)<=128:abort(400,description='Activate this playback device first.')
    return hashlib.sha256(token.encode()).hexdigest()


def check_device(data):
    if not live(data) or data.get('device')!=device_hash():abort(409,description='This is not the active playback device. Activate it again.')


def snapshot(record,share):
    row,data=stored(record);people=roster(record);owner=next((person for person in people if person['ref']==data.get('owner')),None)
    responsible=bool(owner and owner['ref']==share.person_ref);online=bool(owner and live(data))
    current=db.session.get(m.ExamSessionAnnouncement,data.get('current')) if data.get('current') else None
    visible=available(record,share)
    current_visible=bool(current and current.id in {item.id for item in visible})
    own_device=bool(responsible and online and data.get('device')==hashlib.sha256((request.form.get('device','') or request.args.get('device','')).encode()).hexdigest())
    return dict(session_name=record.exam_session_name,revision=row.revision if row else 0,owner_name=owner['name'] if owner else '',owner_ref=owner['ref'] if owner else '',responsible=responsible,
        online=online,own_device=own_device,status=data.get('status','idle') if online else 'offline',
        current_id=current.id if current_visible else '',current_title=current.title if current_visible else 'Another announcement' if current else '',command=data.get('command','') if responsible else '',
        permissions_revision=data.get('permissions_revision',0),handover_wait=max(0,math.ceil(data.get('handover_after',0)-now())),error=data.get('error',''),people=people if responsible else [],permissions=data.get('permissions',{}) if responsible else {},
        announcements=[dict(id=item.id,title=item.title, audio_url=url_for('announcements.staff_audio',token=share.token,session_id=record.id,announcement_id=item.id) if responsible else '') for item in visible])


@bp.errorhandler(HTTPException)
def error(exc):return jsonify(ok=False,error=exc.description),exc.code


@bp.after_request
def private(response):
    response.headers['Cache-Control']='private, no-store';response.headers['Referrer-Policy']='no-referrer'
    return response


@bp.route('/pre-session-control-tower/sessions/<int:session_id>/announcement-device',methods=['GET','POST'])
@login_required
def management(session_id):
    from app.announcements import load
    from app.routes import current_user_is_superadmin,current_user_audit_department
    management_allowed=current_user_is_superadmin() or current_user_audit_department() in {'MANAGEMENT','ADMIN'}
    if request.method=='POST' and not management_allowed:abort(403,description='Only Management can assign the playback responsible person.')
    record=load(session_id,write=request.method=='POST')
    if request.method=='POST':
        row,data=stored(record)
        if request.form.get('revision')!=str(row.revision if row else 0):abort(409,description='The playback assignment changed. Reload it before trying again.')
        ref=request.form.get('owner_ref','')
        if ref and ref not in {person['ref'] for person in roster(record)}:abort(400,description='Choose a confirmed staff member assigned to this session.')
        if ref!=data.get('owner',''):
            handover_after=data.get('expires',0) if live(data) else data.get('handover_after',0)
            data.update(owner=ref,device='',expires=0,status='idle',current='',command='',permissions={},permissions_revision=data.get('permissions_revision',0)+1,handover_after=handover_after)
            if row is None:row=m.SessionAnnouncementPlayback(exam_session_id=record.id);db.session.add(row)
            row.data=json.dumps(data);db.session.commit()
    from app.routes import user_can_edit,logistics_actions_are_blocked
    return jsonify(ok=True,can_edit=management_allowed and user_can_edit('pre_session_control_tower') and not logistics_actions_are_blocked(record),**config(record))


@bp.route('/my-exam-sessions/<token>/sessions/<int:session_id>/announcement-playback',methods=['GET','POST'])
def playback(token,session_id):
    record=db.get_or_404(m.ExamSession,session_id);share=m.StaffExamSessionsShare.query.filter_by(token=token).first_or_404()
    if request.method=='POST':
        if not validate_csrf():abort(403,description='Security token expired. Reload this portal.')
        lock(record)
    if not eligible(record,share):abort(404)
    if request.method=='GET':return jsonify(ok=True,**snapshot(record,share))
    row,data=stored(record);action=request.form.get('action');responsible=data.get('owner')==share.person_ref
    if action in {'claim','heartbeat','release','pause','resume','stop','started','ended','failed','permissions'} and not responsible:abort(403,description='Only the playback responsible person can use this control.')
    if action=='claim':
        if data.get('handover_after',0)>now():abort(409,description='The previous playback device is disconnecting. Please wait a few seconds before activating this one.')
        token_hash=device_hash()
        if live(data) and data.get('device')!=token_hash:abort(409,description='Another playback device is already active. Disconnect it before activating this one.')
        data.update(status='idle',current='',command='',error='')
        data.update(device=token_hash,expires=now()+LEASE_SECONDS)
    elif action=='permissions':
        if request.form.get('revision')!=str(data.get('permissions_revision',0)):abort(409,description='Announcements changed. Review the latest permissions before saving again.')
        key=request.form.get('id');refs=request.form.getlist('staff')
        if not m.ExamSessionAnnouncement.query.filter_by(id=key,exam_session_id=record.id).first():abort(404)
        if not set(refs)<={person['ref'] for person in roster(record)}:abort(400)
        data.setdefault('permissions',{})[key]=sorted(set(refs))
        data['permissions_revision']=data.get('permissions_revision',0)+1
    elif action=='play':
        if not live(data) or not any(person['ref']==data.get('owner') for person in roster(record)):abort(409,description='The playback device is disconnected. Please contact the playback responsible person.')
        key=request.form.get('id');command=request.form.get('command','')
        if not 16<=len(command)<=100:abort(400)
        if key not in {item.id for item in available(record,share)}:abort(403)
        if command in data.get('requests',[]):return jsonify(ok=True,**snapshot(record,share))
        if data.get('status') not in {'idle','paused'}:
            status=data.get('status')
            message='An announcement is loading on the playback device. Please wait.' if status=='loading' else 'Please wait until it finishes or is stopped.'
            return jsonify(ok=False,error=message,playback_status=status),409
        data.update(status='loading',current=key,command=command,error='',requests=(data.get('requests',[])+[command])[-30:])
    elif action in {'heartbeat','release','pause','resume','stop','started','ended','failed'}:
        check_device(data)
        if action=='heartbeat':
            data['expires']=now()+LEASE_SECONDS
            observed=request.form.get('device_state')
            if (request.form.get('command')==data.get('command') and data.get('current')
                    and data.get('status')!='paused' and observed in {'idle','failed'}):
                data.update(status='idle',current='')
                if observed=='failed':data['error']='Audio playback was interrupted. Check the playback device and try again.'
        elif action=='release':data.update(device='',expires=0,status='idle',current='',command='')
        else:
            if request.form.get('command')!=data.get('command'):abort(409,description='The current announcement changed.')
            if action=='pause':
                if data.get('status') not in {'playing','loading'}:abort(409)
                data['status']='paused'
            elif action=='resume':
                if data.get('status')!='paused':abort(409)
                data['status']='loading'
            elif action=='started':
                if data.get('status')=='loading':data['status']='playing'
            elif action in {'stop','ended','failed'}:
                data.update(status='idle',current='')
                if action=='failed':data['error']='The audio could not be played. Check the playback device and retry.'
    else:abort(400)
    if row is None:row=m.SessionAnnouncementPlayback(exam_session_id=record.id);db.session.add(row)
    row.data=json.dumps(data);db.session.commit()
    return jsonify(ok=True,**snapshot(record,share))


def authorize_audio(record,share,announcement_id):
    if not eligible(record,share):abort(404)
    _,data=stored(record)
    if data.get('owner')!=share.person_ref:abort(403)
    check_device(data)
    if data.get('current')!=announcement_id or data.get('status') not in {'loading','playing','paused'}:abort(403)
