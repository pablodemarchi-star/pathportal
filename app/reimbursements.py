"""Expense review and immutable payment history, separate from session fee payments."""
import hashlib
import json
import re
import secrets
import uuid
from collections import defaultdict
from datetime import datetime, time, timezone, timedelta
from decimal import Decimal
from flask import Blueprint, Response, abort, current_app, g, jsonify, request, session, url_for, has_request_context
from app import db, login_required, validate_csrf, models as m
from app import attendance_drive as drive
from werkzeug.exceptions import HTTPException

bp=Blueprint('reimbursements',__name__)
FOLDER='1G7HWQVmNsNpjCvbRsh7frTW7uPlRzynR'
PENDING_STATUSES={'Pending','Under review'}


def now():return datetime.now(timezone.utc)

def timestamp(value):return (value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value).isoformat() if value else ''


def person(ref):
    model=m.PotentialEntry if ref.startswith('potential:') else m.AcademicStaff
    return db.session.get(model,int(ref.split(':')[-1]))


def lock_person(ref):
    if db.engine.dialect.name=='sqlite':
        connection=db.session.connection()
        if not connection.connection.driver_connection.in_transaction:connection.exec_driver_sql('BEGIN IMMEDIATE')
    model=m.PotentialEntry if ref.startswith('potential:') else m.AcademicStaff
    model.query.filter_by(id=int(ref.split(':')[-1])).with_for_update().first_or_404()


def eligibility(share,record,existing=None):
    from app.routes import staff_submission_assignment,staff_payment_settings,argentina_subtract_business_days,LOCAL_TZ
    if record.format!='Onsite':return dict(visible=False,allowed=False,reason='Reimbursements are available for onsite sessions only.')
    card=next((card for card in m.StaffLogisticsCard.query.filter_by(person_ref=share.person_ref,active=True,reimbursements_enabled=True).all() if record.id in json.loads(card.session_ids)),None)
    if card is None and existing:card=db.session.get(m.StaffLogisticsCard,existing.card_id)
    if card is None:return dict(visible=False,allowed=False,reason='Reimbursements are not enabled for this session.')
    roles=[];participation=[]
    for submission in share.submissions:
        if submission.exam_session_id!=record.id:continue
        assignment,ref=staff_submission_assignment(record,submission.assignment_type,submission.assignment_id)
        if not assignment or ref!=share.person_ref:continue
        if assignment.participation_status in {'Declined','Cancelled'}:continue
        participation.append(assignment.participation_status)
        label='Remote supervisor' if submission.assignment_type=='supervisor' and assignment.is_remote else submission.assignment_type.replace('_',' ').title()
        if label not in roles:roles.append(label)
    confirmed=bool(participation and all(value=='Confirmed' for value in participation))
    settings=staff_payment_settings()
    due=datetime.combine(argentina_subtract_business_days(settings.next_payment_date,2),time(17),tzinfo=LOCAL_TZ) if settings and settings.next_payment_date else None
    current=now().astimezone(LOCAL_TZ)
    reason=''
    if not confirmed:reason='Confirm your participation before requesting reimbursement.'
    elif current.date()<record.session_date-timedelta(days=1):reason='Reimbursements open the day before the exam session.'
    elif due is None:reason='The payment date has not been configured yet.'
    elif current>due:reason='The reimbursement submission deadline has passed.'
    return dict(visible=True,allowed=not reason,reason=reason,deadline=due.isoformat() if due else '',card_id=card.id,role=', '.join(roles))


def receipt_data(item,token=None):
    document=item.document
    url=url_for('reimbursements.portal_receipt',token=token,receipt_id=item.id) if token else url_for('reimbursements.internal_receipt',receipt_id=item.id)
    return dict(id=item.id,name=item.original_name or document.filename,url=url,preview=url if document.mime_type in {'application/pdf','image/jpeg','image/png','image/gif','image/webp'} else f'https://drive.google.com/file/d/{document.file_id}/preview')


