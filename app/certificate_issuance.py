"""Annual institution groups, independent certificate controls and reviewed Excel imports."""
import io
import json
import re
import secrets
import unicodedata
from datetime import date, datetime, timezone, timedelta
from zipfile import ZipFile, BadZipFile
from xml.etree.ElementTree import ParseError
from flask import Blueprint, abort, current_app, g, jsonify, redirect, render_template, request, session, url_for, send_file
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError
from sqlalchemy.orm import selectinload
from app import db, models as m, validate_csrf
from app import attendance_drive as drive
from app.google_drive import DriveStorageError, stream_document, set_document_trashed, rename_document, DESTINATIONS
from app.certificate_messages import initial_message, notification_kind, notification_message

bp=Blueprint('certificate_issuance',__name__,url_prefix='/certificate-issuance')
MENU='certificate_issuance'
DEPARTMENTS={'Management','Admin','Logistics'}
FOLDER=DESTINATIONS['certificate_shipping_labels']['suggested_id']
CERTIFICATES_RECORD_FOLDER=DESTINATIONS['printed_certificate_records']['suggested_id']
DIGITAL=['Pending','In progress','Released','Institution(s) notified']
PAPER=['Pending','Verified','Issued']
FEES=['Pending','Beneficiary details request sent','Payment scheduled']
DELIVERY={'none':'Does not apply','ceremony':'Ceremony','domestic':'Domestic shipping','international':'International shipping'}
HEADERS=['Institutions','Paper certificates','Digital certificates','Delivery type','Shipping payment required','Registration fees payment required']
CONFIG_FIELDS=('year','paper','digital','delivery','shipping_payment','fees_payment')
_MISSING=object()


def can_access(edit=False):
    from app.routes import user_can_view,user_can_edit,current_user_is_superadmin
    user=getattr(g,'current_user',None)
    if current_user_is_superadmin():return True
    if user and (not user.is_active or user.department not in DEPARTMENTS):return False
    if not user and (session.get('user_id') or session.get('user_department') not in DEPARTMENTS):return False
    return bool(session.get('user') and (user_can_edit(MENU) if edit else user_can_view(MENU)))


def seed_permissions():
    """New menu defaults for eligible existing users; explicit permissions are preserved."""
    existing={row.user_id for row in m.UserMenuPermission.query.filter_by(menu_key=MENU).all()}
    for user in m.User.query.filter(m.User.department.in_(DEPARTMENTS)).all():
        if user.id not in existing:db.session.add(m.UserMenuPermission(user_id=user.id,menu_key=MENU,can_view=True,can_edit=True))
    db.session.commit()


def actor():
    user=getattr(g,'current_user',None)
    return (f'{user.full_name} <{user.email}>' if user else session.get('user','System'))[:250]


def owner():
    return str(session.get('user_id') or session.get('user'))


def log(group,action,detail=''):
    db.session.add(m.CertificateGroupEvent(group_id=group.id,actor=actor(),action=action,detail=detail))


@bp.before_request
def guard():
    if not session.get('user'):return redirect(url_for('login',next=request.url))
    if not can_access(request.method not in {'GET','HEAD','OPTIONS'}):abort(403)
    if request.method=='POST':
        if not validate_csrf():abort(400,description='Security token expired. Reload the page and try again.')
        if db.engine.dialect.name=='sqlite':
            connection=db.session.connection()
            if not connection.connection.driver_connection.in_transaction:connection.exec_driver_sql('BEGIN IMMEDIATE')


@bp.after_request
def private(response):
    response.headers['Cache-Control']='private, no-store'
    return response


@bp.errorhandler(ValueError)
def bad_value(error):
    db.session.rollback();return jsonify(ok=False,error=str(error)),400


@bp.errorhandler(IntegrityError)
@bp.errorhandler(StaleDataError)
def conflict(error):
    db.session.rollback()
    return jsonify(ok=False,error='Another user changed this group or an institution already belongs to a group in this year. Refresh and try again.'),409


@bp.errorhandler(OSError)
def storage_error(error):
    db.session.rollback()
    return jsonify(ok=False,error=str(error) if isinstance(error,DriveStorageError) else 'The Drive operation failed. Nothing was saved. Please try again.'),503


class ConfirmationRequired(Exception):
    pass


@bp.errorhandler(ConfirmationRequired)
def confirmation_required(error):
    db.session.rollback()
    return jsonify(ok=False,requires_confirmation=True,error=str(error)),409


def recess_settings(year,settings=_MISSING):
    if settings is _MISSING:settings=db.session.get(m.CertificateIssuanceSettings,year)
    return (settings.recess_enabled,settings.recess_return_date) if settings else (year==2026,date(2027,1,18) if year==2026 else None)


def notification_config(group):
    return dict(names=[item.name for item in group.institutions],paper=group.paper,
                digital=group.digital if group.digital_decided else None,delivery=group.delivery,
                digital_status=group.digital_status,shipping_status=group.shipping_status)


def notification_text(group,recess=_MISSING):
    if recess is _MISSING:recess=recess_settings(group.year)
    return notification_message(notification_config(group),*recess)


def clear_notification(group,reason):
    if not group.notification_sent_at:return
    group.notification_sent_at=group.notification_sent_by=None
    if group.digital_status=='Institution(s) notified':group.digital_status='Released'
    log(group,'Institution notification Sent confirmation reset',reason)


def reconcile_notification(group,previous,force=False):
    if group.notification_sent_at and (force or previous!=notification_text(group)):
        if request.form.get('confirmed')!='1':
            raise ConfirmationRequired('This change clears the institution notification Sent confirmation. Digital certificates return to Released if still applicable. The PDF and notification history will be preserved. Continue?')
        clear_notification(group,'The notification message or its availability changed.')


