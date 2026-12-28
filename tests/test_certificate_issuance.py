"""Certificate groups, permissions, Drive label integrity and reviewed bulk imports."""
import io
import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from openpyxl import load_workbook
from app import db,models as m
from app import certificate_issuance as ci
from app.google_drive import DriveStorageError
from sqlalchemy import text
from sqlalchemy.orm.exc import StaleDataError
from tests import test_google_drive as fixtures


class CertificateIssuanceTest(fixtures.GoogleDriveTest):
    def setUp(self):
        super().setUp()
        self.base='/certificate-issuance'
        self.trash=patch('app.certificate_issuance.set_document_trashed')
        self.trash_mock=self.trash.start();self.addCleanup(self.trash.stop)

    def data(self,**extra):
        values=dict(year=2026,names=['Northfield School','Willow Institute'],paper=True,digital=True,delivery='domestic',shipping_payment=True,fees_payment=True)
        values.update(extra);return values

    def create(self,**extra):
        response=self.client.post(self.base+'/groups',data=dict(csrf_token='test',data=json.dumps(self.data(**extra))))
        self.assertEqual(response.status_code,200,response.get_data(as_text=True));return response.json['group']

    def control(self,group,action,**extra):
        return self.client.post(f'{self.base}/groups/{group["id"]}/control',data=dict(csrf_token='test',revision=group['revision'],action=action,**extra))

    def upload(self,group,content=b'%PDF-test label',**extra):
        return self.client.post(f'{self.base}/groups/{group["id"]}/label',data=dict(csrf_token='test',revision=group['revision'],action='upload',document=(io.BytesIO(content),'label.pdf'),**extra),content_type='multipart/form-data')

    def workbook(self,rows):
        book=load_workbook(ci.workbook_template(2026));sheet=book['Groups']
        for number,values in enumerate(rows,7):
            for index,value in enumerate(values,1):sheet.cell(number,index,value)
        out=io.BytesIO();book.save(out);out.seek(0);return out

    def preview(self,rows):
        response=self.client.post(self.base+'/imports/preview',data=dict(csrf_token='test',year='2026',workbook=(self.workbook(rows),'groups.xlsx')),content_type='multipart/form-data')
        self.assertEqual(response.status_code,200,response.get_data(as_text=True));return response.json

    def confirm(self,batch,rows):
        return self.client.post(self.base+'/imports/confirm',data=dict(csrf_token='test',batch=batch['batch'],rows=json.dumps(rows)))

    def test_creation_defaults_duplicates_year_filter_archive_and_history(self):
        group=self.create()
        self.assertEqual(group['names'],['Northfield School','Willow Institute'])
        for field in ['digital_status','paper_status','shipping_status','fees_status']:self.assertEqual(group[field],'Pending')
        duplicate=self.client.post(self.base+'/groups',data=dict(csrf_token='test',data=json.dumps(self.data(names=['  NORTHFIELD   SCHOOL ']))))
        self.assertEqual(duplicate.status_code,400)
        self.assertEqual(self.control(group,'archive',value='1').status_code,200)
        self.assertEqual(self.client.post(self.base+'/groups',data=dict(csrf_token='test',data=json.dumps(self.data(names=['Northfield School'])))).status_code,400)
        next_year=self.create(year=2027)
        self.assertEqual(next_year['year'],2027)
        listing=self.client.get(self.base+'/data?year=2026').json['state']
        self.assertEqual(len(listing['groups']),1);self.assertTrue(listing['groups'][0]['archived'])
        events=self.client.get(f'{self.base}/groups/{group["id"]}/history').json['events']
        self.assertEqual(events[0]['action'],'Group archived')
        self.assertEqual(self.client.post(self.base+'/groups',data=dict(csrf_token='bad',data=json.dumps(self.data()))).status_code,400)

    def test_statuses_are_configuration_specific_and_revision_checked(self):
        group=self.create(paper=False,shipping_payment=False,fees_payment=False)
        self.assertEqual(group['shipping_choices'],['Pending','Address request sent','Label issued'])
        for action,value in [('paper_status','Issued'),('fees_status','Payment scheduled'),('shipping_status','Payment and address request sent'),('shipping_status','Label issued')]:
            self.assertEqual(self.control(group,action,value=value).status_code,400)
        response=self.control(group,'digital_status',value='Released');self.assertEqual(response.status_code,200)
        self.assertEqual(self.control(group,'digital_status',value='Institution(s) notified').status_code,400,'Stale revisions are rejected')
        fresh=response.json['group'];self.assertEqual(self.control(fresh,'digital_status',value='Institution(s) notified').status_code,200)
        self.assertEqual(self.control(fresh,'digital_status',value='bad').status_code,400)

    def test_dispatch_moves_after_label_and_upload_never_marks_dispatch(self):
        group=self.create(shipping_payment=False)
        self.assertEqual(group['shipping_choices'],['Pending','Address request sent','Label issued','Dispatched'])
        self.assertNotIn('Dispatched',self.client.get(self.base+'/data?year=2026').json['state']['paper_choices'])
        self.assertEqual(self.control(group,'paper_status',value='Dispatched').status_code,400)
        self.assertEqual(self.control(group,'shipping_status',value='Dispatched').status_code,400)
        response=self.upload(group);self.assertEqual(response.status_code,200);group=response.json['group']
        self.assertEqual(group['shipping_status'],'Label issued')
        response=self.control(group,'shipping_status',value='Dispatched');self.assertEqual(response.status_code,200);group=response.json['group']
        self.assertEqual(group['shipping_status'],'Dispatched')
        replaced=self.upload(group);self.assertEqual(replaced.status_code,200)
        self.assertEqual(replaced.json['group']['shipping_status'],'Dispatched','Replacing a PDF must not undo recorded dispatch')
        group=replaced.json['group']
        deleted=self.client.post(f'{self.base}/groups/{group["id"]}/label',data=dict(csrf_token='test',revision=group['revision'],action='delete'))
        self.assertEqual(deleted.status_code,200);self.assertIsNone(deleted.json['group']['label'])
        self.assertEqual(deleted.json['group']['shipping_status'],'Dispatched','Deleting a PDF must not undo an actual dispatch')

    def test_paid_shipping_places_dispatch_after_the_payment_and_label_step(self):
        group=self.create()
        self.assertEqual(group['shipping_choices'],['Pending','Payment and address request sent','Payment received and label issued','Dispatched'])
        self.assertEqual(self.upload(group).json['group']['shipping_status'],'Payment received and label issued')

    def test_legacy_dispatch_is_moved_once_with_history_and_label_preserved(self):
        from app.schema_migrations import migrate_certificate_dispatch
        group=self.upload(self.create()).json['group']
        stored=db.session.get(m.CertificateInstitutionGroup,group['id'])
        label=stored.label_file_id;stored.paper_status='Dispatched';db.session.commit()
        migrate_certificate_dispatch();db.session.refresh(stored)
        self.assertEqual(stored.paper_status,'Issued');self.assertEqual(stored.shipping_status,'Dispatched')
        self.assertEqual(stored.label_file_id,label)
        self.assertEqual(m.CertificateGroupEvent.query.filter_by(action='Dispatch moved to delivery').count(),1)
        stored.shipping_status='Pending';db.session.commit();migrate_certificate_dispatch()
        self.assertEqual(stored.shipping_status,'Pending')
        self.assertEqual(m.CertificateGroupEvent.query.filter_by(action='Dispatch moved to delivery').count(),1)

    def test_undecided_digital_can_be_decided_later_and_no_certificates_are_allowed(self):
        group=self.create(paper=False,digital=None,delivery='none')
        self.assertIsNone(group['digital']);self.assertFalse(group['shipping_payment'])
        self.assertEqual(self.control(group,'digital_status',value='Released').status_code,400)
        path=f'{self.base}/groups/{group["id"]}'
        response=self.client.post(path,data=dict(csrf_token='test',revision=group['revision'],data=json.dumps(self.data(paper=False,digital=True,delivery='none'))))
        self.assertEqual(response.status_code,200,response.get_data(as_text=True))
        group=response.json['group'];self.assertTrue(group['digital']);self.assertEqual(group['digital_status'],'Pending')
        group=self.control(group,'digital_status',value='Released').json['group']
        fields=dict(csrf_token='test',revision=group['revision'],data=json.dumps(self.data(paper=False,digital=False,delivery='none')))
        self.assertEqual(self.client.post(path,data=fields).status_code,409)
        response=self.client.post(path,data={**fields,'confirmed':'1'})
        self.assertEqual(response.status_code,200);group=response.json['group']
        self.assertFalse(group['digital']);self.assertFalse(group['paper']);self.assertEqual(group['digital_status'],'Pending')
        self.assertGreaterEqual(m.CertificateGroupEvent.query.count(),4)

    def test_delivery_does_not_apply_is_independent_of_paper_tracking(self):
        group=self.create(delivery='none')
        self.assertEqual(group['delivery'],'none');self.assertFalse(group['shipping_payment'])
        self.assertEqual(self.control(group,'shipping_status',value='Address request sent').status_code,400)
        self.assertEqual(self.control(group,'ceremony',data='[]').status_code,400)
        self.assertEqual(self.upload(group).status_code,400)
        response=self.control(group,'paper_status',value='Issued')
        self.assertEqual(response.status_code,200);self.assertEqual(response.json['group']['paper_status'],'Issued')

    def test_excel_blank_digital_and_does_not_apply_round_trip(self):
        batch=self.preview([['Undecided school','No',None,'Does not apply','No','No'],['No certificates school','No','No','Does not apply','No','No']])
        self.assertFalse(batch['rows'][0]['errors']);self.assertIsNone(batch['rows'][0]['data']['digital'])
        self.assertEqual(batch['rows'][0]['data']['delivery'],'none');self.assertFalse(batch['rows'][1]['errors'])
        response=self.confirm(batch,[7,8]);self.assertEqual(response.status_code,200)
        group=next(item for item in response.json['state']['groups'] if item['names']==['Undecided school'])
        self.assertIsNone(group['digital']);self.assertEqual(group['digital_status'],'Pending')
        workbook=load_workbook(ci.workbook_template(2026))
        validations=list(workbook['Groups'].data_validations.dataValidation)
        self.assertTrue(next(rule for rule in validations if 'C7' in str(rule.sqref)).allow_blank)
        self.assertIn('Does not apply',next(rule for rule in validations if 'D7' in str(rule.sqref)).formula1)

    def test_additive_digital_choice_migration_preserves_existing_yes_no_and_progress(self):
        from app.schema_migrations import migrate_certificate_digital_choice
        yes=self.create();no=self.create(names=['No digital school'],digital=False)
        self.control(yes,'digital_status',value='Released')
        db.session.execute(text('ALTER TABLE certificate_institution_group DROP COLUMN digital_decided'));db.session.commit()
        migrate_certificate_digital_choice();db.session.expire_all()
        saved_yes=db.session.get(m.CertificateInstitutionGroup,yes['id']);saved_no=db.session.get(m.CertificateInstitutionGroup,no['id'])
        self.assertTrue(saved_yes.digital_decided);self.assertTrue(saved_no.digital_decided)
        self.assertTrue(saved_yes.digital);self.assertFalse(saved_no.digital)
        self.assertEqual(saved_yes.digital_status,'Released')
        saved_no.digital_decided=False;db.session.commit();migrate_certificate_digital_choice()
        self.assertFalse(saved_no.digital_decided)

    def test_ceremony_dates_and_international_required_conditional_fields(self):
        group=self.create(delivery='ceremony')
        self.assertFalse(group['shipping_payment'])
        rows=[dict(date='29/12/2026',time='17:30'),dict(date='30/12/2026',time='18:00')]
        response=self.control(group,'ceremony',data=json.dumps(rows));self.assertEqual(response.status_code,200)
        self.assertIn('17:30:00-03:00',response.json['group']['ceremony_dates'][0])
        self.assertEqual(self.control(response.json['group'],'ceremony',data=json.dumps(rows*2)).status_code,400)
        self.assertEqual(self.control(response.json['group'],'ceremony',data=json.dumps([dict(date='31/02/2026',time='15:00')])).status_code,400)
        international=self.create(names=['International School'],delivery='international')
        data=dict(international_mode='branch',recipient_id='123456',recipient_phone='+54 11 1234',branch_name='')
        self.assertEqual(self.control(international,'international',data=json.dumps(data)).status_code,400)
        data['branch_name']='Central branch'
        response=self.control(international,'international',data=json.dumps(data));self.assertEqual(response.status_code,200)
        self.assertEqual(response.json['group']['branch_name'],'Central branch')
        response=self.control(response.json['group'],'shipping_status',value='Dispatched')
        self.assertEqual(response.status_code,200,'International dispatch is tracked under Delivery & label')
        data.update(international_mode='home',full_address='Example street 100')
        response=self.control(response.json['group'],'international',data=json.dumps(data));self.assertEqual(response.status_code,200)
        self.assertEqual(response.json['group']['branch_name'],'')

    def test_real_upload_names_folder_pdf_preview_replace_delete_and_failure(self):
        group=self.create()
        self.assertEqual(self.upload(group,b'not pdf').status_code,400)
        response=self.upload(group);self.assertEqual(response.status_code,200,response.get_data(as_text=True));group=response.json['group']
        self.assertEqual(group['shipping_status'],'Payment received and label issued')
        self.assertEqual(self.metadata[-1]['parents'],[ci.FOLDER])
        self.assertEqual(self.metadata[-1]['name'],'Northfield School + Willow Institute - Certificate delivery 2026.pdf')
        self.assertEqual(self.client.get(group['label']['url']).data,b'private document')
        old_id=db.session.get(m.CertificateInstitutionGroup,group['id']).label_file_id
        self.trash_mock.side_effect=DriveStorageError('Drive failed')
        response=self.upload(group);self.assertEqual(response.status_code,503)
        self.assertEqual(db.session.get(m.CertificateInstitutionGroup,group['id']).label_file_id,old_id)
        self.trash_mock.side_effect=None
        response=self.upload(group);self.assertEqual(response.status_code,200);group=response.json['group']
        self.trash_mock.assert_called_with(old_id,True)
        current=db.session.get(m.CertificateInstitutionGroup,group['id']).label_file_id
        self.assertNotEqual(current,old_id)
        response=self.client.post(f'{self.base}/groups/{group["id"]}/label',data=dict(csrf_token='test',revision=group['revision'],action='delete'))
        self.assertEqual(response.status_code,200);self.assertIsNone(response.json['group']['label']);self.assertEqual(response.json['group']['shipping_status'],'Pending')
        self.trash_mock.assert_called_with(current,True)

    def test_config_changes_require_confirmation_and_preserve_history(self):
        group=self.create();group=self.upload(group).json['group']
        data=self.data(delivery='ceremony')
        path=f'{self.base}/groups/{group["id"]}'
        fields=dict(csrf_token='test',revision=group['revision'],data=json.dumps(data))
        response=self.client.post(path,data=fields)
        self.assertEqual(response.status_code,409);self.assertTrue(response.json['requires_confirmation']);self.trash_mock.assert_not_called()
        response=self.client.post(path,data={**fields,'confirmed':'1'})
        self.assertEqual(response.status_code,200,response.get_data(as_text=True));self.assertIsNone(response.json['group']['label'])
        self.assertEqual(response.json['group']['delivery'],'ceremony');self.trash_mock.assert_called_once()
        self.assertGreaterEqual(m.CertificateGroupEvent.query.count(),3)

    def test_failed_database_commit_restores_trashed_label_and_keeps_old_reference(self):
        group=self.upload(self.create()).json['group']
        old_id=db.session.get(m.CertificateInstitutionGroup,group['id']).label_file_id
        with patch.object(db.session,'commit',side_effect=StaleDataError('concurrent update')):
            response=self.upload(group)
        self.assertEqual(response.status_code,409)
        self.assertEqual(db.session.get(m.CertificateInstitutionGroup,group['id']).label_file_id,old_id)
        self.assertEqual(self.trash_mock.call_args_list[0].args,(old_id,True))
        self.assertEqual(self.trash_mock.call_args_list[1].args,(old_id,False))

    def test_styled_template_and_preview_without_writes_then_selected_import(self):
        response=self.client.get(self.base+'/template.xlsx?year=2026');self.assertEqual(response.status_code,200)
        book=load_workbook(io.BytesIO(response.data));self.assertEqual(book.sheetnames,['Instructions','Groups','Examples'])
        self.assertEqual(book['Groups'].freeze_panes,'A7');self.assertTrue(book['Groups'].data_validations.count)
        self.assertEqual(book['Groups']['A6'].value,'Institutions')
        rows=[['One; Two','Yes','Yes','Domestic shipping','Yes','Yes'],['Three','No','Yes','Ceremony','No','No'],['Bad','No','Maybe','Domestic shipping','Yes','No'],[' ONE ','Yes','No','Domestic shipping','No','No']]
        batch=self.preview(rows);self.assertEqual(len(batch['rows']),4);self.assertEqual(m.CertificateInstitutionGroup.query.count(),0)
        self.assertEqual(batch['rows'][0]['data']['names'],['One','Two'])
        self.assertTrue(batch['rows'][2]['errors']);self.assertTrue(batch['rows'][3]['errors'])
        self.assertEqual(self.confirm(batch,[9]).status_code,400)
        response=self.confirm(batch,[7]);self.assertEqual(response.status_code,200,response.get_data(as_text=True));self.assertEqual(response.json['count'],1)
        self.assertEqual(m.CertificateInstitutionGroup.query.count(),1);self.assertEqual(m.CertificateGroupInstitution.query.count(),2)
        self.assertEqual(self.confirm(batch,[8]).status_code,400,'Preview can only be imported once')

    def test_import_rechecks_concurrent_duplicates_and_rolls_back_all_rows(self):
        batch=self.preview([['Fresh','Yes','No','Domestic shipping','No','No'],['Already created','Yes','No','Domestic shipping','No','No']])
        self.create(names=['Already created'])
        response=self.confirm(batch,[7,8]);self.assertEqual(response.status_code,400)
        self.assertEqual(m.CertificateInstitutionGroup.query.count(),1,'No partial imports')
        self.assertIsNone(m.CertificateImportBatch.query.get(batch['batch']).imported_at)
        self.assertEqual(self.confirm(batch,[7]).status_code,200)
        formulas=self.preview([['=1+1','Yes','No','Domestic shipping','No','No']]);self.assertTrue(formulas['rows'][0]['errors'])

    def test_separate_role_permissions_view_only_and_sidebar_order(self):
        self.assertEqual(self.app.test_client().get(self.base).status_code,302)
        for department in ['Management','Admin','Logistics','Finance']:
            user=m.User(full_name=department,email=department+'@example.test',department=department,password_hash='test',is_active=True)
            db.session.add(user);db.session.flush();db.session.add(m.UserMenuPermission(user_id=user.id,menu_key=ci.MENU,can_view=True,can_edit=True));db.session.commit()
            client=self.app.test_client()
            with client.session_transaction() as identity:identity.update(user=user.full_name,user_id=user.id,user_email=user.email,user_department=user.department,csrf_token='test')
            response=client.get(self.base)
            self.assertEqual(response.status_code,200 if department in ci.DEPARTMENTS else 403)
            if department=='Admin':
                html=response.get_data(as_text=True);self.assertLess(html.index('<span>Online session control tower</span>'),html.index('<span>Certificate issuance</span>'))
                permission=m.UserMenuPermission.query.filter_by(user_id=user.id,menu_key=ci.MENU).one();permission.can_edit=False;db.session.commit()
                self.assertEqual(client.get(self.base).status_code,200)
                self.assertEqual(client.post(self.base+'/groups',data=dict(csrf_token='test',data=json.dumps(self.data()))).status_code,403)
                ci.seed_permissions();self.assertFalse(permission.can_edit,'Explicit permissions must be preserved')
        self.assertEqual(m.CertificateInstitutionGroup.query.count(),0)

    def test_import_preview_is_bound_to_the_user_and_rejects_bad_workbooks(self):
        batch=self.preview([['A school','Yes','No','Ceremony','No','No']])
        other=self.app.test_client()
        with other.session_transaction() as identity:identity.update(user='Other Admin',user_department='Admin',csrf_token='test')
        response=other.post(self.base+'/imports/confirm',data=dict(csrf_token='test',batch=batch['batch'],rows='[7]'))
        self.assertEqual(response.status_code,404)
        bad=self.client.post(self.base+'/imports/preview',data=dict(csrf_token='test',year='2026',workbook=(io.BytesIO(b'not Excel'),'invalid.xlsx')),content_type='multipart/form-data')
        self.assertEqual(bad.status_code,400)


