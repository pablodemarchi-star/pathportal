"""Onsite return-package receipt and arrival-date follow-up."""
import hashlib
import json
import re
from datetime import date, datetime, timedelta, timezone
from flask import Blueprint, current_app, has_request_context, jsonify, request, session
from sqlalchemy import extract
from app import db, login_required, validate_csrf
from app.models import ExamSession, ExamSessionSinapsisControl, ExamSessionSinapsisEvent
from app.return_arrival import group, bounds, payload as arrival_payload
from app import supervisor_material_return

bp = Blueprint('return_package', __name__)
LOCATIONS = {'Depot', 'Delivery point'}
ACTION_DESCRIPTION = 'Confirm return package arrival with Logistics/Management'
EVENTS = {'return_package_received','return_package_delay','return_estimated_arrival_updated'} | supervisor_material_return.EVENTS


def local_today():
    from app.routes import LOCAL_TZ
    return datetime.now(LOCAL_TZ).date()


def formatted(value):
    return value.strftime('%d/%m/%Y') if value else ''


def parse(value):
    if not re.fullmatch(r'\d{2}/\d{2}/\d{4}', value or ''):
        raise ValueError('Enter a valid date in dd/mm/yyyy format.')
    try:
        return datetime.strptime(value,'%d/%m/%Y').date()
    except ValueError:
        raise ValueError('Enter a valid date in dd/mm/yyyy format.')


def version(members):
    values = [(record.id, record.session_date, peer.return_materials_method if peer else None,
        peer.combined_return_session_ids if peer else [], peer.return_estimated_arrival_date if peer else None,
        peer.return_arrival_year_override if peer else False, peer.return_received_date if peer else None,
        peer.return_received_at if peer else None, peer.return_received_location if peer else None) for record,peer in members]
    return hashlib.sha256(json.dumps(values,default=str,sort_keys=True).encode()).hexdigest()