def mark_notification(group,sent):
    if sent:
        text=notification_text(group)
        if text is None:raise ValueError('Complete the certificate release and dispatch steps, define Digital certificates and configure the recess date before notifying the institution.')
        if group.notification_sent_at:return
        group.notification_sent_at=datetime.now(timezone.utc);group.notification_sent_by=actor()
        if group.digital and group.digital_decided:group.digital_status='Institution(s) notified'
        log(group,'Institution notification marked sent',text)
    else:clear_notification(group,'Sent confirmation cleared manually.')


def year_value(value):
    try:value=int(value)
    except (TypeError,ValueError):raise ValueError('Choose a valid exam year.')
    if not 2000<=value<=2100:raise ValueError('Choose an exam year between 2000 and 2100.')
    return value


def current_year():
    from app.routes import LOCAL_TZ
    return datetime.now(LOCAL_TZ).year


def normalize(name):return ' '.join(unicodedata.normalize('NFKC',name).split()).casefold()


def names_value(value):
    values=re.split(r'[;\r\n]+',value) if isinstance(value,str) else value
    if not isinstance(values,list):raise ValueError('Enter one or more institution names, separated by semicolons or new lines.')
    result=[' '.join(str(item).split()) for item in values if str(item).strip()]
    if not result:raise ValueError('Enter at least one institution name.')
    if len(result)>20 or any(len(name)>200 for name in result):raise ValueError('Use at most 20 institutions per group and 200 characters per name.')
    if len(' + '.join(result))>440:raise ValueError('Keep the combined institution names within 440 characters so the complete label filename can be saved.')
    if len({normalize(name) for name in result})!=len(result):raise ValueError('An institution appears more than once in this group.')
    return result


def yes_no(value):
    if isinstance(value,bool):return value
    if isinstance(value,str) and value.strip().casefold() in {'yes','no'}:return value.strip().casefold()=='yes'
    raise ValueError('Use Yes or No for certificate and payment options.')


def configuration(data):
    if not isinstance(data,dict):raise ValueError('Invalid group configuration.')
    result={name:yes_no(data.get(name)) for name in ('paper','shipping_payment','fees_payment')}
    digital=data.get('digital')
    result['digital']=None if digital is None or isinstance(digital,str) and digital.strip() in {'','To be determined'} else yes_no(digital)
    result['year']=year_value(data.get('year'))
    result['names']=names_value(data.get('names'))
    result['delivery']=data.get('delivery')
    if result['delivery'] not in DELIVERY:raise ValueError('Choose a delivery type, including Does not apply when appropriate.')
    if result['delivery'] in {'ceremony','none'}:result['shipping_payment']=False
    return result


def check_duplicates(data,exclude=None):
    query=m.CertificateGroupInstitution.query.filter_by(year=data['year']).filter(
        m.CertificateGroupInstitution.normalized_name.in_([normalize(name) for name in data['names']]))
    if exclude is not None:query=query.filter(m.CertificateGroupInstitution.group_id!=exclude)
    found=query.first()
    if found:raise ValueError(f'{found.name} already belongs to a group in {data["year"]}, including archived groups.')


def add_group(data,source='Group created'):
    check_duplicates(data)
    group=m.CertificateInstitutionGroup(**{name:data[name] for name in CONFIG_FIELDS if name!='digital'},
                                      digital=data['digital'] is True,digital_decided=data['digital'] is not None)
    group.institutions=[m.CertificateGroupInstitution(year=data['year'],name=name,normalized_name=normalize(name)) for name in data['names']]
    db.session.add(group);db.session.flush()
    log(group,source,json.dumps(data,ensure_ascii=False))
    return group


def shipping_choices(group):
    if shipping_applicable(group):
        choices=['Pending','Payment and address request sent','Payment received and label issued'] if group.shipping_payment else ['Pending','Address request sent','Label issued']
        return choices+['Dispatched']
    return ['Pending','Dispatched'] if group.paper and group.delivery=='ceremony' else []


def shipping_applicable(group):
    return group.paper and group.delivery in {'domestic','international'}


def request_status(group):
    return 'Payment and address request sent' if group.shipping_payment else 'Address request sent'


def label_status(group):
    return 'Payment received and label issued' if group.shipping_payment else 'Label issued'


def shipping_allowed(group):
    if not shipping_applicable(group):return shipping_choices(group)
    if not group.initial_message_sent_at:return ['Pending']
    allowed=[request_status(group)]
    if group.shipping_status in {request_status(group),label_status(group),'Dispatched'}:allowed.append(label_status(group))
    if group.shipping_status in {label_status(group),'Dispatched'}:allowed.append('Dispatched')
    return list(dict.fromkeys([group.shipping_status,*allowed]))


def fees_allowed(group):
    if not group.fees_payment:return []
    if not group.initial_message_sent_at:return ['Pending']
    allowed=['Beneficiary details request sent']
    if group.fees_status in {'Beneficiary details request sent','Payment scheduled'}:allowed.append('Payment scheduled')
    return list(dict.fromkeys([group.fees_status,*allowed]))


def label_upload_allowed(group):
    return bool(not group.archived and shipping_applicable(group) and group.initial_message_sent_at
                and group.shipping_status in {request_status(group),label_status(group),'Dispatched'})


def sync_message_controls(group,sent,reason):
    changes={}
    if shipping_applicable(group):changes['shipping_status']=request_status(group) if sent else 'Pending'
    if group.fees_payment:changes['fees_status']='Beneficiary details request sent' if sent else 'Pending'
    for field,value in changes.items():
        previous=getattr(group,field)
        if previous!=value:
            setattr(group,field,value)
            log(group,field.replace('_',' ').capitalize(),f'{previous} → {value}. {reason}')


def advanced_message_controls(group):
    return bool(shipping_applicable(group) and group.shipping_status in {label_status(group),'Dispatched'}
                or group.fees_payment and group.fees_status=='Payment scheduled')


def payment_date(year,settings=_MISSING):
    if settings is _MISSING:settings=db.session.get(m.CertificateIssuanceSettings,year)
    return settings.registration_payment_date if settings else date(2027,2,15) if year==2026 else None