for method in dir(fixtures.GoogleDriveTest):
    if method.startswith('test_') and method not in vars(CertificateIssuanceTest):setattr(CertificateIssuanceTest,method,None)


class CertificatePermissionMigrationTest(unittest.TestCase):
    def test_existing_sqlite_permissions_are_preserved_and_new_menu_is_added(self):
        from app import create_app
        with tempfile.TemporaryDirectory() as directory,patch.dict(os.environ,{'DATABASE_URL':'sqlite:///'+directory+'/legacy.db'}):
            first=create_app()
            with first.app_context():
                user=m.User(full_name='Migration Manager',email='migration-manager@example.test',department='Management',password_hash='test')
                db.session.add(user);db.session.flush();ident=user.id
                db.session.add(m.UserMenuPermission(user_id=ident,menu_key='quality_control',can_view=True,can_edit=False));db.session.commit()
                schema=db.session.execute(text("SELECT sql FROM sqlite_master WHERE type='table' AND name='user_menu_permission'")).scalar()
                rows=[dict(row) for row in db.session.execute(text("SELECT * FROM user_menu_permission WHERE menu_key!='certificate_issuance'")).mappings()]
                db.session.remove();db.engine.dispose()
            with sqlite3.connect(directory+'/legacy.db') as connection:
                connection.execute('DROP TABLE user_menu_permission')
                connection.execute(schema.replace("'certificate_issuance', ",''))
                for row in rows:
                    columns=list(row);connection.execute('INSERT INTO user_menu_permission ('+','.join(columns)+') VALUES ('+','.join('?' for _ in columns)+')',[row[key] for key in columns])
            upgraded=create_app()
            with upgraded.app_context():
                old=m.UserMenuPermission.query.filter_by(user_id=ident,menu_key='quality_control').one()
                self.assertTrue(old.can_view);self.assertFalse(old.can_edit)
                new=m.UserMenuPermission.query.filter_by(user_id=ident,menu_key=ci.MENU).one()
                self.assertTrue(new.can_view);self.assertTrue(new.can_edit)
                db.session.remove();db.engine.dispose()