def row_data(item,token=None,share=None):
    from app.routes import LOCAL_TZ
    window=eligibility(share,item.exam_session,item) if share else {}
    editable=item.status in PENDING_STATUSES and not item.paid_at
    review_event=m.StaffReimbursementEvent.query.filter_by(reimbursement_id=item.id,action='under_review').order_by(m.StaffReimbursementEvent.id.desc()).first() if item.status=='Under review' else None
    review_note=json.loads(review_event.payload).get('details',{}).get('note','') if review_event else ''
    submitted=item.submitted_at.replace(tzinfo=timezone.utc) if item.submitted_at.tzinfo is None else item.submitted_at
    return dict(id=item.id,revision=item.revision,person_ref=item.person_ref,staff_name=item.staff_name,role=item.role,session_id=item.exam_session_id,session_name=item.exam_session.exam_session_name,session_date=item.exam_session.session_date.strftime('%d/%m/%Y'),submitted_at=submitted.astimezone(LOCAL_TZ).strftime('%d/%m/%Y %H:%M')+' GMT-3',amount=str(item.amount),currency=item.currency,concept=item.concept,description=item.description,status=item.status,review_note=review_note,rejection_reason=item.rejection_reason,paid=bool(item.paid_at),paid_at=timestamp(item.paid_at),can_edit=bool(editable and window.get('allowed')),can_delete=editable,edit_reason='This expense has already been paid and cannot be edited or deleted.' if item.paid_at else window.get('reason',''),receipts=[receipt_data(receipt,token) for receipt in m.StaffReimbursementReceipt.query.filter_by(reimbursement_id=item.id,removed=False).all()])


def portal_state(share,year):
    items=m.StaffReimbursement.query.filter_by(person_ref=share.person_ref,year=year,deleted=False).order_by(m.StaffReimbursement.submitted_at.desc()).all()
    totals=defaultdict(Decimal)
    for item in items:
        if item.status=='Approved':totals[item.currency]+=item.amount
    windows={submission.exam_session_id:eligibility(share,submission.exam_session) for submission in share.submissions if submission.exam_session and submission.exam_session.session_date.year==year}
    return dict(windows=windows,rows=[row_data(item,share.token,share) for item in items],totals={key:str(value) for key,value in totals.items()})


def counts(year,fee_rows=None):
    active_request=request._get_current_object() if has_request_context() else None
    if getattr(g,'_reimbursement_counts_request',None) is not active_request:
        g._reimbursement_counts={};g._reimbursement_counts_request=active_request
    cache=getattr(g,'_reimbursement_counts',{}) if active_request else {}
    if year in cache and fee_rows is None:return cache[year]
    from app.routes import build_staff_payment_rows
    fees=fee_rows if fee_rows is not None else build_staff_payment_rows(year)
    values=dict(fees=sum(not row['payment_completed'] for row in fees),approval=m.StaffReimbursement.query.filter_by(year=year,deleted=False).filter(m.StaffReimbursement.status.in_(PENDING_STATUSES)).count(),payments=m.StaffReimbursementPayment.query.filter_by(year=year,active=True,completed_at=None).count())
    values['total']=sum(values.values());cache[year]=values;g._reimbursement_counts=cache
    return values


def menu_count():
    from app.routes import LOCAL_TZ
    year=request.args.get('session_year',type=int) or now().astimezone(LOCAL_TZ).year
    return counts(year)['total']


def payment_data(batch):
    items=m.StaffReimbursementPaymentItem.query.filter_by(payment_id=batch.id,active=True).order_by(m.StaffReimbursementPaymentItem.id).all()
    owner=person(batch.person_ref)
    return dict(id=batch.id,revision=batch.revision,staff_name=batch.staff_name if batch.completed_at else owner.full_name if owner else 'Staff member',account_id=(batch.account_id if batch.completed_at else getattr(owner,'account_id','')) or '—',currency=batch.currency,status='Completed' if batch.completed_at else 'Pending',total=str(sum((item.amount for item in items),Decimal(0))),completed_at=timestamp(batch.completed_at),items=[dict(id=item.reimbursement_id,revision=item.reimbursement.revision,session_name=item.session_name,concept=item.concept,amount=str(item.amount),currency=batch.currency,current_status=item.reimbursement.status) for item in items])