def message_config(group):
    return dict(year=group.year,names=[item.name for item in group.institutions],paper=group.paper,
                delivery=group.delivery,shipping_payment=group.shipping_payment,fees_payment=group.fees_payment)


def reset_initial_message(group,reason):
    if group.initial_message_sent_at:
        group.initial_message_sent_at=group.initial_message_sent_by=None
        sync_message_controls(group,False,reason)
        log(group,'Initial message Sent confirmation reset',reason)


def group_data(group,message_payment_date=_MISSING,recess=_MISSING):
    names=[item.name for item in group.institutions]
    if message_payment_date is _MISSING:message_payment_date=payment_date(group.year)
    available=not group.fees_payment or message_payment_date is not None
    if recess is _MISSING:recess=recess_settings(group.year)
    kind=notification_kind(notification_config(group));notification_available=notification_text(group,recess) is not None
    return dict(id=group.id,revision=group.revision,year=group.year,names=names,
        **{name:getattr(group,name) for name in CONFIG_FIELDS if name not in {'year','digital'}},
        digital=group.digital if group.digital_decided else None,
        digital_status=group.digital_status,paper_status=group.paper_status,shipping_status=group.shipping_status,
        fees_status=group.fees_status,shipping_choices=shipping_choices(group),label_status=label_status(group),
        shipping_allowed=shipping_allowed(group),fees_allowed=fees_allowed(group),label_upload_allowed=label_upload_allowed(group),
        ceremony_dates=json.loads(group.ceremony_dates),international_mode=group.international_mode,
        recipient_id=group.recipient_id,recipient_phone=group.recipient_phone,branch_name=group.branch_name,full_address=group.full_address,
        initial_message=dict(sent=bool(group.initial_message_sent_at),sent_at=group.initial_message_sent_at.isoformat()+'Z' if group.initial_message_sent_at and group.initial_message_sent_at.tzinfo is None else group.initial_message_sent_at.isoformat() if group.initial_message_sent_at else None,
            sent_by=group.initial_message_sent_by,available=available,
            reason='' if available else f'Set the Registration fees payment date for {group.year} before copying this message.'),
        notification=dict(visible=bool(kind),available=notification_available,kind=kind,sent=bool(group.notification_sent_at),
            sent_at=group.notification_sent_at.isoformat()+'Z' if group.notification_sent_at and group.notification_sent_at.tzinfo is None else group.notification_sent_at.isoformat() if group.notification_sent_at else None,
            sent_by=group.notification_sent_by,reason='' if notification_available else 'Configure the annual recess return date before copying the notification.'),
        certificates_record=dict(filename=group.certificates_record.filename,url=url_for('certificate_issuance.record_preview',ident=group.id)) if group.certificates_record else None,
        archived=group.archived,label=dict(filename=group.label_document.filename,url=url_for('certificate_issuance.label_preview',ident=group.id)) if group.label_document else None)


def state(year):
    groups=m.CertificateInstitutionGroup.query.options(selectinload(m.CertificateInstitutionGroup.institutions),selectinload(m.CertificateInstitutionGroup.label_document),selectinload(m.CertificateInstitutionGroup.certificates_record)).filter_by(year=year).order_by(m.CertificateInstitutionGroup.id.desc()).all()
    years=sorted({current_year()-1,current_year(),current_year()+1,year,
                  *[value for value, in db.session.query(m.CertificateInstitutionGroup.year).distinct().all()],
                  *[value for value, in db.session.query(m.ExamSessionYear.year).all()]},reverse=True)
    settings=db.session.get(m.CertificateIssuanceSettings,year);scheduled=payment_date(year,settings);recess=recess_settings(year,settings)
    return dict(year=year,years=years,groups=[group_data(group,scheduled,recess) for group in groups],can_edit=can_access(True),
                payment_settings=dict(year=year,payment_date=scheduled.isoformat() if scheduled else '',recess_enabled=recess[0],recess_return_date=recess[1].isoformat() if recess[1] else '',revision=settings.revision if settings else 0),
                digital_choices=DIGITAL,paper_choices=PAPER,fees_choices=FEES,delivery=DELIVERY)


def locked_group(ident):
    group=m.CertificateInstitutionGroup.query.filter_by(id=ident).with_for_update().populate_existing().first_or_404()
    if str(request.form.get('revision'))!=str(group.revision):raise ValueError('This group changed in another window. Refresh before saving.')
    return group


def touch(group):group.revision+=1


@bp.get('')
def index():
    year=year_value(request.args.get('year',current_year()))
    return render_template('certificate_issuance.html',initial=state(year),csrf_token=session.setdefault('csrf_token',secrets.token_urlsafe(32)))


@bp.get('/data')
def listing():return jsonify(ok=True,state=state(year_value(request.args.get('year',current_year()))))


@bp.get('/groups/<int:ident>/initial-message')
def initial_message_view(ident):
    group=db.get_or_404(m.CertificateInstitutionGroup,ident)
    text=initial_message(message_config(group),payment_date(group.year))
    if text is None:raise ValueError(f'Set the Registration fees payment date for {group.year} before copying this message.')
    return jsonify(ok=True,message=text,group=group_data(group))


@bp.get('/groups/<int:ident>/notification')
def notification_view(ident):
    group=db.get_or_404(m.CertificateInstitutionGroup,ident)
    text=notification_text(group)
    if text is None:raise ValueError('The institution notification is not available for the current certificate statuses or annual recess settings.')
    return jsonify(ok=True,message=text,group=group_data(group))


