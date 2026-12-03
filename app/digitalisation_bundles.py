"""Digitalisation shipments, independent of staff material-return bundles."""
import hashlib
import json
import re
from datetime import date, datetime
from flask import Blueprint, current_app, has_request_context, jsonify, request, session
from sqlalchemy import func, or_
from app import db, login_required, validate_csrf
from app import models as m

bp=Blueprint('digitalisation_bundles',__name__)


def formatted(value):return value.strftime('%d/%m/%Y') if value else ''
def code(bundle):return f'D{bundle.number}-{bundle.year % 100:02d}'


def parse(value):
    if not re.fullmatch(r'\d{2}/\d{2}/\d{4}',value or ''):raise ValueError('Enter Shipment date in dd/mm/yyyy format.')
    try:return datetime.strptime(value,'%d/%m/%Y').date()
    except ValueError:raise ValueError('Enter a valid Shipment date.')


def year_value():
    year=request.values.get('year',type=int)
    if not year or not 1900<=year<=9998:raise ValueError('Select a valid session year.')
    return year


def session_data(records):
    ids=[record.id for record in records]
    arrivals={item.exam_session_id:item.return_estimated_arrival_date for item in m.ExamSessionSinapsisControl.query.filter(m.ExamSessionSinapsisControl.exam_session_id.in_(ids)).all()} if ids else {}
    return {record.id:dict(id=record.id,name=record.exam_session_name,date=formatted(record.session_date),year=record.session_date.year if record.session_date else None,
        format=record.format,arrival=formatted(arrivals.get(record.id)),arrival_iso=arrivals[record.id].isoformat() if arrivals.get(record.id) else '') for record in records}


def shipment_alert(bundle,today=None):
    from app.return_package import local_today
    from app.routes import argentina_subtract_business_days
    from flask import url_for
    if bundle.deleted or bundle.shipped_at:return None
    today=today or local_today();due=bundle.shipment_date
    if today<argentina_subtract_business_days(due,3):return None
    overdue=today>due
    if overdue:color='red';message=f'Bundle {code(bundle)} should have been shipped by {formatted(due)}'
    elif today==due:color='red';message=f'Bundle {code(bundle)} must be shipped today.'
    else:
        color='yellow' if today>=argentina_subtract_business_days(due,1) else 'green'
        message=f'Bundle {code(bundle)} must be shipped by {formatted(due)}.'
    return dict(id=bundle.id,code=code(bundle),year=bundle.year,date=formatted(due),date_iso=due.isoformat(),color=color,message=message,overdue=overdue,department='LOGISTICS',
        href=url_for('staff.pre_session_control_tower',view='post',session_year=bundle.year,open_digitalisation=bundle.id) if has_request_context() else f'/pre-session-control-tower?view=post&session_year={bundle.year}&open_digitalisation={bundle.id}')


def shipment_alerts(year,today=None):
    bundles=m.DigitalisationBundle.query.filter_by(year=year,deleted=False).filter(m.DigitalisationBundle.shipped_at.is_(None)).all()
    alerts=[value for bundle in bundles if (value:=shipment_alert(bundle,today))]
    return sorted(alerts,key=lambda item:(not item['overdue'],item['date_iso'],item['id']))


@bp.get('/pre-session-control-tower/post/digitalisation-bundling/alerts')
@login_required
def alert_listing():
    from app.routes import require_menu_view
    require_menu_view('pre_session_control_tower')
    try:year=year_value()
    except ValueError as error:return jsonify(ok=False,error=str(error)),400
    return jsonify(ok=True,alerts=shipment_alerts(year))


def bundle_has_pen(bundle):
    return db.session.query(m.ExamSession.id).join(m.DigitalisationBundleSession,m.DigitalisationBundleSession.exam_session_id==m.ExamSession.id).filter(m.DigitalisationBundleSession.bundle_id==bundle.id,m.ExamSession.pen_enabled.is_(True)).first() is not None