def internal_state(year):
    items=m.StaffReimbursement.query.filter_by(year=year,deleted=False).order_by(m.StaffReimbursement.submitted_at).all()
    groups={};rejected=[]
    for item in items:
        if item.status=='Rejected':rejected.append(row_data(item));continue
        if item.status not in PENDING_STATUSES:continue
        group=groups.setdefault((item.person_ref,item.exam_session_id),dict(staff_name=item.staff_name,role=item.role,session_name=item.exam_session.exam_session_name,session_date=item.exam_session.session_date.strftime('%d/%m/%Y'),items=[]))
        group['items'].append(row_data(item))
    payments=[payment_data(batch) for batch in m.StaffReimbursementPayment.query.filter_by(year=year,active=True).order_by(m.StaffReimbursementPayment.completed_at.isnot(None),m.StaffReimbursementPayment.id).all()]
    totals=defaultdict(Decimal)
    for batch in payments:
        for item in batch['items']:
            if item['current_status']=='Approved':totals[batch['currency']]+=Decimal(item['amount'])
    return dict(approval=list(groups.values()),rejected=rejected,payments=payments,totals={key:str(value) for key,value in totals.items()},items_count=sum(sum(item['current_status']=='Approved' for item in batch['items']) for batch in payments),counts=counts(year))


def check_csrf():
    if not validate_csrf():abort(403,description='Security token expired. Reload and try again.')


def fingerprint():
    if hasattr(g,'_reimbursement_fingerprint'):return g._reimbursement_fingerprint
    fields={key:request.form.getlist(key) for key in request.form if key not in {'password','csrf_token','revision','request_key'}}
    files=[]
    for file in request.files.getlist('receipts'):
        digest=hashlib.sha256()
        while True:
            part=file.stream.read(1024*1024)
            if not part:break
            digest.update(part)
        file.stream.seek(0);files.append([file.filename,digest.hexdigest()])
    g._reimbursement_fingerprint=hashlib.sha256(json.dumps([request.path,fields,files],sort_keys=True).encode()).hexdigest()
    return g._reimbursement_fingerprint


def replay(ref):
    key=request.form.get('request_key','')
    if not key or len(key)>100:raise ValueError('A valid request identifier is required.')
    previous=m.StaffReimbursementEvent.query.filter_by(request_key=key).first()
    if previous:
        if previous.person_ref!=ref or json.loads(previous.payload).get('fingerprint')!=fingerprint():raise ValueError('This request identifier has already been used.')
        return True
    return False


def audit(ref,action,item=None,extra=None):
    payload=dict(fingerprint=fingerprint(),details=extra or {})
    if item:payload['record']=dict(amount=str(item.amount),currency=item.currency,concept=item.concept,description=item.description,status=item.status,rejection_reason=item.rejection_reason,paid_at=str(item.paid_at))
    db.session.add(m.StaffReimbursementEvent(person_ref=ref,reimbursement_id=item.id if item else None,action=action,request_key=request.form['request_key'],payload=json.dumps(payload),actor=session.get('user') or 'Staff portal'))


def require_revision(record):
    if request.form.get('revision',type=int)!=record.revision:abort(409,description='This record changed. Refresh the view before retrying.')


def validate_values():
    from app.routes import FEE_CURRENCY_OPTIONS
    amount=request.form.get('amount','').strip();currency=request.form.get('currency','ARS')
    concept=request.form.get('concept','').strip();description=request.form.get('description','').strip()
    if not re.fullmatch(r'\d{1,14}(?:\.\d{1,2})?',amount) or Decimal(amount)<=0:raise ValueError('Amount must be positive. Use a dot for decimals and no thousands separators (maximum 2 decimals).')
    if currency not in FEE_CURRENCY_OPTIONS:raise ValueError('Select a valid currency.')
    if not concept or len(concept.split())>10 or len(concept)>300:raise ValueError('Concept is required and must contain at most 10 words.')
    if len(description.split())>20 or len(description)>1000:raise ValueError('Description is optional and must contain at most 20 words.')
    return dict(amount=Decimal(amount),currency=currency,concept=concept,description=description)