@bp.post('/settings/<int:year>')
def update_settings(year):
    year=year_value(year)
    settings=m.CertificateIssuanceSettings.query.filter_by(year=year).with_for_update().populate_existing().first()
    if str(request.form.get('revision'))!=str(settings.revision if settings else 0):raise ValueError('The annual message settings changed in another window. Refresh before saving.')
    raw=request.form.get('payment_date','').strip()
    try:scheduled=date.fromisoformat(raw) if raw else None
    except ValueError:raise ValueError('Choose a valid Registration fees payment date.')
    previous=payment_date(year,settings);old_recess=recess_settings(year,settings)
    enabled=old_recess[0]
    if 'recess_enabled' in request.form:
        if request.form['recess_enabled'] not in {'0','1'}:raise ValueError('Choose whether to include the recess notice.')
        enabled=request.form['recess_enabled']=='1'
    raw_return=request.form.get('recess_return_date',old_recess[1].isoformat() if old_recess[1] else '').strip()
    try:return_date=date.fromisoformat(raw_return) if raw_return else None
    except ValueError:raise ValueError('Choose a valid recess return date.')
    if enabled and return_date is None:raise ValueError('Choose the return date when the recess notice is enabled.')
    new_recess=(enabled,return_date)
    groups=m.CertificateInstitutionGroup.query.filter_by(year=year).with_for_update().all()
    affected=[group for group in groups if previous!=scheduled and group.fees_payment or notification_text(group,old_recess)!=notification_text(group,new_recess)]
    reset_initial=[group for group in affected if previous!=scheduled and group.fees_payment and group.initial_message_sent_at]
    reset_notifications=[group for group in affected if group.notification_sent_at and (group in reset_initial and shipping_applicable(group) or notification_text(group,old_recess)!=notification_text(group,new_recess))]
    if (reset_initial or reset_notifications) and request.form.get('confirmed')!='1':
        raise ConfirmationRequired(f'Annual message changes clear {len(reset_initial)} initial message Sent confirmation(s) and their delivery/Registration fees controls, and {len(reset_notifications)} institution notification Sent confirmation(s). PDFs, history and Paper certificates progress will be preserved. Notified digital certificates return to Released. Continue?')
    if settings is None:
        settings=m.CertificateIssuanceSettings(year=year);db.session.add(settings)
    else:settings.revision+=1
    settings.registration_payment_date=scheduled;settings.recess_enabled=enabled;settings.recess_return_date=return_date
    settings.updated_by=actor();settings.updated_at=datetime.now(timezone.utc)
    detail=f'Annual message settings updated. Payment date: {previous} → {scheduled}. Recess: {old_recess} → {new_recess}.'
    for group in affected:
        if group in reset_initial:reset_initial_message(group,detail)
        if group in reset_notifications:clear_notification(group,detail)
        log(group,'Annual message settings updated',detail);touch(group)
    db.session.commit()
    return jsonify(ok=True,reset_count=len(reset_initial)+len(reset_notifications),state=state(year))


@bp.post('/groups')
def create():
    data=configuration(json.loads(request.form.get('data','{}')))
    group=add_group(data);db.session.commit()
    return jsonify(ok=True,group=group_data(group))


@bp.post('/groups/<int:ident>')
def update(ident):
    group=locked_group(ident)
    if group.archived:raise ValueError('Restore the group before editing its configuration.')
    data=configuration(json.loads(request.form.get('data','{}')))
    check_duplicates(data,exclude=group.id)
    old={name:getattr(group,name) for name in CONFIG_FIELDS};old['names']=[item.name for item in group.institutions]
    if not group.digital_decided:old['digital']=None
    changed={key for key in data if data[key]!=old[key]}
    message_changed=bool(changed & {'names','year'}) or initial_message(old,payment_date(old['year']))!=initial_message(data,payment_date(data['year']))
    clear_label=bool(group.label_file_id and changed & {'names','year','delivery','shipping_payment','paper'})
    clear_record=bool(group.certificates_record_file_id and not data['paper'])
    rename_record=bool(group.certificates_record_file_id and data['paper'] and 'names' in changed)
    resets=[]
    if clear_record:resets.append('Certificates record (the existing PDF will be moved to the Drive trash)')
    if 'digital' in changed and group.digital_decided and group.digital and group.digital_status!='Pending':resets.append('Digital certificates')
    if 'paper' in changed:resets.append('Paper certificates')
    if changed & {'delivery','shipping_payment','paper'}:resets.append('Delivery controls')
    if 'fees_payment' in changed:resets.append('Registration fees payment')
    if clear_label:resets.append('Shipping label (the existing PDF will be moved to the Drive trash)')
    if group.initial_message_sent_at and message_changed:resets.append('Initial message Sent confirmation and its delivery/Registration fees controls')
    notification_reset=bool(group.notification_sent_at and (changed & {'names','year','paper','digital','delivery'} or group.initial_message_sent_at and message_changed or clear_label))
    if notification_reset:resets.append('Institution notification Sent confirmation (notified digital certificates return to Released)')
    if resets and request.form.get('confirmed')!='1':
        return jsonify(ok=False,requires_confirmation=True,error='Updating this configuration resets: '+', '.join(resets)+'. History will be preserved.'),409
    trashed=[];renamed=[]
    try:
        if clear_label:
            old_document=group.label_document
            set_document_trashed(old_document.file_id,True);trashed.append(old_document.file_id)
            group.label_document=None;db.session.delete(old_document)
        if clear_record:
            document=group.certificates_record
            set_document_trashed(document.file_id,True);trashed.append(document.file_id)
            log(group,'Certificates record removed',document.filename+' · moved to Drive trash because Paper certificates was disabled')
            group.certificates_record=None;db.session.delete(document)
        elif rename_record:
            document=group.certificates_record;filename=record_filename(data['names'])
            renamed.append((document.file_id,document.filename));rename_document(document.file_id,filename)
            log(group,'Certificates record renamed',document.filename+' → '+filename);document.filename=filename
        for name in CONFIG_FIELDS:
            if name!='digital':setattr(group,name,data[name])
        group.digital=data['digital'] is True;group.digital_decided=data['digital'] is not None
        if 'names' in changed or 'year' in changed:
            group.institutions.clear();db.session.flush()
            group.institutions=[m.CertificateGroupInstitution(year=data['year'],name=name,normalized_name=normalize(name)) for name in data['names']]
        if 'digital' in changed:group.digital_status='Pending'
        if 'paper' in changed:group.paper_status='Pending'
        if changed & {'delivery','shipping_payment','paper'} or clear_label:group.shipping_status='Pending'
        if 'delivery' in changed:
            group.ceremony_dates='[]';group.international_mode=group.recipient_id=group.recipient_phone=group.branch_name=group.full_address=''
        if 'fees_payment' in changed:group.fees_status='Pending'
        if message_changed:reset_initial_message(group,'The group configuration changed the initial message.')
        if notification_reset:clear_notification(group,'The institution group configuration changed.')
        touch(group);log(group,'Configuration updated',json.dumps(dict(before=old,after=data,resets=resets),ensure_ascii=False));db.session.commit()
    except Exception:
        db.session.rollback()
        restore_record_changes(trashed,renamed)
        raise
    return jsonify(ok=True,group=group_data(group))