def ship_readiness(bundle,members):
    from app.return_package import local_today,presentation as package_presentation
    from app.package_review import presentation as review_presentation
    reasons=[]
    if not all((bundle.exam_set_number,bundle.marking_criteria_l,bundle.marking_criteria_rw)):reasons.append('Configure Exam set number and both marking criteria links before confirming Shipped.')
    if bundle_has_pen(bundle) and not all((bundle.pen_marking_criteria_l,bundle.pen_marking_criteria_rw)):reasons.append('Configure both PEN marking criteria links before confirming Shipped.')
    if not (bundle.shipment_address or '').strip():reasons.append('Configure Shipment address before confirming Shipped.')
    if not members:reasons.append('Add at least one session.')
    if local_today()<bundle.shipment_date:reasons.append('Shipment date has not been reached.')
    for item in members:
        record=db.session.get(m.ExamSession,item['id'])
        package=package_presentation(record,history=False)
        review=review_presentation(record,package['gate']=='UNBLOCKED',False)
        if package['gate']!='UNBLOCKED' or not review['completed']:reasons.append(item['name']+': complete every Return package section and add all modules to this bundle.')
    return reasons


def bundle_data(bundle,members=None):
    if members is None:
        ids=[item.exam_session_id for item in m.DigitalisationBundleSession.query.filter_by(bundle_id=bundle.id).all()]
        records=m.ExamSession.query.filter(m.ExamSession.id.in_(ids)).order_by(m.ExamSession.session_date,m.ExamSession.exam_session_name,m.ExamSession.id).all() if ids else []
        members=list(session_data(records).values())
    from app.package_review import presentation as review_presentation
    members=[dict(item,added_to_bundle=review_presentation(db.session.get(m.ExamSession,item['id']),False,False)['completed']) for item in members]
    latest=max((item['arrival_iso'] for item in members if item['arrival_iso']),default='')
    missing=any(not item['arrival_iso'] for item in members)
    incompatible=any(item['format']!='Onsite' or item['year']!=bundle.year for item in members)
    early=bool(latest and bundle.shipment_date.isoformat()<latest)
    warning='Configure Estimated arrival date for every session in this bundle.' if missing else 'Remove sessions that no longer belong to this Onsite session year.' if incompatible else 'Shipment date is earlier than the latest Estimated arrival date. Update Shipment date.' if early else ''
    revision=hashlib.sha256(json.dumps([bundle.revision,bundle.deleted,str(bundle.shipped_at),bundle.shipment_date.isoformat(),bundle.shipment_address,bundle.exam_set_number,bundle.marking_criteria_l,bundle.marking_criteria_rw,bundle.pen_marking_criteria_l,bundle.pen_marking_criteria_rw,bundle_has_pen(bundle),members],sort_keys=True).encode()).hexdigest()
    ship_reasons=[] if bundle.shipped_at else ship_readiness(bundle,members)
    if warning:ship_reasons.insert(0,warning)
    return dict(has_pen=bundle_has_pen(bundle),pen_marking_criteria_l=bundle.pen_marking_criteria_l,pen_marking_criteria_rw=bundle.pen_marking_criteria_rw,exam_set_number=bundle.exam_set_number,marking_criteria_l=bundle.marking_criteria_l,marking_criteria_rw=bundle.marking_criteria_rw,shipment_address=bundle.shipment_address or '',shipped=bool(bundle.shipped_at),can_ship=not bundle.shipped_at and not ship_reasons,ship_reasons=ship_reasons,id=bundle.id,code=code(bundle),year=bundle.year,shipment_date=formatted(bundle.shipment_date),shipment_iso=bundle.shipment_date.isoformat(),
        minimum_date=formatted(date.fromisoformat(latest)) if latest else '',minimum_iso=latest,needs_review=bool(warning),warning=warning,
        revision=revision,sessions=members)