def presentation(record, today=None, history=True):
    from app.routes import user_can_edit
    from app.submitted_exams import presentation as submitted_presentation, tracking as submitted_tracking
    from app.package_review import presentation as review_presentation,discrepancy_action
    today = today or local_today()
    members = group(record)
    last_exam = max((item.session_date for item,_ in members if item.session_date), default=None)
    estimates = {peer.return_estimated_arrival_date if peer else None for _,peer in members}
    estimate = next(iter(estimates)) if len(estimates)==1 else None
    receipts = {(peer.return_received_date, peer.return_received_location) if peer and peer.return_received_at
        and peer.return_received_location in LOCATIONS else (None, None) for _,peer in members}
    received, location = next(iter(receipts)) if len(receipts)==1 else (None, None)
    after_exam = bool(last_exam and today > last_exam)
    submitted=submitted_tracking(record,today=today,enabled=after_exam)
    gate = 'BLOCKED' if not after_exam else 'UNBLOCKED' if received and estimate and today >= estimate and submitted['completed'] else 'SEMI-UNBLOCKED'
    review=review_presentation(record,gate=='UNBLOCKED',bool(has_request_context() and user_can_edit('pre_session_control_tower')))
    from app.models import ReturnSubmittedExam
    submitted_started=any(item.document_id or item.candidates is not None for item in ReturnSubmittedExam.query.filter_by(exam_session_id=record.id).all())
    from app.models import DigitalisationBundleSession,DigitalisationBundle,DigitalisationAddition
    from app.routes import LOCAL_TZ
    from app.attendance_tracking import aware
    membership=db.session.get(DigitalisationBundleSession,record.id)
    bundle=db.session.get(DigitalisationBundle,membership.bundle_id) if membership else None
    due=bundle.shipment_date if bundle and not bundle.deleted else None
    materials=supervisor_material_return.presentation(members, received, after_exam, due, today,
        bool(has_request_context() and user_can_edit('pre_session_control_tower')))
    total_sections=3+int(materials['applicable'])
    completed_sections=sum([bool(submitted['completed']),bool(received and location),bool(review['completed']),materials['completed']])
    progress='Completed' if completed_sections==total_sections else 'In progress' if submitted_started or received or review['started'] or materials['started'] else 'Not started'
    review_active=bool(gate=='UNBLOCKED' and not review['completed'])
    review_overdue=bool(review_active and due and today>due)
    finished=max((aware(item.added_at) for item in DigitalisationAddition.query.filter_by(exam_session_id=record.id).all()),default=None) if review['completed'] else None
    review_deadline_status=('met' if finished.astimezone(LOCAL_TZ).date()<=due else 'missed') if due and finished else 'overdue' if review_overdue else 'on-track'
    review_action=dict(active=review_active,department='LOGISTICS' if review_active else '',description='Review, sort and prepare return packages for digitalisation',overdue=review_overdue,deadline=formatted(due),deadline_status=review_deadline_status,completed=review['completed'])
    action_due = bool(estimate and today >= estimate and not received)
    overdue = bool(action_due and today > estimate)
    receipt_finished=max((aware(peer.return_received_at) for _,peer in members if peer and peer.return_received_at),default=None) if received else None
    receipt_deadline_status=('met' if receipt_finished.astimezone(LOCAL_TZ).date()<=estimate else 'missed') if estimate and receipt_finished else 'overdue' if overdue else 'on-track'
    receipt_deadline=dict(deadline=formatted(estimate),deadline_status=receipt_deadline_status,completed=bool(received))
    events = []
    control = next((peer for item,peer in members if item.id==record.id),None)
    if history and control:
        events = [{'date':event.created_at.isoformat(), 'by':event.created_by or 'System', 'text':event.note or ''}
            for event in ExamSessionSinapsisEvent.query.filter(ExamSessionSinapsisEvent.sinapsis_control_id==control.id,
                ExamSessionSinapsisEvent.event_type.in_(EVENTS)).order_by(ExamSessionSinapsisEvent.created_at.desc(),ExamSessionSinapsisEvent.id.desc()).all()]
    return dict(id=record.id,name=record.exam_session_name,date=formatted(record.session_date),format=record.format,
        bundle_id=bundle.id if bundle and not bundle.deleted else None,bundle_shipped=bool(bundle and not bundle.deleted and bundle.shipped_at),bundle_shipment_iso=due.isoformat() if due else '',
        progress=progress,completed_sections=completed_sections,total_sections=total_sections,gate=gate,estimated=formatted(estimate),received=formatted(received),received_location=location or '',overdue=overdue,
        can_edit=bool(has_request_context() and user_can_edit('pre_session_control_tower')),
        can_early=bool(after_exam and estimate and not received),
        can_receive=bool(after_exam and action_due), can_delay=bool(after_exam and action_due),
        action_due=action_due, department='ADMIN' if action_due else '', action_description=ACTION_DESCRIPTION if action_due else '', minimum_actual=formatted(last_exam), maximum_actual=formatted(today),
        minimum_delay=formatted(max(today,estimate+timedelta(days=1))) if estimate else '',
        maximum_delay=formatted(date(min(last_exam.year+1,9999),12,31)) if last_exam else '',
        revision=version(members),history=events,
        package_review=review if history else None,
        supervisor_materials=materials,
        discrepancy_action=discrepancy_action(record,today),receipt_deadline=receipt_deadline,review_action=review_action,submitted_action=submitted,
        submitted_exams=submitted_presentation(record,today=today) if history else None,
        sessions=[dict(id=item.id,name=item.exam_session_name,date=formatted(item.session_date)) for item,_ in members],
        message='Set the estimated arrival date in Final checks.' if not estimate else
            'Return package becomes available the day after the last exam session.' if not after_exam else
            'Package received, estimated arrival date reached and submitted exam records completed.' if gate=='UNBLOCKED' else
            'The estimated arrival date has passed. Confirm receipt or update the estimate.' if overdue else
            'Set the estimated arrival date in Final checks.' if not estimate else
            'Receipt is recorded. Complete Submitted exam records in Sinapsis to unlock Return package.' if received and not submitted['completed'] else
            'Receipt is recorded. Waiting for the estimated arrival date.' if received else 'Confirm receipt when the package arrives.')


