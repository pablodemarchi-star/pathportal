import io
import json
import unittest
from unittest.mock import patch
from app import db,models as m
from app.google_drive import remember_uncommitted
from tests import test_finance_requests as fixtures

class CardReceiptTest(unittest.TestCase):
    setUpBase=fixtures.FinanceRequestsTest.setUp
    tearDown=fixtures.FinanceRequestsTest.tearDown
    create_user=fixtures.FinanceRequestsTest.create_user
    client_for=fixtures.FinanceRequestsTest.client_for

    def setUp(self):
        self.setUpBase()
        self.admin=self.create_user('card-admin@example.com',department='Admin',is_superadmin=True)
        self.client=self.client_for(self.admin)
        db.session.add(m.GoogleDriveDestination(key='finance_supporting_documents',folder_id='payment-folder',folder_name='Payments'));db.session.commit()
        self.uploads=[];self.trash=[]
        for target,value in [('app.routes.save_finance_supporting_document',self.upload),('app.finance_receipts.set_document_trashed',lambda ident,trashed=True:self.trash.append((ident,trashed))),('app.payment_notifications.deliver_management_notification',lambda *_:None)]:
            helper=patch(target,side_effect=value);helper.start();self.addCleanup(helper.stop)

    def upload(self,file,payment,category='payment_requests'):
        self.assertEqual(category,'payment_requests')
        ident='card-file-'+str(len(self.uploads)+1)
        self.uploads.append((ident,file.filename,payment.id))
        db.session.add(m.GoogleDriveUpload(file_id=ident,payment_request_id=payment.id,destination_key='finance_supporting_documents',filename=file.filename,mime_type=file.mimetype))
        remember_uncommitted(ident)
        return 'http://localhost/finance-requests/drive-documents/'+ident

    def data(self,receipt=True,**fields):
        data=dict(csrf_token='token',description='Already paid receipt',concept_id=str(self.concept.id),currency='ARS',amount='100',payment_method='Card',card_payment_status='Already paid',payment_date_mode='asap')
        if receipt:data['card_receipt_file']=(io.BytesIO(b'receipt'),'receipt.custom')
        data.update(fields);return data

    def create(self,**fields):return self.client.post('/finance-requests/payment-requests',data=self.data(**fields),follow_redirects=True)

    def test_required_single_file_any_format_and_completed_status(self):
        self.create(receipt=False,payment_proof_url='https://example.com/forged')
        self.assertEqual(m.PaymentRequest.query.count(),0)
        self.create(card_receipt_file=[(io.BytesIO(b'a'),'one.pdf'),(io.BytesIO(b'b'),'two.png')])
        self.assertEqual(m.PaymentRequest.query.count(),0)
        self.create(card_receipt_file=(io.BytesIO(b''),'empty.bin'))
        self.assertEqual(m.PaymentRequest.query.count(),0)
        self.create()
        payment=m.PaymentRequest.query.one()
        self.assertEqual(payment.status,'Payment completed')
        self.assertTrue(payment.payment_proof_url.endswith('/card-file-1'))
        self.assertEqual(self.uploads[0][1],'receipt.custom')

    def test_drive_required_and_regular_card_to_be_paid_unaffected(self):
        m.GoogleDriveDestination.query.delete();db.session.commit()
        page=self.create();self.assertIn('Configure the Payment requests Drive folder',page.get_data(as_text=True))
        self.assertEqual(m.PaymentRequest.query.count(),0)
        self.create(receipt=False,card_payment_status='To be paid')
        self.assertEqual(m.PaymentRequest.query.count(),1)
        self.assertNotEqual(m.PaymentRequest.query.one().status,'Payment completed')

    def test_replacement_and_removal_from_card_move_previous_file_to_trash(self):
        self.create();payment=m.PaymentRequest.query.one();payment_id=payment.id
        response=self.client.post(f'/finance-requests/payment-requests/{payment_id}/edit',data=self.data(),follow_redirects=True)
        self.assertEqual(response.status_code,200)
        db.session.refresh(payment)
        self.assertTrue(payment.payment_proof_url.endswith('/card-file-2'))
        self.assertEqual(self.trash,[('card-file-1',True)])
        self.assertIsNone(db.session.get(m.GoogleDriveUpload,'card-file-1'))
        response=self.client.post(f'/finance-requests/payment-requests/{payment_id}/edit',data=self.data(receipt=False,payment_method='Cash'),follow_redirects=True)
        self.assertEqual(response.status_code,200)
        self.assertEqual(self.trash[-1],('card-file-2',True))
        self.assertEqual(payment.payment_proof_url,'')

    def test_archived_replacement_uses_payment_requests_folder(self):
        self.create();payment=m.PaymentRequest.query.one();payment.is_archived=True;db.session.commit()
        before=payment.payment_proof_url
        response=self.client.post(f'/finance-requests/payment-requests/{payment.id}/receipt',data=dict(csrf_token='token',previous_receipt=before,payment_proof_file=(io.BytesIO(b'new'),'replacement.zip')))
        self.assertEqual(response.status_code,302)
        db.session.refresh(payment)
        self.assertTrue(payment.payment_proof_url.endswith('/card-file-2'))
        self.assertEqual(self.trash,[('card-file-1',True)])

    def test_logistics_concept_cannot_be_changed_and_form_is_fixed(self):
        fixed=m.FinanceConcept(name='Logistics for exam sessions',applies_to='Both',is_active=True)
        card=m.StaffLogisticsCard(person_ref='member:1',staff_name='Staff',session_ids='[]',group_session_ids='[]')
        db.session.add_all([fixed,card]);db.session.commit()
        self.create(logistics_card_id=str(card.id),concept_id=str(self.concept.id))
        payment=m.PaymentRequest.query.one()
        self.assertEqual(payment.concept_id,fixed.id)
        self.assertEqual(payment.logistics_card_id,card.id)
        self.client.post(f'/finance-requests/payment-requests/{payment.id}/edit',data=self.data(receipt=False,concept_id=str(self.concept.id)))
        db.session.refresh(payment);self.assertEqual(payment.concept_id,fixed.id)
        from flask import render_template
        with self.app.test_request_context():
            html=render_template('finance_requests/_concept_field.html',payment=payment,payment_concepts=[self.concept,fixed])
        self.assertIn('<select disabled',html)
        self.assertIn('Logistics for exam sessions',html)

    def test_upload_failure_does_not_complete_request(self):
        with patch('app.routes.save_finance_supporting_document',side_effect=OSError('Drive offline')):
            self.create()
        self.assertEqual(m.PaymentRequest.query.count(),0)

    def test_failed_edit_restores_original_drive_receipt(self):
        self.create();payment=m.PaymentRequest.query.one();old=payment.payment_proof_url
        from app.routes import append_payment_supporting_uploads
        def fail_after_receipt(record,existing):
            append_payment_supporting_uploads(record,existing)
            raise OSError('Save failed')
        with patch('app.routes.append_payment_supporting_uploads',side_effect=fail_after_receipt),patch('app.google_drive.access_token',return_value='test'),patch('app.google_drive.urlopen',return_value=io.BytesIO(b'{}')):
            self.client.post(f'/finance-requests/payment-requests/{payment.id}/edit',data=self.data())
        db.session.refresh(payment)
        self.assertEqual(payment.payment_proof_url,old)
        self.assertIsNotNone(db.session.get(m.GoogleDriveUpload,'card-file-1'))
        self.assertIsNone(db.session.get(m.GoogleDriveUpload,'card-file-2'))
        self.assertEqual(self.trash,[('card-file-1',True),('card-file-1',False)])