def restore(file_id):
    try:set_document_trashed(file_id,False)
    except OSError:
        current_app.logger.exception('Certificate label restoration failed after a rolled-back update: %s',file_id)
        raise DriveStorageError('The change was not saved, but Drive could not restore the previous label. Contact Administration to check the Drive trash.')


def record_filename(names):
    return ' + '.join(names)+' - Printed certificates record.pdf'


def restore_record_changes(trashed,renamed=()):
    failed=False
    for file_id in reversed(trashed):
        try:restore(file_id)
        except OSError:failed=True
    for file_id,filename in reversed(renamed):
        try:rename_document(file_id,filename)
        except OSError:
            failed=True;current_app.logger.exception('Could not restore certificate record filename: %s',file_id)
    if failed:raise DriveStorageError('The change was not saved, but a Drive file could not be restored. Contact Administration to check the Drive trash and filenames.')


@bp.post('/groups/<int:ident>/control')
def control(ident):
    group=locked_group(ident);action=request.form.get('action')
    if group.archived and action!='archive':raise ValueError('Restore the group before updating its controls.')
    previous_notification=notification_text(group);record_to_remove=None
    if action=='notification_sent':
        value=request.form.get('value')
        if value not in {'0','1'}:raise ValueError('Choose Sent or not sent.')
        mark_notification(group,value=='1')
    elif action=='initial_message_sent':
        value=request.form.get('value')
        if value not in {'0','1'}:raise ValueError('Choose Sent or not sent.')
        if value=='1' and group.initial_message_sent_at:return jsonify(ok=True,group=group_data(group))
        text=initial_message(message_config(group),payment_date(group.year))
        if value=='1' and text is None:raise ValueError(f'Set the Registration fees payment date for {group.year} before marking the message Sent.')
        if advanced_message_controls(group) and request.form.get('confirmed')!='1':
            return jsonify(ok=False,requires_confirmation=True,error=('Unchecking Sent resets delivery and Registration fees controls to Pending, even if a label was issued, certificates were dispatched or payment was scheduled. The PDF and history will be preserved.' if value=='0' else 'Marking Sent restarts the delivery and Registration fees request steps. The PDF and history will be preserved.')),409
        group.initial_message_sent_at=datetime.now(timezone.utc) if value=='1' else None
        group.initial_message_sent_by=actor() if value=='1' else None
        sync_message_controls(group,value=='1','Initial message marked sent.' if value=='1' else 'Sent confirmation cleared manually.')
        log(group,'Initial message marked sent' if value=='1' else 'Initial message marked not sent',text if value=='1' else 'Sent confirmation cleared manually.')
    elif action in {'digital_status','paper_status','shipping_status','fees_status'}:
        value=request.form.get('value')
        allowed={'digital_status':DIGITAL if group.digital and group.digital_decided else [],'paper_status':PAPER if group.paper else [],
                 'shipping_status':shipping_choices(group),'fees_status':FEES if group.fees_payment else []}[action]
        if value not in allowed:raise ValueError('This status does not apply to the group configuration.')
        if action=='shipping_status' and value not in shipping_allowed(group):
            raise ValueError('Mark Sent to request shipping details, then complete each previous delivery step. Return to Pending by unchecking Sent.')
        if action=='fees_status' and value not in fees_allowed(group):
            raise ValueError('Mark Sent to request beneficiary details before scheduling payment. Return to Pending by unchecking Sent.')
        if action=='shipping_status' and shipping_applicable(group) and value in {label_status(group),'Dispatched'} and not group.label_file_id:
            raise ValueError('Upload the PDF label before completing this step.')
        if action=='paper_status':
            if value=='Issued' and not group.certificates_record_file_id:raise ValueError('Upload the certificates record PDF before marking Paper certificates Issued.')
            if value!='Issued' and group.certificates_record_file_id:record_to_remove=group.certificates_record
        previous=getattr(group,action)
        if action=='digital_status' and value=='Institution(s) notified':mark_notification(group,True)
        else:setattr(group,action,value)
        log(group,action.replace('_',' ').capitalize(),f'{previous} → {value}')
    elif action=='ceremony':
        if group.delivery!='ceremony':raise ValueError('This group does not use ceremony delivery.')
        rows=json.loads(request.form.get('data','[]'))
        if not isinstance(rows,list) or len(rows)>3:raise ValueError('Enter up to three agreed ceremony dates.')
        from app.routes import LOCAL_TZ
        dates=[]
        for row in rows:
            if not isinstance(row,dict):raise ValueError('Enter valid ceremony dates and times.')
            try:date_value=datetime.strptime(row.get('date','')+' '+row.get('time',''),'%d/%m/%Y %H:%M').replace(tzinfo=LOCAL_TZ)
            except (TypeError,ValueError):raise ValueError('Use dd/mm/yyyy and a valid time in GMT-3 for every agreed date.')
            if date_value.isoformat() in dates:raise ValueError('The same ceremony date and time is repeated.')
            dates.append(date_value.isoformat())
        group.ceremony_dates=json.dumps(sorted(dates));log(group,'Ceremony dates updated',group.ceremony_dates)
    elif action=='international':
        if group.delivery!='international':raise ValueError('This group does not use international shipping.')
        data=json.loads(request.form.get('data','{}'))
        if not isinstance(data,dict) or data.get('international_mode') not in {'home','branch'}:raise ValueError('Choose home delivery or a nearby branch.')
        mode=data['international_mode']
        values={key:str(data.get(key,'')).strip() for key in ('recipient_id','recipient_phone','branch_name','full_address')}
        needed=['recipient_id','recipient_phone','branch_name' if mode=='branch' else 'full_address']
        if any(not values[key] for key in needed):raise ValueError('Complete ID, phone and the address or branch name.')
        limits=dict(recipient_id=150,recipient_phone=100,branch_name=300,full_address=700)
        if any(len(values[key])>limits[key] for key in values):raise ValueError('A recipient field is too long.')
        group.international_mode=mode
        for key,value in values.items():setattr(group,key,value if key not in {'branch_name','full_address'} or key==('branch_name' if mode=='branch' else 'full_address') else '')
        log(group,'International recipient details updated','Home delivery' if mode=='home' else 'Nearby branch')
    elif action=='archive':
        group.archived=request.form.get('value')=='1';log(group,'Group archived' if group.archived else 'Group restored')
    else:raise ValueError('Unknown certificate control.')
    if action not in {'notification_sent','archive'}:
        reconcile_notification(group,previous_notification,force=action=='digital_status' and request.form.get('value')!='Institution(s) notified')
    trashed=[]
    try:
        if record_to_remove:
            set_document_trashed(record_to_remove.file_id,True);trashed.append(record_to_remove.file_id)
            log(group,'Certificates record removed',record_to_remove.filename+' · moved to Drive trash after returning Paper certificates to '+group.paper_status)
            group.certificates_record=None;db.session.delete(record_to_remove)
        touch(group);db.session.commit()
    except Exception:
        db.session.rollback();restore_record_changes(trashed);raise
    return jsonify(ok=True,group=group_data(group))