def state(year):
    from app.routes import user_can_edit,current_action_department
    logistics=bool(has_request_context() and current_action_department()=='LOGISTICS')
    can_edit=bool(has_request_context() and user_can_edit('pre_session_control_tower'))
    records=m.ExamSession.query.filter(m.ExamSession.format=='Onsite',m.ExamSession.session_date>=date(year,1,1),m.ExamSession.session_date<date(year+1,1,1)).order_by(m.ExamSession.session_date,m.ExamSession.exam_session_name,m.ExamSession.id).all()
    own_ids={record.id for record in records}
    memberships={item.exam_session_id:item.bundle_id for item in m.DigitalisationBundleSession.query.filter(m.DigitalisationBundleSession.exam_session_id.in_(own_ids)).all()} if own_ids else {}
    bundles=m.DigitalisationBundle.query.filter(m.DigitalisationBundle.deleted.is_(False),or_(m.DigitalisationBundle.year==year,m.DigitalisationBundle.id.in_(set(memberships.values())))).order_by(m.DigitalisationBundle.number).all()
    links=m.DigitalisationBundleSession.query.filter(m.DigitalisationBundleSession.bundle_id.in_([bundle.id for bundle in bundles])).all() if bundles else []
    member_ids=own_ids|{link.exam_session_id for link in links}
    all_records=m.ExamSession.query.filter(m.ExamSession.id.in_(member_ids)).order_by(m.ExamSession.session_date,m.ExamSession.exam_session_name,m.ExamSession.id).all() if member_ids else []
    data=session_data(all_records)
    by_bundle={bundle.id:{link.exam_session_id for link in links if link.bundle_id==bundle.id} for bundle in bundles}
    known={bundle.id:bundle_data(bundle,[dict(item) for ident,item in data.items() if ident in by_bundle[bundle.id]]) for bundle in bundles}
    sessions=[]
    for record in records:
        item=dict(data[record.id]);owner=known.get(memberships.get(record.id))
        item.update(bundle_id=owner['id'] if owner else None,bundle_code=owner['code'] if owner else '',bundle_shipped=bool(owner and owner['shipped']),bundle_shipment_iso=owner['shipment_iso'] if owner else '',owner_revision=owner['revision'] if owner else '',can_assign=bool(item['arrival_iso'] and not owner))
        sessions.append(item)
    sessions.sort(key=lambda item:item['arrival_iso'] or '9999-12-31')
    return dict(alerts=shipment_alerts(year),year=year,can_edit=can_edit and not logistics,can_confirm_ship=can_edit or logistics,sessions=sessions,bundles=[known[bundle.id] for bundle in bundles if bundle.year==year])


def lock_year(year):
    dialect=db.engine.dialect.name
    if dialect=='sqlite':
        connection=db.session.connection()
        if not connection.connection.driver_connection.in_transaction:connection.exec_driver_sql('BEGIN IMMEDIATE')
        from sqlalchemy.dialects.sqlite import insert
    elif dialect=='postgresql':
        from sqlalchemy.dialects.postgresql import insert
    else:raise ValueError('Digitalisation bundling is not supported by this database.')
    db.session.execute(insert(m.DigitalisationYearCounter).values(year=year,last_number=0).on_conflict_do_nothing(index_elements=['year']))
    return m.DigitalisationYearCounter.query.filter_by(year=year).with_for_update().one()


def audit(bundle,action,**payload):
    db.session.add(m.DigitalisationBundleEvent(bundle_id=bundle.id,action=action,payload=json.dumps(payload,default=str),created_by=session.get('user')))


def validate_shipment(value,records,year):
    members=list(session_data(records).values())
    if any(item['format']!='Onsite' or item['year']!=year for item in members):raise ValueError('Remove sessions that no longer belong to this Onsite session year.')
    if any(not item['arrival_iso'] for item in members):raise ValueError('Configure Estimated arrival date for every selected session before grouping it.')
    latest=max((item['arrival_iso'] for item in members),default='')
    if latest and value.isoformat()<latest:raise ValueError('Shipment date must be on or after '+formatted(date.fromisoformat(latest))+', the latest Estimated arrival date.')


@bp.after_request
def private(response):
    response.headers['Cache-Control']='private, no-store'
    return response