@bp.after_request
def private(response):
    response.headers['Cache-Control']='private, no-store'
    return response


@bp.get('/pre-session-control-tower/post/return-packages')
@login_required
def listing():
    from app.routes import require_menu_view
    require_menu_view('pre_session_control_tower')
    year=request.args.get('session_year',type=int) or local_today().year
    records=ExamSession.query.filter(ExamSession.format=='Onsite',extract('year',ExamSession.session_date)==year,
        ExamSession.session_date<=local_today()).all()
    return jsonify(ok=True,states=[presentation(record,history=False) for record in records])


@bp.route('/pre-session-control-tower/post/sessions/<int:session_id>/return-package',methods=['GET','POST'])
@login_required
def manage(session_id):
    from app.routes import require_menu_view, require_menu_edit
    require_menu_view('pre_session_control_tower')
    if request.method=='POST':
        require_menu_edit('pre_session_control_tower')
        if not validate_csrf():
            return jsonify(ok=False,error='Security token expired. Reload this page and try again.'),403
        if db.engine.dialect.name=='sqlite':
            connection=db.session.connection()
            if not connection.connection.driver_connection.in_transaction:
                connection.exec_driver_sql('BEGIN IMMEDIATE')
    record=ExamSession.query.filter_by(id=session_id,format='Onsite').first_or_404()
    members=group(record)
    if request.method=='GET':
        return jsonify(ok=True,state=presentation(record))
    db.session.query(ExamSession.id).filter(ExamSession.id.in_([item.id for item,_ in members])).order_by(ExamSession.id).with_for_update().all()
    # Reload after acquiring all group locks so confirmations cannot overwrite a newer edit.
    db.session.expire_all()
    from flask import g
    g.pop('_return_arrival_rows',None)
    members=group(record)
    state=presentation(record)
    if request.form.get('action')=='supervisor_material':
        try:
            supervisor_material_return.save(members,state['supervisor_materials'],request.form)
            db.session.commit()
        except supervisor_material_return.Conflict as error:
            db.session.rollback()
            return jsonify(ok=False,error=str(error),conflict=True),409
        except PermissionError as error:
            db.session.rollback()
            return jsonify(ok=False,error=str(error)),403
        except ValueError as error:
            db.session.rollback()
            return jsonify(ok=False,error=str(error)),400
        except Exception:
            db.session.rollback();current_app.logger.exception('Supervisor material return update failed')
            return jsonify(ok=False,error='The material check could not be saved. Please retry.'),500
        return jsonify(ok=True,state=presentation(record),states=[presentation(item,history=False) for item,_ in group(record)])
    if request.form.get('revision')!=state['revision']:
        return jsonify(ok=False,error='The return details changed. Close and reopen the modal to review the latest information.',conflict=True),409
    today=local_today()
    minimum=max(item.session_date for item,_ in members)
    if today<=minimum:
        return jsonify(ok=False,error='Return package is blocked until the day after the last exam session.'),403
    if not state['estimated']:
        return jsonify(ok=False,error='Set the estimated arrival date in Final checks.'),400
    action=request.form.get('action','')
    try:
        if action in {'early','receive'}:
            location=request.form.get('received_location','')
            if location not in LOCATIONS:
                raise ValueError('Select where the package arrived: Depot or Delivery point.')
            if state['received']:
                raise ValueError('Receipt has already been confirmed.')
            previous=parse(state['estimated']) if state['estimated'] else None
            early=action=='early'
            if early:
                actual=parse(request.form.get('actual_arrival_date',''))
                if not minimum<=actual<=today:
                    raise ValueError(f'Use a receipt date between {formatted(minimum)} and {formatted(today)}, inclusive.')
                if previous and actual>=previous:
                    raise ValueError('For early arrival, use a date before the estimated arrival date. Otherwise select the regular arrival option.')
                if actual.year!=minimum.year and not all(peer and peer.return_arrival_year_override for _,peer in members):
                    raise ValueError('Cross-year estimates must first be authorized by recording a delayed return.')
                if request.form.get('confirm_early')!='1':
                    return jsonify(ok=False,confirmation_required=True,
                        error=f'Confirm early receipt on {formatted(actual)} and change Estimated arrival date from {formatted(previous) or "Not set"} to {formatted(actual)}.'),409
            else:
                if not state['can_receive']:
                    raise ValueError('Regular receipt can only be confirmed on or after the estimated arrival date.')
                actual=today
            for item,peer in members:
                if peer is None:
                    peer=ExamSessionSinapsisControl(exam_session_id=item.id,status='Not reviewed');db.session.add(peer)
                peer.return_received_date=actual
                peer.return_received_at=datetime.now(timezone.utc)
                peer.return_received_by=session.get('user')
                peer.return_received_location=location
                if early:
                    peer.return_estimated_arrival_date=actual
                    # Preserve a previously authorized cross-year delay only when still needed.
                    peer.return_arrival_year_override=bool(peer.return_arrival_year_override and actual.year!=item.session_date.year)
                peer.updated_by=session.get('user')
                note=f'Package received at {location} on {formatted(actual)}.'
                if early: note+=f" Early arrival reconfirmed. Estimated arrival date: {formatted(previous) or 'Not set'} → {formatted(actual)}."
                db.session.add(ExamSessionSinapsisEvent(sinapsis_control=peer,event_type='return_package_received',
                    new_status=peer.status or 'Not reviewed',note=note,created_by=session.get('user')))
        elif action=='delay':
            if not state['can_delay']:
                raise ValueError('A new estimate can only be recorded on or after the estimated arrival date and before receipt is confirmed.')
            estimate=parse(request.form.get('estimated_arrival_date',''))
            previous=parse(state['estimated'])
            if estimate<=previous or estimate<today:
                raise ValueError(f'The new estimate must be later than {formatted(previous)} and on or after {formatted(today)}.')
            start,_=bounds(members)
            if not start:
                raise ValueError('Combined exam sessions must be in the same year. Adjust the combination first.')
            if estimate.year > start.year+1:
                raise ValueError('A delayed estimate must be within the exam session year or the following year.')
            for item,peer in members:
                if peer is None:
                    peer=ExamSessionSinapsisControl(exam_session_id=item.id,status='Not reviewed');db.session.add(peer)
                peer.return_estimated_arrival_date=estimate
                peer.return_arrival_year_override=estimate.year!=item.session_date.year
                peer.updated_by=session.get('user')
                db.session.add(ExamSessionSinapsisEvent(sinapsis_control=peer,event_type='return_package_delay',
                    new_status=peer.status or 'Not reviewed',note=f'Delayed package. Estimated arrival date: {formatted(previous)} → {formatted(estimate)}.',created_by=session.get('user')))
        else:
            raise ValueError('Select a valid return action.')
        db.session.commit()
    except ValueError as error:
        db.session.rollback()
        return jsonify(ok=False,error=str(error)),400
    except Exception:
        db.session.rollback();current_app.logger.exception('Return package update failed')
        return jsonify(ok=False,error='The return update could not be saved. Your entries have been kept; please retry.'),500
    control=ExamSessionSinapsisControl.query.filter_by(exam_session_id=record.id).first()
    return jsonify(ok=True,state=presentation(record),arrival=arrival_payload(record,control),
        states=[presentation(item,history=False) for item,_ in group(record)])