@bp.get('/groups/<int:ident>/history')
def history(ident):
    db.get_or_404(m.CertificateInstitutionGroup,ident)
    events=m.CertificateGroupEvent.query.filter_by(group_id=ident).order_by(m.CertificateGroupEvent.id.desc()).all()
    return jsonify(ok=True,events=[dict(at=item.at.isoformat()+'Z' if item.at.tzinfo is None else item.at.isoformat(),actor=item.actor,action=item.action,detail=item.detail) for item in events])


@bp.get('/groups/<int:ident>/label')
def label_preview(ident):
    group=db.get_or_404(m.CertificateInstitutionGroup,ident)
    if not group.label_document:abort(404)
    response=stream_document(group.label_document)
    response.headers['Content-Security-Policy']="frame-ancestors 'self'; base-uri 'none'"
    return response


@bp.post('/groups/<int:ident>/label')
def label(ident):
    group=locked_group(ident)
    if group.archived or not shipping_applicable(group):raise ValueError('Labels can only be managed for active paper-certificate shipping groups.')
    action=request.form.get('action');old=group.label_document;trashed=None
    if action not in {'upload','delete'}:raise ValueError('Choose upload or delete.')
    try:
        if action=='upload':
            if not label_upload_allowed(group):raise ValueError('Mark Sent and complete the address request step before uploading the PDF label.')
            files=[file for file in request.files.getlist('document') if file.filename]
            if len(files)!=1:raise ValueError('Select exactly one PDF shipping label.')
            file=files[0];file.stream.seek(0,2);size=file.stream.tell();file.stream.seek(0)
            if not file.filename.lower().endswith('.pdf') or file.stream.read(5)!=b'%PDF-' or not 5<size<=20*1024*1024:
                raise ValueError('Choose a valid PDF label up to 20 MB.')
            file.stream.seek(0);file.headers['Content-Type']='application/pdf'
            filename=' + '.join(item.name for item in group.institutions)+f' - Certificate delivery {group.year}'
            document=drive.upload(file,FOLDER,filename)
            if old:set_document_trashed(old.file_id,True);trashed=old.file_id
            group.label_document=document
            if group.shipping_status!='Dispatched':group.shipping_status=label_status(group)
            log(group,'Shipping label replaced' if old else 'Shipping label issued',document.filename)
        else:
            if not old:raise ValueError('No shipping label is attached.')
            set_document_trashed(old.file_id,True);trashed=old.file_id
            group.label_document=None
            if group.shipping_status!='Dispatched':group.shipping_status=request_status(group) if group.initial_message_sent_at else 'Pending'
            log(group,'Shipping label removed',old.filename+' · moved to Drive trash')
        if old:db.session.delete(old)
        touch(group);db.session.commit()
    except Exception:
        db.session.rollback()
        if trashed:restore(trashed)
        raise
    return jsonify(ok=True,group=group_data(group))


@bp.get('/groups/<int:ident>/certificates-record')
def record_preview(ident):
    group=db.get_or_404(m.CertificateInstitutionGroup,ident)
    if not group.certificates_record:abort(404)
    response=stream_document(group.certificates_record)
    response.headers['Content-Security-Policy']="frame-ancestors 'self'; base-uri 'none'"
    return response


