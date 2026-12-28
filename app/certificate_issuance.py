"""Annual institution groups, independent certificate controls and reviewed Excel imports."""
import io
import json
import re
import secrets
import unicodedata
from datetime import datetime, timezone, timedelta
from zipfile import ZipFile, BadZipFile
from xml.etree.ElementTree import ParseError
from flask import Blueprint, abort, current_app, g, jsonify, redirect, render_template, request, session, url_for, send_file
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError
from sqlalchemy.orm import selectinload
from app import db, models as m, validate_csrf
from app import attendance_drive as drive
from app.google_drive import DriveStorageError, stream_document, set_document_trashed

bp=Blueprint('certificate_issuance',__name__,url_prefix='/certificate-issuance')
MENU='certificate_issuance'
DEPARTMENTS={'Management','Admin','Logistics'}
FOLDER='1bzB2g3XWlISXh606AzCQtvKdJPpDvtJD'
DIGITAL=['Pending','In progress','Released','Institution(s) notified']
PAPER=['Pending','Verified','Issued']
FEES=['Pending','Payment information sent','Beneficiary details request sent','Payment scheduled']
DELIVERY={'none':'Does not apply','ceremony':'Ceremony','domestic':'Domestic shipping','international':'International shipping'}
HEADERS=['Institutions','Paper certificates','Digital certificates','Delivery type','Shipping payment required','Registration fees payment required']
CONFIG_FIELDS=('year','paper','digital','delivery','shipping_payment','fees_payment')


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
    if group.delivery=='domestic':
        choices=['Pending','Payment and address request sent','Payment received and label issued'] if group.shipping_payment else ['Pending','Address request sent','Label issued']
        return choices+(['Dispatched'] if group.paper else [])
    return ['Pending','Dispatched'] if group.paper and group.delivery in {'international','ceremony'} else []


def label_status(group):
    return 'Payment received and label issued' if group.shipping_payment else 'Label issued'


def group_data(group):
    names=[item.name for item in group.institutions]
    return dict(id=group.id,revision=group.revision,year=group.year,names=names,
        **{name:getattr(group,name) for name in CONFIG_FIELDS if name not in {'year','digital'}},
        digital=group.digital if group.digital_decided else None,
        digital_status=group.digital_status,paper_status=group.paper_status,shipping_status=group.shipping_status,
        fees_status=group.fees_status,shipping_choices=shipping_choices(group),label_status=label_status(group),
        ceremony_dates=json.loads(group.ceremony_dates),international_mode=group.international_mode,
        recipient_id=group.recipient_id,recipient_phone=group.recipient_phone,branch_name=group.branch_name,full_address=group.full_address,
        archived=group.archived,label=dict(filename=group.label_document.filename,url=url_for('certificate_issuance.label_preview',ident=group.id)) if group.label_document else None)


def state(year):
    groups=m.CertificateInstitutionGroup.query.options(selectinload(m.CertificateInstitutionGroup.institutions),selectinload(m.CertificateInstitutionGroup.label_document)).filter_by(year=year).order_by(m.CertificateInstitutionGroup.id.desc()).all()
    years=sorted({current_year()-1,current_year(),current_year()+1,year,
                  *[value for value, in db.session.query(m.CertificateInstitutionGroup.year).distinct().all()],
                  *[value for value, in db.session.query(m.ExamSessionYear.year).all()]},reverse=True)
    return dict(year=year,years=years,groups=[group_data(group) for group in groups],can_edit=can_access(True),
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
    clear_label=bool(group.label_file_id and changed & {'names','year','delivery','shipping_payment','paper'})
    resets=[]
    if 'digital' in changed and group.digital_decided and group.digital and group.digital_status!='Pending':resets.append('Digital certificates')
    if 'paper' in changed:resets.append('Paper certificates')
    if changed & {'delivery','shipping_payment','paper'}:resets.append('Delivery controls')
    if 'fees_payment' in changed:resets.append('Registration fees payment')
    if clear_label:resets.append('Shipping label (the existing PDF will be moved to the Drive trash)')
    if resets and request.form.get('confirmed')!='1':
        return jsonify(ok=False,requires_confirmation=True,error='Updating this configuration resets: '+', '.join(resets)+'. History will be preserved.'),409
    trashed=None
    try:
        if clear_label:
            old_document=group.label_document
            set_document_trashed(old_document.file_id,True);trashed=old_document.file_id
            group.label_document=None;db.session.delete(old_document)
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
        touch(group);log(group,'Configuration updated',json.dumps(dict(before=old,after=data,resets=resets),ensure_ascii=False));db.session.commit()
    except Exception:
        db.session.rollback()
        if trashed:restore(trashed)
        raise
    return jsonify(ok=True,group=group_data(group))


def restore(file_id):
    try:set_document_trashed(file_id,False)
    except OSError:
        current_app.logger.exception('Certificate label restoration failed after a rolled-back update: %s',file_id)
        raise DriveStorageError('The change was not saved, but Drive could not restore the previous label. Contact Administration to check the Drive trash.')


@bp.post('/groups/<int:ident>/control')
def control(ident):
    group=locked_group(ident);action=request.form.get('action')
    if group.archived and action!='archive':raise ValueError('Restore the group before updating its controls.')
    if action in {'digital_status','paper_status','shipping_status','fees_status'}:
        value=request.form.get('value')
        allowed={'digital_status':DIGITAL if group.digital and group.digital_decided else [],'paper_status':PAPER if group.paper else [],
                 'shipping_status':shipping_choices(group),'fees_status':FEES if group.fees_payment else []}[action]
        if value not in allowed:raise ValueError('This status does not apply to the group configuration.')
        if action=='shipping_status' and group.delivery=='domestic' and value in {label_status(group),'Dispatched'} and not group.label_file_id:
            raise ValueError('Upload the PDF label before completing this step.')
        previous=getattr(group,action);setattr(group,action,value)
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
    touch(group);db.session.commit()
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
    if group.archived or group.delivery!='domestic':raise ValueError('Labels can only be managed for active domestic shipping groups.')
    action=request.form.get('action');old=group.label_document;trashed=None
    if action not in {'upload','delete'}:raise ValueError('Choose upload or delete.')
    try:
        if action=='upload':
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
            if group.shipping_status!='Dispatched':group.shipping_status='Pending'
            log(group,'Shipping label removed',old.filename+' · moved to Drive trash')
        if old:db.session.delete(old)
        touch(group);db.session.commit()
    except Exception:
        db.session.rollback()
        if trashed:restore(trashed)
        raise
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
