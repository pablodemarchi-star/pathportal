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
        self.rename=patch('app.certificate_issuance.rename_document')
        self.rename_mock=self.rename.start();self.addCleanup(self.rename.stop)

    def data(self,**extra):
        values=dict(year=2026,names=['Northfield School','Willow Institute'],paper=True,digital=True,delivery='domestic',shipping_payment=True,fees_payment=True)
        values.update(extra);return values

    def create(self,**extra):
        response=self.client.post(self.base+'/groups',data=dict(csrf_token='test',data=json.dumps(self.data(**extra))))
        self.assertEqual(response.status_code,200,response.get_data(as_text=True));return response.json['group']

    def control(self,group,action,**extra):
        return self.client.post(f'{self.base}/groups/{group["id"]}/control',data=dict(csrf_token='test',revision=group['revision'],action=action,**extra))

    def sent(self,group):
        response=self.control(group,'initial_message_sent',value='1')
        self.assertEqual(response.status_code,200,response.get_data(as_text=True));return response.json['group']

    def upload(self,group,content=b'%PDF-test label',**extra):
        return self.client.post(f'{self.base}/groups/{group["id"]}/label',data=dict(csrf_token='test',revision=group['revision'],action='upload',document=(io.BytesIO(content),'label.pdf'),**extra),content_type='multipart/form-data')

    def upload_record(self,group,content=b'%PDF-test certificates record',filename='record.pdf'):
        return self.client.post(f'{self.base}/groups/{group["id"]}/certificates-record',data=dict(csrf_token='test',revision=group['revision'],action='upload',document=(io.BytesIO(content),filename)),content_type='multipart/form-data')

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

    def test_copy_message_does_not_mark_sent_and_manual_sent_records_a_snapshot(self):
        group=self.create();events=m.CertificateGroupEvent.query.count()
        response=self.client.get(f'{self.base}/groups/{group["id"]}/initial-message')
        self.assertEqual(response.status_code,200);self.assertEqual(response.headers['Cache-Control'],'private, no-store')
        self.assertIn('Northfield School y Willow Institute',response.json['message'])
        self.assertIn('*lunes 15 de febrero de 2027*',response.json['message'])
        self.assertFalse(response.json['group']['initial_message']['sent'])
        self.assertEqual(response.json['group']['revision'],group['revision'])
        self.assertEqual(m.CertificateGroupEvent.query.count(),events)
        marked=self.control(group,'initial_message_sent',value='1')
        self.assertEqual(marked.status_code,200);group=marked.json['group']
        self.assertTrue(group['initial_message']['sent']);self.assertEqual(group['initial_message']['sent_by'],'admin')
        self.assertIsNotNone(group['initial_message']['sent_at'])
        for field in ('paper_status','digital_status'):self.assertEqual(group[field],'Pending')
        self.assertEqual(group['shipping_status'],'Payment and address request sent')
        self.assertEqual(group['fees_status'],'Beneficiary details request sent')
        event=m.CertificateGroupEvent.query.filter_by(action='Initial message marked sent').one()
        self.assertEqual(event.detail,response.json['message'])
        self.assertTrue(self.client.get(f'{self.base}/groups/{group["id"]}/initial-message').json['group']['initial_message']['sent'])
        unmarked=self.control(group,'initial_message_sent',value='0')
        self.assertFalse(unmarked.json['group']['initial_message']['sent'])

    def test_sent_is_preserved_for_tracking_or_digital_changes_but_relevant_edits_confirm_reset(self):
        group=self.control(self.create(),'initial_message_sent',value='1').json['group']
        group=self.control(group,'paper_status',value='Verified').json['group']
        self.assertTrue(group['initial_message']['sent'])
        path=f'{self.base}/groups/{group["id"]}'
        response=self.client.post(path,data=dict(csrf_token='test',revision=group['revision'],data=json.dumps(self.data(digital=None))))
        self.assertEqual(response.status_code,200);group=response.json['group'];self.assertTrue(group['initial_message']['sent'])
        fields=dict(csrf_token='test',revision=group['revision'],data=json.dumps(self.data(digital=None,names=['New name'])))
        response=self.client.post(path,data=fields)
        self.assertEqual(response.status_code,409);self.assertTrue(response.json['requires_confirmation'])
        self.assertTrue(db.session.get(m.CertificateInstitutionGroup,group['id']).initial_message_sent_at)
        response=self.client.post(path,data={**fields,'confirmed':'1'})
        self.assertEqual(response.status_code,200);self.assertFalse(response.json['group']['initial_message']['sent'])
        self.assertEqual(response.json['group']['paper_status'],'Verified')
        self.assertTrue(m.CertificateGroupEvent.query.filter_by(action='Initial message Sent confirmation reset').count())

    def test_annual_date_change_confirms_reset_only_affected_groups_and_preserves_controls(self):
        group=self.control(self.create(),'initial_message_sent',value='1').json['group']
        group=self.control(group,'fees_status',value='Payment scheduled').json['group']
        other=self.create(names=['No fees school'],fees_payment=False)
        other=self.control(other,'initial_message_sent',value='1').json['group']
        fields=dict(csrf_token='test',revision='0',payment_date='2027-03-01')
        response=self.client.post(self.base+'/settings/2026',data=fields)
        self.assertEqual(response.status_code,409);self.assertTrue(response.json['requires_confirmation'])
        response=self.client.post(self.base+'/settings/2026',data={**fields,'confirmed':'1'})
        self.assertEqual(response.status_code,200);self.assertEqual(response.json['reset_count'],1)
        groups={item['id']:item for item in response.json['state']['groups']}
        self.assertFalse(groups[group['id']]['initial_message']['sent']);self.assertTrue(groups[other['id']]['initial_message']['sent'])
        self.assertEqual(groups[group['id']]['fees_status'],'Pending')
        self.assertEqual(groups[group['id']]['shipping_status'],'Pending')
        self.assertIn('*lunes 1 de marzo de 2027*',self.client.get(f'{self.base}/groups/{group["id"]}/initial-message').json['message'])
        self.assertEqual(self.control(group,'initial_message_sent',value='1').status_code,400,'Old copied-message revisions cannot be marked Sent after a date change')
        self.assertEqual(self.client.post(self.base+'/settings/2026',data={**fields,'confirmed':'1'}).status_code,400)

    def test_future_year_requires_its_own_date_and_no_sections_can_still_be_copied(self):
        group=self.create(year=2027)
        self.assertFalse(group['initial_message']['available'])
        self.assertEqual(self.client.get(f'{self.base}/groups/{group["id"]}/initial-message').status_code,400)
        self.assertEqual(self.control(group,'initial_message_sent',value='1').status_code,400)
        response=self.client.post(self.base+'/settings/2027',data=dict(csrf_token='test',revision='0',payment_date='2028-02-15'))
        self.assertEqual(response.status_code,200)
        self.assertIn('2028',self.client.get(f'{self.base}/groups/{group["id"]}/initial-message').json['message'])
        simple=self.create(names=['Simple group'],year=2028,paper=False,digital=None,delivery='none',fees_payment=False)
        self.assertTrue(simple['initial_message']['available'])
        self.assertEqual(self.client.get(f'{self.base}/groups/{simple["id"]}/initial-message').status_code,200)

    def test_initial_message_columns_are_added_without_inventing_old_sent_records(self):
        from app.schema_migrations import migrate_certificate_initial_message
        group=self.create()
        db.session.execute(text('ALTER TABLE certificate_institution_group DROP COLUMN initial_message_sent_at'))
        db.session.execute(text('ALTER TABLE certificate_institution_group DROP COLUMN initial_message_sent_by'));db.session.commit()
        migrate_certificate_initial_message();db.session.expire_all()
        saved=db.session.get(m.CertificateInstitutionGroup,group['id'])
        self.assertIsNone(saved.initial_message_sent_at);self.assertIsNone(saved.initial_message_sent_by)
        self.assertEqual(saved.paper_status,'Pending');self.assertEqual(saved.fees_status,'Pending')

    def test_statuses_are_configuration_specific_and_revision_checked(self):
        group=self.create(paper=False,shipping_payment=False,fees_payment=False)
        self.assertEqual(group['shipping_choices'],[])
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
        group=self.sent(group)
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
        self.assertEqual(self.upload(self.sent(group)).json['group']['shipping_status'],'Payment received and label issued')

    def test_sent_enforces_sequential_shipping_and_fees_for_both_delivery_types(self):
        for delivery in ('domestic','international'):
            for paid in (False,True):
                with self.subTest(delivery=delivery,paid=paid):
                    group=self.create(names=[f'{delivery} {paid}'],delivery=delivery,shipping_payment=paid)
                    request_status='Payment and address request sent' if paid else 'Address request sent'
                    label='Payment received and label issued' if paid else 'Label issued'
                    self.assertEqual(group['shipping_allowed'],['Pending']);self.assertFalse(group['label_upload_allowed'])
                    for action,value in [('shipping_status',request_status),('shipping_status',label),('shipping_status','Dispatched'),('fees_status','Beneficiary details request sent'),('fees_status','Payment scheduled'),('fees_status','Payment information sent')]:
                        self.assertEqual(self.control(group,action,value=value).status_code,400)
                    before=len(self.metadata);self.assertEqual(self.upload(group).status_code,400);self.assertEqual(len(self.metadata),before)
                    group=self.sent(group)
                    self.assertEqual(group['shipping_status'],request_status);self.assertEqual(group['fees_status'],'Beneficiary details request sent')
                    self.assertNotIn('Dispatched',group['shipping_allowed']);self.assertTrue(group['label_upload_allowed'])
                    self.assertEqual(self.control(group,'shipping_status',value='Dispatched').status_code,400)
                    self.assertEqual(self.control(group,'shipping_status',value=label).status_code,400,'A saved PDF is mandatory')
                    self.assertEqual(self.control(group,'shipping_status',value='Pending').status_code,400)
                    self.assertEqual(self.control(group,'fees_status',value='Pending').status_code,400)
                    group=self.upload(group).json['group'];self.assertEqual(group['shipping_status'],label)
                    group=self.control(group,'shipping_status',value='Dispatched').json['group']
                    group=self.control(group,'fees_status',value='Payment scheduled').json['group']
                    timestamp=group['initial_message']['sent_at'];group=self.sent(group)
                    self.assertEqual(group['shipping_status'],'Dispatched');self.assertEqual(group['initial_message']['sent_at'],timestamp)
                    document=group['label'];revision=group['revision']
                    response=self.control(group,'initial_message_sent',value='0')
                    self.assertEqual(response.status_code,409);self.assertTrue(response.json['requires_confirmation'])
                    stored=db.session.get(m.CertificateInstitutionGroup,group['id']);self.assertEqual(stored.revision,revision);self.assertEqual(stored.shipping_status,'Dispatched')
                    group=self.control(group,'initial_message_sent',value='0',confirmed='1').json['group']
                    self.assertFalse(group['initial_message']['sent']);self.assertEqual(group['shipping_status'],'Pending');self.assertEqual(group['fees_status'],'Pending')
                    self.assertEqual(group['label'],document);self.trash_mock.assert_not_called()
                    self.assertEqual(group['paper_status'],'Pending');self.assertEqual(group['digital_status'],'Pending')
                    self.assertEqual(self.control(group,'shipping_status',value=label).status_code,400,'Retained PDF does not bypass Sent')
                    group=self.sent(group);group=self.control(group,'shipping_status',value=label).json['group']
                    self.assertEqual(group['shipping_status'],label)
                    group=self.control(group,'shipping_status',value=request_status).json['group']
                    self.assertNotIn('Dispatched',group['shipping_allowed'],'Returning to request blocks skipping the label step')
                    group=self.control(group,'fees_status',value='Payment scheduled').json['group']
                    group=self.control(group,'fees_status',value='Beneficiary details request sent').json['group']
                    group=self.control(group,'initial_message_sent',value='0').json['group']
                    self.assertEqual(group['fees_status'],'Pending');self.assertEqual(group['shipping_status'],'Pending')

    def ready_notification(self,**values):
        group=self.create(**values)
        group=self.sent(group)
        if group['paper'] and group['delivery'] in {'domestic','international'}:
            group=self.upload(group).json['group']
            group=self.control(group,'shipping_status',value='Dispatched').json['group']
        if group['digital']:
            group=self.control(group,'digital_status',value='Released').json['group']
        return group

    def test_notification_copy_is_read_only_and_sent_has_its_own_snapshot(self):
        group=self.ready_notification()
        self.assertEqual(group['notification']['kind'],'combined');self.assertTrue(group['notification']['visible'])
        before=m.CertificateGroupEvent.query.count()
        response=self.client.get(f'{self.base}/groups/{group["id"]}/notification')
        self.assertEqual(response.status_code,200);self.assertIn('Correo Argentino',response.json['message'])
        self.assertFalse(response.json['group']['notification']['sent']);self.assertEqual(response.json['group']['revision'],group['revision'])
        self.assertEqual(m.CertificateGroupEvent.query.count(),before)
        initial=group['initial_message'];document=group['label']
        group=self.control(group,'notification_sent',value='1').json['group']
        self.assertTrue(group['notification']['sent']);self.assertEqual(group['digital_status'],'Institution(s) notified')
        self.assertEqual(group['notification']['sent_by'],'admin');self.assertTrue(group['notification']['sent_at'])
        self.assertEqual(group['initial_message'],initial);self.assertEqual(group['label'],document)
        event=m.CertificateGroupEvent.query.filter_by(action='Institution notification marked sent').one();self.assertEqual(event.detail,response.json['message'])
        timestamp=group['notification']['sent_at']
        group=self.control(group,'notification_sent',value='1').json['group'];self.assertEqual(group['notification']['sent_at'],timestamp)
        group=self.control(group,'notification_sent',value='0').json['group']
        self.assertEqual(group['digital_status'],'Released');self.assertFalse(group['notification']['sent']);self.assertTrue(group['notification']['visible'])

    def test_notification_eligibility_dac_ceremony_none_and_undecided(self):
        for values,kind in [
            (dict(names=['International paper'],digital=False,delivery='international'),'paper'),
            (dict(names=['Digital only'],paper=False,delivery='none'),'digital'),
            (dict(names=['Ceremony digital'],delivery='ceremony'),'digital'),
            (dict(names=['No delivery digital'],delivery='none'),'digital'),
        ]:
            group=self.ready_notification(**values);self.assertEqual(group['notification']['kind'],kind)
            response=self.client.get(f'{self.base}/groups/{group["id"]}/notification');self.assertEqual(response.status_code,200)
            if kind=='paper':self.assertIn('https://www.dac.com.uy/envios/rastrear',response.json['message']);self.assertNotIn('Correo Argentino',response.json['message'])
            group=self.control(group,'notification_sent',value='1').json['group'];self.assertTrue(group['notification']['sent'])
            if kind=='paper':self.assertEqual(group['digital_status'],'Pending')
        for index,values in enumerate([dict(digital=None),dict(delivery='ceremony',digital=False),dict(delivery='none',digital=False),dict(paper=False,digital=False),dict()]):
            group=self.create(names=[f'Blocked {index}'],**values)
            self.assertFalse(group['notification']['visible']);self.assertEqual(self.client.get(f'{self.base}/groups/{group["id"]}/notification').status_code,400)
            self.assertEqual(self.control(group,'notification_sent',value='1').status_code,400)
        both=self.create(names=['Must wait for both']);both=self.control(both,'digital_status',value='Released').json['group']
        self.assertFalse(both['notification']['visible']);self.assertEqual(self.control(both,'digital_status',value='Institution(s) notified').status_code,400)

    def test_rollback_hides_notification_and_confirms_before_clearing_sent(self):
        group=self.ready_notification();group=self.control(group,'notification_sent',value='1').json['group'];document=group['label']
        response=self.control(group,'shipping_status',value=group['label_status'])
        self.assertEqual(response.status_code,409);self.assertTrue(response.json['requires_confirmation'])
        stored=db.session.get(m.CertificateInstitutionGroup,group['id']);self.assertEqual(stored.shipping_status,'Dispatched');self.assertTrue(stored.notification_sent_at)
        group=self.control(group,'shipping_status',value=group['label_status'],confirmed='1').json['group']
        self.assertFalse(group['notification']['visible']);self.assertFalse(group['notification']['sent']);self.assertEqual(group['digital_status'],'Released');self.assertEqual(group['label'],document)
        group=self.control(group,'shipping_status',value='Dispatched').json['group'];group=self.control(group,'notification_sent',value='1').json['group']
        self.assertEqual(self.control(group,'digital_status',value='Pending').status_code,409)
        group=self.control(group,'digital_status',value='Pending',confirmed='1').json['group'];self.assertFalse(group['notification']['sent']);self.assertFalse(group['notification']['visible']);self.assertEqual(group['digital_status'],'Pending')
        self.trash_mock.assert_not_called()

    def test_unchecking_initial_sent_cascades_notification_reset_and_preserves_pdf(self):
        group=self.ready_notification();group=self.control(group,'notification_sent',value='1').json['group'];document=group['label']
        response=self.control(group,'initial_message_sent',value='0');self.assertEqual(response.status_code,409)
        group=self.control(group,'initial_message_sent',value='0',confirmed='1').json['group']
        self.assertFalse(group['notification']['sent']);self.assertFalse(group['notification']['visible']);self.assertEqual(group['digital_status'],'Released');self.assertEqual(group['shipping_status'],'Pending');self.assertEqual(group['label'],document)
        self.trash_mock.assert_not_called()

    def test_recess_settings_are_annual_validated_and_reset_stale_notifications(self):
        group=self.ready_notification(paper=False,delivery='none',fees_payment=False)
        group=self.control(group,'notification_sent',value='1').json['group'];initial=group['initial_message']
        response=self.client.get(self.base+'/data?year=2026');settings=response.json['state']['payment_settings']
        self.assertTrue(settings['recess_enabled']);self.assertEqual(settings['recess_return_date'],'2027-01-18')
        fields=dict(csrf_token='test',revision=settings['revision'],payment_date=settings['payment_date'],recess_enabled='1',recess_return_date='')
        self.assertEqual(self.client.post(self.base+'/settings/2026',data=fields).status_code,400)
        fields['recess_return_date']='2027-01-25'
        response=self.client.post(self.base+'/settings/2026',data=fields);self.assertEqual(response.status_code,409)
        response=self.client.post(self.base+'/settings/2026',data={**fields,'confirmed':'1'});self.assertEqual(response.status_code,200)
        fresh=response.json['state']['groups'][0];self.assertFalse(fresh['notification']['sent']);self.assertEqual(fresh['digital_status'],'Released');self.assertEqual(fresh['initial_message'],initial)
        self.assertEqual(self.control(group,'notification_sent',value='1').status_code,400)
        text=self.client.get(f'{self.base}/groups/{group["id"]}/notification').json['message'];self.assertIn('lunes 25 de enero de 2027',text)
        fields.update(revision=response.json['state']['payment_settings']['revision'],recess_enabled='0')
        self.assertEqual(self.client.post(self.base+'/settings/2026',data=fields).status_code,200)
        text=self.client.get(f'{self.base}/groups/{group["id"]}/notification').json['message'];self.assertNotIn('receso',text);self.assertNotIn('verano',text)
        self.assertFalse(self.client.get(self.base+'/data?year=2027').json['state']['payment_settings']['recess_enabled'])

    def test_notification_relevant_configuration_edit_confirms_and_keeps_history(self):
        group=self.ready_notification(paper=False,delivery='none',fees_payment=False);group=self.control(group,'notification_sent',value='1').json['group']
        fields=dict(csrf_token='test',revision=group['revision'],data=json.dumps(self.data(names=['Renamed institution'],paper=False,delivery='none',fees_payment=False)))
        path=f'{self.base}/groups/{group["id"]}'
        response=self.client.post(path,data=fields);self.assertEqual(response.status_code,409);self.assertIn('Institution notification',response.json['error'])
        response=self.client.post(path,data={**fields,'confirmed':'1'});self.assertEqual(response.status_code,200)
        group=response.json['group'];self.assertFalse(group['notification']['sent']);self.assertEqual(group['digital_status'],'Released')
        self.assertIn('Renamed institution',self.client.get(f'{self.base}/groups/{group["id"]}/notification').json['message'])
        self.assertEqual(m.CertificateGroupEvent.query.filter_by(action='Institution notification marked sent').count(),1)

    def test_direct_digital_notified_status_uses_notification_sent_and_rollback_confirmation(self):
        group=self.ready_notification(paper=False,delivery='none')
        group=self.control(group,'digital_status',value='Institution(s) notified').json['group'];self.assertTrue(group['notification']['sent'])
        self.assertEqual(self.control(group,'digital_status',value='Released').status_code,409)
        group=self.control(group,'digital_status',value='Released',confirmed='1').json['group'];self.assertFalse(group['notification']['sent']);self.assertTrue(group['notification']['visible'])

    def test_notification_copy_view_only_sent_csrf_and_archived_guards(self):
        group=self.ready_notification(paper=False,delivery='none')
        path=f'{self.base}/groups/{group["id"]}'
        self.assertEqual(self.client.post(path+'/control',data=dict(csrf_token='bad',revision=group['revision'],action='notification_sent',value='1')).status_code,400)
        with patch('app.certificate_issuance.can_access',side_effect=lambda edit=False:not edit):
            self.assertEqual(self.client.get(path+'/notification').status_code,200)
            self.assertEqual(self.control(group,'notification_sent',value='1').status_code,403)
        group=self.control(group,'archive',value='1').json['group']
        self.assertEqual(self.control(group,'notification_sent',value='1').status_code,400)
        self.assertFalse(self.client.get(path+'/notification').json['group']['notification']['sent'])

    def test_notification_additive_migration_preserves_existing_progress(self):
        from app.schema_migrations import migrate_certificate_notification
        group=self.ready_notification(paper=False,delivery='none')
        db.session.add(m.CertificateIssuanceSettings(year=2026,registration_payment_date=ci.date(2027,2,22),recess_enabled=False));db.session.commit();db.session.remove()
        for name in ('notification_sent_at','notification_sent_by'):
            db.session.execute(text(f'ALTER TABLE certificate_institution_group DROP COLUMN {name}'))
        for name in ('recess_enabled','recess_return_date'):
            db.session.execute(text(f'ALTER TABLE certificate_issuance_settings DROP COLUMN {name}'))
        db.session.commit();migrate_certificate_notification();migrate_certificate_notification();db.session.expire_all()
        stored=db.session.get(m.CertificateInstitutionGroup,group['id']);self.assertEqual(stored.digital_status,'Released');self.assertIsNone(stored.notification_sent_at);self.assertTrue(stored.initial_message_sent_at)
        settings=db.session.get(m.CertificateIssuanceSettings,2026);self.assertEqual(settings.registration_payment_date,ci.date(2027,2,22));self.assertTrue(settings.recess_enabled);self.assertEqual(settings.recess_return_date,ci.date(2027,1,18))

    def test_certificates_record_is_required_for_issued_for_every_delivery_type(self):
        for delivery in ('domestic','international','ceremony','none'):
            group=self.create(names=[f'Record {delivery}',f'Partner {delivery}'],delivery=delivery)
            self.assertIsNone(group['certificates_record']);self.assertEqual(self.control(group,'paper_status',value='Issued').status_code,400)
            previous={key:group[key] for key in ('shipping_status','digital_status','fees_status','initial_message','notification')}
            response=self.upload_record(group,filename='MY RECORD.PDF');self.assertEqual(response.status_code,200,response.get_data(as_text=True));group=response.json['group']
            self.assertEqual(group['paper_status'],'Issued');self.assertEqual({key:group[key] for key in previous},previous)
            expected=f'Record {delivery} + Partner {delivery} - Printed certificates record.pdf'
            self.assertEqual(group['certificates_record']['filename'],expected);self.assertEqual(self.metadata[-1]['name'],expected)
            self.assertEqual(self.metadata[-1]['parents'],[ci.CERTIFICATES_RECORD_FOLDER]);self.assertFalse(group['initial_message']['sent'])
            self.assertEqual(self.client.get(group['certificates_record']['url']).data,b'private document')
            self.assertEqual(self.control(group,'paper_status',value='Issued').status_code,200)

    def test_record_validation_requires_one_pdf_and_preserves_state_on_failure(self):
        group=self.create();path=f'{self.base}/groups/{group["id"]}/certificates-record'
        for content,filename in [(b'not a PDF','file.pdf'),(b'%PDF-test','file.doc'),(b'%PDF-','file.pdf'),(b'%PDF-'+b'x'*(20*1024*1024),'file.pdf')]:
            self.assertEqual(self.upload_record(group,content,filename).status_code,400)
        for files in ([],[(io.BytesIO(b'%PDF-test'),'one.pdf'),(io.BytesIO(b'%PDF-test'),'two.pdf')]):
            response=self.client.post(path,data=dict(csrf_token='test',revision=group['revision'],action='upload',document=files),content_type='multipart/form-data');self.assertEqual(response.status_code,400)
        stored=db.session.get(m.CertificateInstitutionGroup,group['id']);self.assertEqual(stored.paper_status,'Pending');self.assertIsNone(stored.certificates_record_file_id);self.assertEqual(self.metadata,[])

    def test_record_replacement_and_deletion_trash_old_pdf_without_changing_label(self):
        group=self.upload(self.sent(self.create())).json['group'];label=group['label'];shipping=group['shipping_status']
        group=self.upload_record(group).json['group'];path=f'{self.base}/groups/{group["id"]}/certificates-record'
        first=db.session.get(m.CertificateInstitutionGroup,group['id']).certificates_record_file_id
        group=self.upload_record(group).json['group'];second=db.session.get(m.CertificateInstitutionGroup,group['id']).certificates_record_file_id
        self.assertNotEqual(first,second);self.trash_mock.assert_called_with(first,True);self.assertIsNone(db.session.get(m.AttendanceDocument,first))
        response=self.client.post(path,data=dict(csrf_token='test',revision=group['revision'],action='delete'));self.assertEqual(response.status_code,200);group=response.json['group']
        self.assertIsNone(group['certificates_record']);self.assertEqual(group['paper_status'],'Verified');self.assertEqual(group['label'],label);self.assertEqual(group['shipping_status'],shipping)
        self.trash_mock.assert_called_with(second,True);self.assertEqual(self.client.get(path).status_code,404)
        self.assertEqual(self.control(group,'paper_status',value='Issued').status_code,400)

    def test_returning_paper_to_verified_or_pending_removes_record_from_drive(self):
        for status in ('Verified','Pending'):
            group=self.upload_record(self.create(names=[f'Back to {status}'])).json['group'];document=db.session.get(m.CertificateInstitutionGroup,group['id']).certificates_record_file_id
            group=self.control(group,'paper_status',value=status).json['group']
            self.assertEqual(group['paper_status'],status);self.assertIsNone(group['certificates_record']);self.trash_mock.assert_called_with(document,True)
            self.assertIsNone(db.session.get(m.AttendanceDocument,document));self.assertEqual(self.control(group,'paper_status',value='Issued').status_code,400)
            self.assertTrue(m.CertificateGroupEvent.query.filter_by(group_id=group['id'],action='Certificates record removed').count())

    def test_record_is_renamed_on_institution_change_and_trashed_when_paper_disabled(self):
        group=self.upload_record(self.create(delivery='none',fees_payment=False)).json['group'];stored=db.session.get(m.CertificateInstitutionGroup,group['id']);document=stored.certificates_record_file_id
        fields=dict(csrf_token='test',revision=group['revision'],data=json.dumps(self.data(names=['Renamed A','Renamed B'],delivery='none',fees_payment=False)))
        path=f'{self.base}/groups/{group["id"]}';response=self.client.post(path,data=fields);self.assertEqual(response.status_code,200,response.get_data(as_text=True));group=response.json['group']
        self.rename_mock.assert_called_once_with(document,'Renamed A + Renamed B - Printed certificates record.pdf');self.trash_mock.assert_not_called()
        self.assertEqual(group['paper_status'],'Issued');self.assertEqual(db.session.get(m.CertificateInstitutionGroup,group['id']).certificates_record_file_id,document)
        self.assertEqual(group['certificates_record']['filename'],'Renamed A + Renamed B - Printed certificates record.pdf')
        fields.update(revision=group['revision'],data=json.dumps(self.data(names=['Renamed A','Renamed B'],delivery='none',fees_payment=False,paper=False)))
        response=self.client.post(path,data=fields);self.assertEqual(response.status_code,409);self.assertTrue(response.json['requires_confirmation']);self.trash_mock.assert_not_called()
        response=self.client.post(path,data={**fields,'confirmed':'1'});self.assertEqual(response.status_code,200);self.assertIsNone(response.json['group']['certificates_record']);self.assertFalse(response.json['group']['paper']);self.trash_mock.assert_called_once_with(document,True)

    def test_record_failed_commits_restore_replaced_deleted_or_regressed_record(self):
        group=self.upload_record(self.create()).json['group'];document=db.session.get(m.CertificateInstitutionGroup,group['id']).certificates_record_file_id
        for operation in ('replace','delete','regress'):
            self.trash_mock.reset_mock()
            with patch.object(db.session,'commit',side_effect=StaleDataError('concurrent update')):
                if operation=='replace':response=self.upload_record(group)
                elif operation=='delete':response=self.client.post(f'{self.base}/groups/{group["id"]}/certificates-record',data=dict(csrf_token='test',revision=group['revision'],action='delete'))
                else:response=self.control(group,'paper_status',value='Pending')
            self.assertEqual(response.status_code,409,response.get_data(as_text=True));stored=db.session.get(m.CertificateInstitutionGroup,group['id'])
            self.assertEqual(stored.certificates_record_file_id,document);self.assertEqual(stored.paper_status,'Issued')
            self.assertEqual(self.trash_mock.call_args_list[0].args,(document,True));self.assertEqual(self.trash_mock.call_args_list[1].args,(document,False))

    def test_record_rename_and_multi_file_configuration_changes_restore_after_failure(self):
        group=self.upload_record(self.upload(self.sent(self.create())).json['group']).json['group'];stored=db.session.get(m.CertificateInstitutionGroup,group['id']);record=stored.certificates_record_file_id;label=stored.label_file_id;filename=stored.certificates_record.filename
        fields=dict(csrf_token='test',revision=group['revision'],confirmed='1',data=json.dumps(self.data(names=['Changed name'])))
        path=f'{self.base}/groups/{group["id"]}'
        with patch.object(db.session,'commit',side_effect=StaleDataError('concurrent update')):response=self.client.post(path,data=fields)
        self.assertEqual(response.status_code,409);self.rename_mock.assert_any_call(record,'Changed name - Printed certificates record.pdf');self.rename_mock.assert_called_with(record,filename)
        stored=db.session.get(m.CertificateInstitutionGroup,group['id']);self.assertEqual(stored.certificates_record.filename,filename);self.assertEqual([item.name for item in stored.institutions],group['names'])
        self.trash_mock.assert_any_call(label,False)
        self.trash_mock.reset_mock();fields['data']=json.dumps(self.data(paper=False))
        with patch.object(db.session,'commit',side_effect=StaleDataError('concurrent update')):response=self.client.post(path,data=fields)
        self.assertEqual(response.status_code,409);self.trash_mock.assert_any_call(record,False);self.trash_mock.assert_any_call(label,False)
        stored=db.session.get(m.CertificateInstitutionGroup,group['id']);self.assertEqual(stored.certificates_record_file_id,record);self.assertEqual(stored.label_file_id,label);self.assertTrue(stored.paper)

    def test_record_drive_failures_keep_current_file_and_status(self):
        group=self.upload_record(self.create(delivery='none',fees_payment=False)).json['group'];stored=db.session.get(m.CertificateInstitutionGroup,group['id']);document=stored.certificates_record_file_id;filename=stored.certificates_record.filename
        self.trash_mock.side_effect=DriveStorageError('Drive unavailable')
        response=self.control(group,'paper_status',value='Pending');self.assertEqual(response.status_code,503)
        self.assertEqual(db.session.get(m.CertificateInstitutionGroup,group['id']).paper_status,'Issued')
        response=self.upload_record(group);self.assertEqual(response.status_code,503);self.assertEqual(db.session.get(m.CertificateInstitutionGroup,group['id']).certificates_record_file_id,document)
        self.trash_mock.side_effect=None;self.rename_mock.side_effect=[DriveStorageError('Rename failed'),None]
        response=self.client.post(f'{self.base}/groups/{group["id"]}',data=dict(csrf_token='test',revision=group['revision'],data=json.dumps(self.data(names=['New name'],delivery='none',fees_payment=False))))
        self.assertEqual(response.status_code,503);self.rename_mock.assert_called_with(document,filename)
        self.assertEqual(db.session.get(m.CertificateInstitutionGroup,group['id']).certificates_record.filename,filename)

    def test_record_permissions_csrf_revision_and_archive_are_enforced(self):
        group=self.create();path=f'{self.base}/groups/{group["id"]}/certificates-record'
        self.assertEqual(self.client.post(path,data=dict(csrf_token='bad',revision=group['revision'],action='upload')).status_code,400)
        with patch('app.certificate_issuance.can_access',side_effect=lambda edit=False:not edit):self.assertEqual(self.upload_record(group).status_code,403)
        saved=self.upload_record(group).json['group'];self.assertEqual(self.upload_record(group).status_code,400)
        with patch('app.certificate_issuance.can_access',side_effect=lambda edit=False:not edit):self.assertEqual(self.client.get(saved['certificates_record']['url']).status_code,200)
        archived=self.control(saved,'archive',value='1').json['group'];self.assertEqual(self.upload_record(archived).status_code,400)
        no_paper=self.create(names=['No paper'],paper=False);self.assertEqual(self.upload_record(no_paper).status_code,400)

    def test_record_migration_adds_nullable_reference_without_changing_progress(self):
        from app.schema_migrations import migrate_certificate_record
        from flask import Flask
        from sqlalchemy import inspect
        legacy=Flask('legacy-record-test');legacy.config['SQLALCHEMY_DATABASE_URI']='sqlite:///:memory:';db.init_app(legacy)
        with legacy.app_context():
            db.session.execute(text('CREATE TABLE attendance_document (file_id VARCHAR(160) PRIMARY KEY)'))
            db.session.execute(text('CREATE TABLE certificate_institution_group (id INTEGER PRIMARY KEY, paper_status VARCHAR(50))'))
            db.session.execute(text("INSERT INTO certificate_institution_group (id,paper_status) VALUES (1,'Verified')"));db.session.commit()
            migrate_certificate_record();migrate_certificate_record()
            row=db.session.execute(text('SELECT paper_status, certificates_record_file_id FROM certificate_institution_group')).one()
            self.assertEqual(row.paper_status,'Verified');self.assertIsNone(row.certificates_record_file_id)
            self.assertEqual(inspect(db.session.connection()).get_foreign_keys('certificate_institution_group')[0]['referred_table'],'attendance_document')
            db.session.remove();db.engine.dispose()

    def test_drive_rename_checks_confirmation_and_uses_shared_drive_support(self):
        from app.google_drive import rename_document
        result=dict(id='record-file-id',name='Institución - Printed certificates record.pdf')
        with patch('app.google_drive.urlopen',return_value=fixtures.FakeResponse(json.dumps(result).encode())) as network:
            rename_document(result['id'],result['name'])
        request=network.call_args.args[0];self.assertEqual(request.get_method(),'PATCH');self.assertIn('supportsAllDrives=true',request.full_url);self.assertEqual(json.loads(request.data),{'name':result['name']})
        with patch('app.google_drive.urlopen',return_value=fixtures.FakeResponse(b'{"id":"different","name":"wrong"}')):
            with self.assertRaises(DriveStorageError):rename_document(result['id'],result['name'])
        with patch('app.google_drive.urlopen',side_effect=OSError('offline')):
            with self.assertRaises(DriveStorageError):rename_document(result['id'],result['name'])

    def test_legacy_dispatch_is_moved_once_with_history_and_label_preserved(self):
        from app.schema_migrations import migrate_certificate_dispatch
        group=self.upload(self.sent(self.create())).json['group']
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
        self.assertEqual(self.control(group,'paper_status',value='Issued').status_code,400)
        response=self.upload_record(group)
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
        group=self.upload(self.sent(response.json['group'])).json['group']
        response=self.control(group,'shipping_status',value='Dispatched')
        self.assertEqual(response.status_code,200,'International dispatch is tracked under Delivery & label')
        data.update(international_mode='home',full_address='Example street 100')
        response=self.control(response.json['group'],'international',data=json.dumps(data));self.assertEqual(response.status_code,200)
        self.assertEqual(response.json['group']['branch_name'],'')

    def test_real_upload_names_folder_pdf_preview_replace_delete_and_failure(self):
        group=self.sent(self.create())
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
        self.assertEqual(response.status_code,200);self.assertIsNone(response.json['group']['label']);self.assertEqual(response.json['group']['shipping_status'],'Payment and address request sent')
        self.trash_mock.assert_called_with(current,True)

    def test_config_changes_require_confirmation_and_preserve_history(self):
        group=self.sent(self.create());group=self.upload(group).json['group']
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
        group=self.upload(self.sent(self.create())).json['group']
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