@bp.post('/groups/<int:ident>/certificates-record')
def certificates_record(ident):
    group=locked_group(ident)
    if group.archived or not group.paper:raise ValueError('Certificates records can only be managed for active Paper certificates groups.')
    action=request.form.get('action');old=group.certificates_record;trashed=[]
    if action not in {'upload','delete'}:raise ValueError('Choose upload or delete.')
    try:
        if action=='upload':
            files=[file for file in request.files.getlist('document') if file.filename]
            if len(files)!=1:raise ValueError('Select exactly one PDF certificates record.')
            file=files[0];file.stream.seek(0,2);size=file.stream.tell();file.stream.seek(0)
            if not file.filename.lower().endswith('.pdf') or file.stream.read(5)!=b'%PDF-' or not 5<size<=20*1024*1024:
                raise ValueError('Choose a valid PDF certificates record up to 20 MB.')
            file.stream.seek(0);file.headers['Content-Type']='application/pdf';file.filename='record.pdf'
            document=drive.upload(file,CERTIFICATES_RECORD_FOLDER,record_filename([item.name for item in group.institutions])[:-4])
            if old:set_document_trashed(old.file_id,True);trashed.append(old.file_id)
            group.certificates_record=document;previous=group.paper_status;group.paper_status='Issued'
            log(group,'Certificates record replaced' if old else 'Certificates record uploaded',document.filename)
            if previous!='Issued':log(group,'Paper status',previous+' → Issued · certificates record saved to Drive')
        else:
            if not old:raise ValueError('No certificates record is attached.')
            set_document_trashed(old.file_id,True);trashed.append(old.file_id)
            group.certificates_record=None
            if group.paper_status=='Issued':group.paper_status='Verified'
            log(group,'Certificates record removed',old.filename+' · moved to Drive trash. Paper certificates: '+group.paper_status)
        if old:db.session.delete(old)
        touch(group);db.session.commit()
    except Exception:
        db.session.rollback();restore_record_changes(trashed);raise
    return jsonify(ok=True,group=group_data(group))


def workbook_template(year):
    from openpyxl import Workbook
    from openpyxl.styles import Font,PatternFill,Alignment,Border,Side
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.formatting.rule import CellIsRule
    workbook=Workbook();sheet=workbook.active;sheet.title='Groups'
    navy='123E51';teal='DFF4EE';muted='5E7C8B'
    def prepare(ws,title):
        ws.sheet_view.showGridLines=False
        ws.merge_cells('A1:F2');ws['A1']=title;ws['A1'].fill=PatternFill('solid',fgColor=navy);ws['A1'].font=Font(name='Calibri',size=23,bold=True,color='FFFFFF');ws['A1'].alignment=Alignment(vertical='center',indent=1)
        ws.row_dimensions[1].height=25;ws.row_dimensions[2].height=24
        ws.merge_cells('A3:F3');ws['A3']=f'PATH INTERNATIONAL EXAMINATIONS  •  EXAM YEAR {year}';ws['A3'].font=Font(size=11,bold=True,color=muted);ws.row_dimensions[3].height=25
        ws.merge_cells('A4:F4');ws['A4']='One row = one group. Separate institution names with ;  |  Only the Groups sheet is imported.';ws['A4'].font=Font(size=11,color=muted);ws.row_dimensions[4].height=25
        for i,(header,width) in enumerate(zip(HEADERS,[59,23,23,30,28,34]),1):
            cell=ws.cell(6,i,header);cell.fill=PatternFill('solid',fgColor=navy);cell.font=Font(bold=True,color='FFFFFF',size=11);cell.alignment=Alignment(wrap_text=True,vertical='center',indent=1)
            ws.column_dimensions[cell.column_letter].width=width
        ws.row_dimensions[6].height=37;ws.freeze_panes='A7';ws.auto_filter.ref='A6:F406'
        ws.sheet_properties.pageSetUpPr.fitToPage=True;ws.page_setup.orientation='landscape';ws.page_setup.paperSize=ws.PAPERSIZE_A3;ws.page_setup.fitToWidth=1;ws.page_setup.fitToHeight=0;ws.print_title_rows='1:6'
        for row in range(7,407):
            ws.row_dimensions[row].height=34
            for column in range(1,7):
                cell=ws.cell(row,column);cell.fill=PatternFill('solid',fgColor='F1F8F7' if row%2 else 'FFFFFF');cell.font=Font(name='Calibri',size=11,color='234D5D');cell.alignment=Alignment(vertical='center',wrap_text=True,indent=1);cell.border=Border(bottom=Side(style='hair',color='DFEAEF'))
        for ranges,formula in [('B7:B406','"Yes,No"'),('C7:C406','"Yes,No"'),('E7:F406','"Yes,No"'),('D7:D406','"Does not apply,Ceremony,Domestic shipping,International shipping"')]:
            validation=DataValidation(type='list',formula1=formula,allow_blank=ranges=='C7:C406');validation.errorTitle='Choose a listed value';validation.error='Use the dropdown list.';validation.showErrorMessage=True;validation.errorStyle='stop';validation.showInputMessage=True;validation.promptTitle='Group configuration';validation.prompt='Yes / No, or leave blank for To be determined.' if ranges=='C7:C406' else 'Choose the value that applies to every institution in this row.';ws.add_data_validation(validation)
            for span in ranges.split():validation.add(span)
        for span in ['B7:C406','E7:F406']:
            ws.conditional_formatting.add(span,CellIsRule(operator='equal',formula=['"Yes"'],fill=PatternFill('solid',fgColor=teal),font=Font(color='216D60')))
    prepare(sheet,'Certificate issuance | Import template')
    examples=workbook.create_sheet('Examples');prepare(examples,'Example groups | Reference only')
    rows=[['Northfield School; Willow Institute','Yes','Yes','Domestic shipping','Yes','Yes'],['River Academy','No','Yes','Ceremony','No','No'],['Horizon School','Yes','No','International shipping','No','Yes'],['Future digital decision','No',None,'Does not apply','No','No']]
    for row_number,values in enumerate(rows,7):
        for column,value in enumerate(values,1):examples.cell(row_number,column,value)
    instructions=workbook.create_sheet('Instructions',0);instructions.sheet_view.showGridLines=False;instructions.column_dimensions['A'].width=6;instructions.column_dimensions['B'].width=115
    instructions['B2']='Certificate issuance';instructions['B2'].font=Font(size=26,bold=True,color=navy)
    instructions['B3']='Prepare. Preview. Confirm.';instructions['B3'].font=Font(size=16,color='258F86')
    notes=[f'01  Select exam year {year} in Certificate issuance before importing. The selected year is shown in the preview.',
           '02  Fill the Groups sheet from row 7. Keep row 6 headers unchanged. The Examples sheet is not imported.',
           '03  One row creates one group. All institutions on that row share certificate types, delivery and payment controls.',
           '04  Enter names freely. Use semicolons or line breaks between institutions. Do not repeat an institution in the same exam year.',
           '05  Select Yes or No. Digital certificates may be blank: this means To be determined and can be decided later on the group card.',
           '06  Select Does not apply, Ceremony, Domestic shipping or International shipping. No shipping charge applies to Does not apply or Ceremony.',
           '07  Registration fees payment required means paying the institution the total Registration fees collected.',
           '08  After creation, all applicable controls start at Pending. Enter agreed ceremony dates or international recipient details on the cards.',
           '09  Use up to 20 institutions per group, 200 characters per name and 440 combined name characters for full PDF filenames.',
           '10  Upload .xlsx only, up to 10 MB and 1,000 groups. Do not use formulas or change the six columns.',
           '11  Review every group and its institutions in Preview. Invalid rows are blocked; exclude rows you do not want to import.',
           '12  Groups are created only after Confirm import. Existing groups are never overwritten. Archived groups also reserve their names.']
    for index,note in enumerate(notes,5):
        cell=instructions.cell(index,2,note);cell.font=Font(size=12,color='234D5D');cell.alignment=Alignment(wrap_text=True,vertical='center');cell.fill=PatternFill('solid',fgColor=teal if index%2 else 'F4F8FA');instructions.row_dimensions[index].height=46
    workbook.active=0
    output=io.BytesIO();workbook.save(output);output.seek(0);return output