@bp.route('/pre-session-control-tower/post/digitalisation-bundling',methods=['GET','POST'])
@login_required
def manage():
    from app.routes import require_menu_view,require_menu_edit,current_action_department
    require_menu_view('pre_session_control_tower')
    try:year=year_value()
    except ValueError as error:return jsonify(ok=False,error=str(error)),400
    if request.method=='GET':return jsonify(ok=True,state=state(year))
    logistics=current_action_department()=='LOGISTICS'
    if logistics:
        if request.form.get('action')!='ship':return jsonify(ok=False,error='Logistics can only confirm Shipped. Other bundle changes are not permitted.'),403
    else:require_menu_edit('pre_session_control_tower')
    if not validate_csrf():return jsonify(ok=False,error='Security token expired. Reload this page and try again.'),403
    try:
        counter=lock_year(year)
        action=request.form.get('action')
        if action not in {'create','move','remove','date','address','delete','ship','criteria'}:raise ValueError('Select a valid bundling action.')
        request_key=request.form.get('request_key','')
        if request_key and not re.fullmatch(r'[A-Za-z0-9-]{16,100}',request_key):raise ValueError('Invalid bundle creation request.')
        if action=='create' and request_key:
            previous=m.DigitalisationBundleEvent.query.join(m.DigitalisationBundle,m.DigitalisationBundle.id==m.DigitalisationBundleEvent.bundle_id).filter(m.DigitalisationBundle.year==year,m.DigitalisationBundleEvent.action=='create').all()
            if any(json.loads(item.payload).get('request_key')==request_key for item in previous):
                db.session.rollback();return jsonify(ok=True,state=state(year))
        raw=request.form.getlist('session_ids')
        if any(not value.isdigit() for value in raw):raise ValueError('Select valid exam sessions.')
        selected=list(dict.fromkeys(int(value) for value in raw))
        records=m.ExamSession.query.filter(m.ExamSession.id.in_(selected)).order_by(m.ExamSession.id).with_for_update().all() if selected else []
        if len(records)!=len(selected) or action in {'create','move'} and any(record.format!='Onsite' or not record.session_date or record.session_date.year!=year for record in records):
            raise ValueError('Only Onsite sessions from the selected year can be grouped.')
        target_id=request.form.get('bundle_id',type=int)
        if action=='create' and target_id:raise ValueError('A new bundle cannot reference an existing bundle.')
        owners={item.exam_session_id:item for item in m.DigitalisationBundleSession.query.filter(m.DigitalisationBundleSession.exam_session_id.in_(selected)).all()} if selected else {}
        affected=set(item.bundle_id for item in owners.values())
        if target_id:affected.add(target_id)
        locked={item.id:item for item in m.DigitalisationBundle.query.filter(m.DigitalisationBundle.id.in_(affected)).order_by(m.DigitalisationBundle.id).populate_existing().with_for_update().all()} if affected else {}
        try:revisions=json.loads(request.form.get('revisions','{}'))
        except (ValueError,TypeError):raise ValueError('Bundle revisions are invalid.')
        if not isinstance(revisions,dict):raise ValueError('Bundle revisions are invalid.')
        for ident in affected:
            item=locked.get(ident)
            if not item or item.deleted or revisions.get(str(ident))!=bundle_data(item)['revision']:
                db.session.rollback();return jsonify(ok=False,error='Bundle details changed. Review the latest dates and try again.',state=state(year)),409
        if action!='criteria' and any(item.shipped_at for item in locked.values()):raise ValueError('Shipped bundles are locked. Their shipment date and session assignments cannot be changed.')
        target=locked.get(target_id)
        if action!='create' and (not target or target.year!=year):raise ValueError('Select a bundle from the current session year.')
        if action=='ship':
            view=bundle_data(target)
            if not view['can_ship']:raise ValueError(' '.join(view['ship_reasons']))
            if request.form.get('confirmed')!='1':raise ValueError('Reconfirm that this bundle has been shipped.')
            from app.digitalisation_process import create_rows
            create_rows(target)
            from datetime import timezone
            target.shipped_at=datetime.now(timezone.utc);target.shipped_by=session.get('user');target.revision+=1
            audit(target,'shipped',shipment_date=target.shipment_date)
        elif action in {'create','move'}:
            if owners:raise ValueError('Remove assigned sessions from their current bundle before assigning them again.')
            if not selected:raise ValueError('Select at least one session.')
            shipment=parse(request.form.get('shipment_date',''))
            existing_ids=[item.exam_session_id for item in m.DigitalisationBundleSession.query.filter_by(bundle_id=target.id).all()] if target else []
            all_records=m.ExamSession.query.filter(m.ExamSession.id.in_(set(selected)|set(existing_ids))).all()
            validate_shipment(shipment,all_records,year)
            if action=='create':
                highest=db.session.query(func.max(m.DigitalisationBundle.number)).filter_by(year=year).scalar() or 0
                counter.last_number=max(counter.last_number,highest)+1
                target=m.DigitalisationBundle(year=year,number=counter.last_number,shipment_date=shipment,created_by=session.get('user'))
                db.session.add(target);db.session.flush()
                audit(target,'create',code=code(target),shipment_date=shipment,request_key=request_key)
            else:
                target.shipment_date=shipment;target.revision+=1
            changed_sources=set()
            for record in records:
                membership=owners.get(record.id)
                if membership and membership.bundle_id==target.id:continue
                if membership:
                    old=locked[membership.bundle_id];changed_sources.add(old.id)
                    audit(old,'move_out',session_id=record.id,to_bundle=code(target))
                    membership.bundle_id=target.id
                else:db.session.add(m.DigitalisationBundleSession(exam_session_id=record.id,bundle_id=target.id))
            for ident in changed_sources:locked[ident].revision+=1
            audit(target,'group_sessions',session_ids=selected,shipment_date=shipment)
        elif action=='criteria':
            from app.digitalisation_process import safe_url
            if target.shipped_at:
                import secrets
                if not secrets.compare_digest(request.form.get('password','').encode(),b'EditOK'):return jsonify(ok=False,error='A valid authorisation password is required to change a shipped bundle.'),403
            field=request.form.get('field');value=request.form.get('value','').strip()
            if field not in {'exam_set_number','marking_criteria_l','marking_criteria_rw','pen_marking_criteria_l','pen_marking_criteria_rw'}:raise ValueError('Select a valid marking criteria field.')
            if not value or len(value)>(80 if field=='exam_set_number' else 2000):raise ValueError('Complete this marking criteria field with a valid value.')
            if field!='exam_set_number' and not safe_url(value):raise ValueError('Enter a valid http or https marking criteria folder link.')
            audit(target,'criteria',field=field,previous=getattr(target,field),new=value)
            setattr(target,field,value);target.revision+=1
        elif action=='address':
            address=request.form.get('shipment_address','').strip()
            if len(address)>2000:raise ValueError('Shipment address must not exceed 2,000 characters.')
            audit(target,'shipment_address',previous=target.shipment_address,new=address)
            target.shipment_address=address;target.revision+=1
        elif action=='date':
            shipment=parse(request.form.get('shipment_date',''))
            member_ids=[item.exam_session_id for item in m.DigitalisationBundleSession.query.filter_by(bundle_id=target.id).all()]
            validate_shipment(shipment,m.ExamSession.query.filter(m.ExamSession.id.in_(member_ids)).all(),year)
            audit(target,'shipment_date',previous=target.shipment_date,new=shipment)
            target.shipment_date=shipment;target.revision+=1
        elif action=='remove':
            if not selected or any(owners.get(ident) is None or owners[ident].bundle_id!=target.id for ident in selected):raise ValueError('Select sessions that belong to this bundle.')
            for ident in selected:db.session.delete(owners[ident])
            audit(target,'remove_sessions',session_ids=selected);target.revision+=1
        elif action=='delete':
            if request.form.get('confirmed')!='1':raise ValueError('Please reconfirm deletion of this bundle.')
            members=m.DigitalisationBundleSession.query.filter_by(bundle_id=target.id).all()
            audit(target,'delete',session_ids=[item.exam_session_id for item in members])
            for membership in members:db.session.delete(membership)
            target.deleted=True;target.revision+=1
        db.session.commit()
        return jsonify(ok=True,state=state(year))
    except ValueError as error:
        db.session.rollback();return jsonify(ok=False,error=str(error)),400
    except Exception:
        db.session.rollback();current_app.logger.exception('Digitalisation bundling update failed')
        return jsonify(ok=False,error='The bundle could not be saved. Your entries have been kept; please retry.'),500