@bp.errorhandler(HTTPException)
def http_error(error):
    return jsonify(ok=False,error=error.description),error.code


@bp.after_request
def private(response):
    response.headers['Cache-Control']='private, no-store';response.headers['Referrer-Policy']='no-referrer'
    return response


@bp.get('/my-exam-sessions/<token>/reimbursements')
def portal_data(token):
    share=m.StaffExamSessionsShare.query.filter_by(token=token).first_or_404()
    return jsonify(ok=True,state=portal_state(share,request.args.get('year',type=int) or now().year))


@bp.post('/my-exam-sessions/<token>/reimbursements')
def portal_update(token):
    check_csrf();share=m.StaffExamSessionsShare.query.filter_by(token=token).first_or_404()
    uploaded=[];trashed=[]
    try:
        lock_person(share.person_ref)
        item=m.StaffReimbursement.query.filter_by(id=request.form.get('id'),person_ref=share.person_ref).populate_existing().with_for_update().first() if request.form.get('id') else None
        if request.form.get('id') and not item:abort(404)
        record=item.exam_session if item else db.get_or_404(m.ExamSession,request.form.get('session_id',type=int))
        if replay(share.person_ref):return jsonify(ok=True,state=portal_state(share,record.session_date.year))
        if item:
            if item.deleted:abort(409,description='This submission was already deleted.')
            require_revision(item)
            if item.status not in PENDING_STATUSES or item.paid_at:abort(403,description='Only unpaid expenses Pending or Under review can be edited or deleted.')
        action=request.form.get('action')
        if action=='delete':
            if not item or request.form.get('confirmed')!='1':raise ValueError('Reconfirm deletion of this submission.')
            for receipt in m.StaffReimbursementReceipt.query.filter_by(reimbursement_id=item.id,removed=False):
                trashed.append(receipt.document_id);drive.trash(receipt.document_id);receipt.removed=True
            item.deleted=True
        elif action=='save':
            window=eligibility(share,record,item)
            if not window.get('allowed'):abort(403,description=window['reason'])
            values=validate_values()
            files=[file for file in request.files.getlist('receipts') if file.filename]
            previous=m.StaffReimbursementReceipt.query.filter_by(reimbursement_id=item.id,removed=False).all() if item else []
            remove=set(request.form.getlist('remove_receipts'))
            if not remove.issubset({receipt.id for receipt in previous}):raise ValueError('Select receipts belonging to this submission.')
            if len(previous)-len(remove)+len(files)<1:raise ValueError('Upload at least one receipt.')
            if not item:
                item=m.StaffReimbursement(id=str(uuid.uuid4()),person_ref=share.person_ref,staff_name=person(share.person_ref).full_name,exam_session_id=record.id,card_id=window['card_id'],role=window['role'],year=record.session_date.year,**values)
                db.session.add(item);db.session.flush()
            else:
                for key,value in values.items():setattr(item,key,value)
            number=m.StaffReimbursementReceipt.query.filter_by(reimbursement_id=item.id).count()
            for file in files:
                number+=1;original=(file.filename or '').replace('\\','/').split('/')[-1][:500]
                document=drive.upload(file,FOLDER,f'Reimbursement - {item.staff_name} - {item.concept} - {item.id[:8]} - {number}');uploaded.append(document.file_id)
                db.session.add(m.StaffReimbursementReceipt(id=str(uuid.uuid4()),reimbursement_id=item.id,document=document,original_name=original))
            for receipt in previous:
                if receipt.id in remove:trashed.append(receipt.document_id);drive.trash(receipt.document_id);receipt.removed=True
        else:raise ValueError('Select a valid submission action.')
        item.revision+=1;audit(share.person_ref,action,item);db.session.commit()
        return jsonify(ok=True,state=portal_state(share,record.session_date.year))
    except Exception as error:
        db.session.rollback()
        for ident in trashed:
            try:drive.trash(ident,False)
            except Exception:current_app.logger.exception('Receipt restoration required')
        for ident in uploaded:
            try:drive.trash(ident)
            except Exception:current_app.logger.exception('Receipt cleanup required')
        return failure(error)