@bp.get('/template.xlsx')
def template():
    year=year_value(request.args.get('year',current_year()))
    return send_file(workbook_template(year),as_attachment=True,download_name=f'Certificate-issuance-template-{year}.xlsx',mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


def parse_workbook(file,year):
    from openpyxl import load_workbook
    from openpyxl.utils.exceptions import InvalidFileException
    if not file or not file.filename.lower().endswith('.xlsx'):raise ValueError('Choose one .xlsx file based on the template.')
    content=file.read(10*1024*1024+1)
    if len(content)>10*1024*1024:raise ValueError('The Excel file must be no larger than 10 MB.')
    try:
        with ZipFile(io.BytesIO(content)) as archive:
            if len(archive.infolist())>2000 or sum(item.file_size for item in archive.infolist())>40*1024*1024:raise ValueError('The workbook is too large to process.')
        workbook=load_workbook(io.BytesIO(content),read_only=True,data_only=False)
    except (BadZipFile,KeyError,OSError,EOFError,InvalidFileException,ParseError):raise ValueError('This file is not a valid Excel workbook.')
    try:
        if 'Groups' not in workbook.sheetnames:raise ValueError('The workbook must contain the Groups sheet from the template.')
        sheet=workbook['Groups']
        if sheet.max_row>1006 or sheet.max_column>6:raise ValueError('Use only the six template columns and at most 1,000 data rows.')
        if [cell.value for cell in next(sheet.iter_rows(min_row=6,max_row=6,max_col=6))]!=HEADERS:raise ValueError('The Groups sheet headers do not match the template. Download a new template.')
        rows=[];seen=set()
        for cells in sheet.iter_rows(min_row=7,max_row=sheet.max_row,max_col=6):
            values=[cell.value for cell in cells]
            if not any(value is not None and str(value).strip() for value in values):continue
            row=dict(row=cells[0].row,values=['' if value is None else str(value) for value in values],errors=[],data=None)
            try:
                if any(cell.data_type=='f' for cell in cells):raise ValueError('Formulas are not allowed. Enter plain values.')
                config=configuration(dict(names=values[0],paper=values[1],digital=values[2],delivery={value:key for key,value in DELIVERY.items()}.get(str(values[3]).strip()),shipping_payment=values[4],fees_payment=values[5],year=year))
                check_duplicates(config)
                keys={normalize(name) for name in config['names']}
                if seen & keys:raise ValueError('An institution on this row also appears in an earlier valid row in this file.')
                seen.update(keys);row['data']=config
            except ValueError as error:row['errors']=[str(error)]
            rows.append(row)
        if not rows:raise ValueError('The Groups sheet contains no institution groups.')
        return rows
    finally:workbook.close()


@bp.post('/imports/preview')
def import_preview():
    year=year_value(request.form.get('year'))
    files=[file for file in request.files.getlist('workbook') if file.filename]
    if len(files)!=1:raise ValueError('Select exactly one Excel workbook.')
    rows=parse_workbook(files[0],year)
    batch=m.CertificateImportBatch(id=secrets.token_urlsafe(32),owner=owner(),year=year,rows_json=json.dumps(rows))
    db.session.add(batch);db.session.commit()
    return jsonify(ok=True,batch=batch.id,year=year,rows=rows)


@bp.post('/imports/confirm')
def import_confirm():
    batch=m.CertificateImportBatch.query.filter_by(id=request.form.get('batch',''),owner=owner()).with_for_update().first_or_404()
    created=batch.created_at if batch.created_at.tzinfo else batch.created_at.replace(tzinfo=timezone.utc)
    if batch.imported_at or datetime.now(timezone.utc)-created>timedelta(hours=1):raise ValueError('This preview has already been imported or expired. Upload the workbook again.')
    selected=json.loads(request.form.get('rows','[]'))
    if not isinstance(selected,list) or any(type(value) is not int for value in selected) or len(set(selected))!=len(selected):raise ValueError('Choose valid preview rows.')
    candidates={row['row']:row for row in json.loads(batch.rows_json)}
    if not selected or any(value not in candidates or candidates[value]['errors'] for value in selected):raise ValueError('Select at least one valid row. Invalid rows cannot be imported.')
    groups=[]
    for number in selected:
        # Revalidate the persisted preview against current groups inside one transaction.
        data=configuration(candidates[number]['data']);group=add_group(data,'Imported from Excel');groups.append(group)
    batch.imported_at=datetime.now(timezone.utc);db.session.commit()
    return jsonify(ok=True,count=len(groups),state=state(batch.year))