def failure(error):
    from werkzeug.exceptions import HTTPException
    if isinstance(error,HTTPException):return jsonify(ok=False,error=error.description),error.code
    if isinstance(error,ValueError):return jsonify(ok=False,error=str(error)),400
    current_app.logger.exception('Reimbursement update failed')
    return jsonify(ok=False,error='The change could not be saved. Your previous records have been kept; please retry.'),500


@bp.get('/staff-payments/reimbursements/data')
@login_required
def data():
    from app.routes import require_menu_view
    require_menu_view('staff_payments')
    year=request.args.get('year',type=int) or now().year
    return jsonify(ok=True,state=internal_state(year))


@bp.get('/staff-payments/reimbursements/export.xlsx')
@login_required
def export_payments():
    from app.routes import require_menu_view
    from app.reimbursement_export import build_reimbursement_payment_export
    require_menu_view('staff_payments')
    year = request.args.get('session_year', type=int)
    if year is None or not m.ExamSessionYear.query.filter_by(year=year).first():
        abort(400, description='Select an available payment year before downloading.')
    batches = m.StaffReimbursementPayment.query.filter_by(year=year, active=True).order_by(
        m.StaffReimbursementPayment.completed_at.isnot(None), m.StaffReimbursementPayment.id).all()
    workbook = build_reimbursement_payment_export(payment_data(batch) for batch in batches)
    return Response(workbook,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': f'attachment; filename="reimbursement-payments-{year}.xlsx"'})


@bp.get('/staff-payments/reimbursements/counts')
@login_required
def count_data():
    from app.routes import require_menu_view
    require_menu_view('staff_payments')
    return jsonify(ok=True,counts=counts(request.args.get('year',type=int) or now().year))


@bp.post('/staff-payments/reimbursements/<item_id>')
@login_required
def review(item_id):
    from app.routes import require_menu_edit
    require_menu_edit('staff_payments');check_csrf()
    try:
        ref=db.get_or_404(m.StaffReimbursement,item_id).person_ref;lock_person(ref)
        item=m.StaffReimbursement.query.filter_by(id=item_id,deleted=False).populate_existing().with_for_update().first_or_404()
        if replay(ref):return jsonify(ok=True,state=internal_state(item.year))
        require_revision(item);action=request.form.get('action');note=None
        if action=='under_review':
            if item.status!='Pending':abort(409,description='Only pending expenses Pending can be marked Under review.')
            note=request.form.get('note','').strip()
            if len(note)>10000:raise ValueError('Review note must not exceed 10,000 characters.')
            item.status='Under review'
        elif action in {'approve','reject'}:
            if item.status not in PENDING_STATUSES:abort(409,description='This submission has already been reviewed.')
            if action=='reject':
                reason=request.form.get('reason','').strip()
                if not reason or len(reason)>10000:raise ValueError('A rejection reason is required (maximum 10,000 characters).')
                item.status='Rejected';item.rejection_reason=reason
            else:
                item.status='Approved';item.rejection_reason=''
                if not item.paid_at:
                    batch=m.StaffReimbursementPayment.query.filter_by(person_ref=ref,year=item.year,currency=item.currency,active=True,completed_at=None).with_for_update().first()
                    if batch is None:
                        batch=m.StaffReimbursementPayment(id=str(uuid.uuid4()),person_ref=ref,year=item.year,currency=item.currency);db.session.add(batch);db.session.flush()
                    batch.revision+=1
                    db.session.add(m.StaffReimbursementPaymentItem(payment_id=batch.id,reimbursement_id=item.id,amount=item.amount,concept=item.concept,session_name=item.exam_session.exam_session_name))
        elif action=='reset':
            if item.status not in {'Approved','Rejected'}:abort(409,description='This submission is already Pending.')
            if request.form.get('confirmed')!='1':raise ValueError('Reconfirm returning this expense to review.')
            if item.paid_at and not secrets.compare_digest(request.form.get('password','').encode(),b'EditOK'):abort(403,description='EditOK authorisation is required for an expense that has already been paid.')
            if not item.paid_at:
                for linked in m.StaffReimbursementPaymentItem.query.filter_by(reimbursement_id=item.id,active=True).all():
                    linked.active=False;batch=db.session.get(m.StaffReimbursementPayment,linked.payment_id);batch.revision+=1
                    db.session.flush()
                    if not m.StaffReimbursementPaymentItem.query.filter_by(payment_id=batch.id,active=True).count():batch.active=False
            item.status='Pending';item.rejection_reason=''
        else:raise ValueError('Select Approve, Under review, Reject or Reset.')
        item.revision+=1;audit(ref,action,item,extra=dict(note=note) if note is not None else None);db.session.commit();g.pop('_reimbursement_counts',None)
        return jsonify(ok=True,state=internal_state(item.year))
    except Exception as error:db.session.rollback();return failure(error)


@bp.post('/staff-payments/reimbursements/payments/<batch_id>')
@login_required
def pay(batch_id):
    from app.routes import require_menu_edit
    require_menu_edit('staff_payments');check_csrf()
    try:
        ref=db.get_or_404(m.StaffReimbursementPayment,batch_id).person_ref;lock_person(ref)
        batch=m.StaffReimbursementPayment.query.filter_by(id=batch_id,active=True).populate_existing().with_for_update().first_or_404()
        if replay(ref):return jsonify(ok=True,state=internal_state(batch.year))
        require_revision(batch)
        if batch.completed_at:abort(409,description='This payment has already been completed.')
        items=m.StaffReimbursementPaymentItem.query.filter_by(payment_id=batch.id,active=True).all()
        if not items:raise ValueError('There are no approved expenses in this payment.')
        timestamp=now()
        for linked in items:
            item=m.StaffReimbursement.query.filter_by(id=linked.reimbursement_id).populate_existing().with_for_update().one()
            if item.status!='Approved' or item.paid_at or item.deleted:abort(409,description='The approved expenses changed. Refresh before completing payment.')
            item.paid_at=timestamp;item.revision+=1
        batch.staff_name=person(ref).full_name;batch.account_id=getattr(person(ref),'account_id','') or ''
        batch.completed_at=timestamp;batch.completed_by=session.get('user');batch.revision+=1
        audit(ref,'payment',extra=dict(batch_id=batch.id,items=[item.reimbursement_id for item in items],total=str(sum((item.amount for item in items),Decimal(0))),currency=batch.currency))
        db.session.commit();g.pop('_reimbursement_counts',None)
        return jsonify(ok=True,state=internal_state(batch.year))
    except Exception as error:db.session.rollback();return failure(error)


def receipt_response(receipt):
    from app.google_drive import stream_document
    response=stream_document(receipt.document)
    response.headers['Content-Security-Policy']="sandbox allow-downloads; frame-ancestors 'self'"
    if receipt.document.mime_type not in {'application/pdf','image/jpeg','image/png','image/gif','image/webp'}:response.headers['Content-Disposition']=response.headers.get('Content-Disposition','attachment').replace('inline;','attachment;',1)
    return response


@bp.get('/my-exam-sessions/<token>/reimbursements/receipts/<receipt_id>')
def portal_receipt(token,receipt_id):
    share=m.StaffExamSessionsShare.query.filter_by(token=token).first_or_404()
    receipt=m.StaffReimbursementReceipt.query.join(m.StaffReimbursement,m.StaffReimbursement.id==m.StaffReimbursementReceipt.reimbursement_id).filter(m.StaffReimbursementReceipt.id==receipt_id,m.StaffReimbursement.person_ref==share.person_ref,m.StaffReimbursement.deleted.is_(False),m.StaffReimbursementReceipt.removed.is_(False)).first_or_404()
    return receipt_response(receipt)


@bp.get('/staff-payments/reimbursements/receipts/<receipt_id>')
@login_required
def internal_receipt(receipt_id):
    from app.routes import require_menu_view
    require_menu_view('staff_payments')
    return receipt_response(m.StaffReimbursementReceipt.query.filter_by(id=receipt_id,removed=False).first_or_404())
