import io
import json
import unittest
import uuid
from datetime import date, datetime, timezone, timedelta
from decimal import Decimal
from unittest.mock import patch
from app import db, models as m
from app.reimbursements import eligibility,FOLDER
from tests import test_staff_session_report as report_fixture
from tests import test_staff_logistics_cards as logistics_fixture
from tests import test_session_reports as admin_fixture

class ReimbursementTest(unittest.TestCase):
    tearDown=report_fixture.StaffSessionReportTest.tearDown
    enable=logistics_fixture.StaffLogisticsCardsTest.enable
    admin_client=admin_fixture.SessionReportsTest.admin_client

    def setUp(self):
        report_fixture.StaffSessionReportTest.setUp(self)
        self.card=self.enable();self.card.reimbursements_enabled=True
        self.person.account_id='ACCOUNT-123'
        db.session.add(m.StaffPaymentSettings(next_payment_date=date(2026,11,20)));db.session.commit()
        clock=patch('app.reimbursements.now',return_value=datetime(2026,11,13,15,tzinfo=timezone.utc));self.clock=clock.start();self.addCleanup(clock.stop)
        self.uploaded=[]
        def upload(file,folder,name):
            self.assertEqual(folder,FOLDER)
            ident='receipt-'+str(len(self.uploaded)+1);self.uploaded.append(ident)
            document=m.AttendanceDocument(file_id=ident,folder_id=folder,filename=file.filename,mime_type='application/pdf')
            db.session.add(document);return document
        uploader=patch('app.reimbursements.drive.upload',side_effect=upload);uploader.start();self.addCleanup(uploader.stop)
        trash=patch('app.reimbursements.drive.trash');self.trash=trash.start();self.addCleanup(trash.stop)
        self.portal=f'/my-exam-sessions/{self.share.token}/reimbursements'
        self.admin,self.admin_user=self.admin_client()

    def create(self,**fields):
        values=dict(csrf_token='test',request_key=str(uuid.uuid4()),action='save',session_id=str(self.record.id),currency='ARS',amount='100.25',concept='Taxi fare',description='Travel home',receipts=(io.BytesIO(b'PDF data'),'receipt.pdf'))
        values.update(fields);return self.client.post(self.portal,data=values)

    def row(self,index=0):
        return self.client.get(self.portal+'?year=2026').json['state']['rows'][index]

    def admin_state(self):return self.admin.get('/staff-payments/reimbursements/data?year=2026').json['state']

    def review(self,item,action,**fields):
        item=db.session.get(m.StaffReimbursement,item)
        values=dict(csrf_token='test',request_key=str(uuid.uuid4()),revision=str(item.revision),action=action)
        values.update(fields);return self.admin.post('/staff-payments/reimbursements/'+item.id,data=values)

    def pay(self,batch=None,**fields):
        view=batch or self.admin_state()['payments'][0]
        values=dict(csrf_token='test',request_key=str(uuid.uuid4()),revision=str(view['revision']));values.update(fields)
        return self.admin.post('/staff-payments/reimbursements/payments/'+view['id'],data=values)

    def test_payment_excel_includes_completed_pending_and_expense_details(self):
        from openpyxl import load_workbook
        if not m.ExamSessionYear.query.filter_by(year=2026).first():
            db.session.add(m.ExamSessionYear(year=2026,is_archived=False))
        self.person.account_id='0000000000001234567890';db.session.commit()
        self.assertEqual(self.create(concept='=Taxi fare').status_code,200)
        self.assertEqual(self.review(self.row()['id'],'approve').status_code,200)
        self.assertEqual(self.pay().status_code,200)
        self.assertEqual(self.create(amount='50.50').status_code,200)
        self.assertEqual(self.review(self.row()['id'],'approve').status_code,200)
        url='/staff-payments/reimbursements/export.xlsx?session_year=2026'
        response=self.admin.get(url+'&page=2&page_size=1')
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.headers['Cache-Control'],'private, no-store')
        workbook=load_workbook(io.BytesIO(response.data))
        rows=list(workbook['Reimbursement payments'].values)[1:]
        self.assertEqual([row[1] for row in rows],['Pending','Completed'])
        self.assertEqual([row[4] for row in rows],[50.50,100.25])
        self.assertEqual(rows[1][3],'0000000000001234567890')
        self.assertTrue(rows[1][6])
        details=workbook['Expenses']
        self.assertEqual(details.max_row,3)
        self.assertEqual(details['F3'].value,'=Taxi fare')
        self.assertEqual(details['F3'].data_type,'s')
        self.assertEqual(details['G3'].value,100.25)
        self.assertEqual(details['G3'].number_format,'0.00')
        self.assertEqual(self.app.test_client().get(url).status_code,302)
        for year in ['invalid','1999','']:
            self.assertEqual(self.admin.get(url.replace('2026',year)).status_code,400)
        page=self.admin.get('/staff-payments?session_year=2026&tab=payments')
        self.assertIn('data-reimbursement-payments-export',page.text)
        self.assertIn('export.xlsx?session_year=2026',page.text)
        self.assertNotIn('data-reimbursement-payments-export',self.admin.get('/staff-payments?session_year=2026&tab=approval').text)

    def test_submission_requires_owner_confirmation_dates_and_enabled_card(self):
        self.assignment.participation_status='Pending';db.session.commit()
        self.assertEqual(self.create().status_code,403)
        self.assignment.participation_status='Confirmed';db.session.commit()
        self.clock.return_value=datetime(2026,11,12,2,59,59,tzinfo=timezone.utc)
        self.assertEqual(self.create().status_code,403)
        self.clock.return_value=datetime(2026,11,12,3,tzinfo=timezone.utc)
        self.assertTrue(eligibility(self.share,self.record)['allowed'])
        self.assertEqual(self.create().status_code,200)
        self.clock.return_value=datetime(2026,11,13,15,tzinfo=timezone.utc)
        self.card.reimbursements_enabled=False;db.session.commit()
        self.assertEqual(self.create().status_code,403)
        self.card.reimbursements_enabled=True;db.session.commit()
        window=eligibility(self.share,self.record);due=datetime.fromisoformat(window['deadline'])
        self.clock.return_value=due.astimezone(timezone.utc)
        self.assertEqual(self.create().status_code,200)
        self.clock.return_value=due.astimezone(timezone.utc)+timedelta(seconds=1)
        self.assertEqual(self.create().status_code,403)
        self.assertEqual(len(self.uploaded),2)

    def test_positive_dot_amount_word_limits_receipts_and_csrf(self):
        for amount in ['0','-1','1,25','1e3','NaN','0.001']:
            self.assertEqual(self.create(amount=amount).status_code,400)
        self.assertEqual(self.create(concept=' '.join(['word']*11)).status_code,400)
        self.assertEqual(self.create(description=' '.join(['word']*21)).status_code,400)
        self.assertEqual(self.create(receipts=[]).status_code,400)
        self.assertEqual(self.create(csrf_token='bad').status_code,403)
        self.assertEqual(self.create(concept=' '.join(['word']*10),description=' '.join(['word']*20),receipts=[(io.BytesIO(b'one'),'one.any'),(io.BytesIO(b'two'),'two.wav')]).status_code,200)
        self.assertEqual(len(self.row()['receipts']),2)
        self.assertEqual(self.row()['status'],'Pending')
        self.assertEqual(self.row()['amount'],'100.25')

    def test_receipt_edit_trash_replacement_and_delete_after_deadline(self):
        self.create();row=self.row();old=row['receipts'][0]
        response=self.client.post(self.portal,data=dict(csrf_token='test',request_key=str(uuid.uuid4()),action='save',id=row['id'],revision=row['revision'],amount='200.50',currency='USD',concept='Bus ticket',description='',remove_receipts=[old['id']],receipts=(io.BytesIO(b'new'),'new.docx')))
        self.assertEqual(response.status_code,200,response.json)
        self.trash.assert_any_call('receipt-1')
        row=self.row();self.assertEqual(row['currency'],'USD');self.assertEqual(len(row['receipts']),1)
        self.clock.return_value=datetime(2026,12,30,tzinfo=timezone.utc)
        self.assertFalse(self.row()['can_edit']);self.assertTrue(self.row()['can_delete'])
        response=self.client.post(self.portal,data=dict(csrf_token='test',request_key=str(uuid.uuid4()),action='delete',id=row['id'],revision=row['revision'],confirmed='1'))
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json['state']['rows'],[])
        self.trash.assert_any_call('receipt-2')

    def test_approval_grouping_currency_totals_and_required_rejection_reason(self):
        for currency,amount in [('ARS','100.25'),('ARS','200.25'),('USD','10.50')]:self.assertEqual(self.create(currency=currency,amount=amount).status_code,200)
        state=self.admin_state();self.assertEqual(len(state['approval']),1);self.assertEqual(len(state['approval'][0]['items']),3)
        self.assertEqual(state['counts']['approval'],3)
        items=[row.id for row in m.StaffReimbursement.query.order_by(m.StaffReimbursement.amount).all()]
        self.assertEqual(self.review(items[0],'reject',reason='').status_code,400)
        self.assertEqual(self.review(items[0],'reject',reason='Not approved in advance').status_code,200)
        self.assertEqual(self.review(items[1],'approve').status_code,200)
        self.assertEqual(self.review(items[2],'approve').status_code,200)
        state=self.admin_state();self.assertEqual(len(state['rejected']),1);self.assertEqual(len(state['payments']),1)
        self.assertEqual(state['payments'][0]['total'],'300.50')
        self.assertEqual(state['counts']['approval'],0);self.assertEqual(state['counts']['payments'],1)
        portal=self.client.get(self.portal+'?year=2026').json['state']
        self.assertEqual(portal['totals'],{'ARS':'300.50'})
        self.assertTrue(any(row['rejection_reason']=='Not approved in advance' for row in portal['rows']))

    def test_under_review_preserves_pending_expense_note_receipts_and_counts(self):
        self.assertEqual(self.create().status_code,200)
        before=self.row();key=str(uuid.uuid4())
        response=self.review(before['id'],'under_review',note='Checking the receipt with Logistics',request_key=key)
        self.assertEqual(response.status_code,200,response.json)
        row=self.row()
        self.assertEqual(row['status'],'Under review')
        self.assertEqual(row['review_note'],'Checking the receipt with Logistics')
        for field in ['amount','currency','concept','description','receipts']:
            self.assertEqual(row[field],before[field])
        self.assertTrue(row['can_edit']);self.assertTrue(row['can_delete'])
        state=self.admin_state()
        self.assertEqual(state['approval'][0]['items'][0]['status'],'Under review')
        self.assertEqual(state['counts']['approval'],1)
        self.assertEqual(state['counts']['payments'],0)
        self.assertEqual(state['totals'],{})
        self.assertEqual(state['items_count'],0)
        self.assertEqual(state['payments'],[])
        self.assertEqual(self.client.get(self.portal+'?year=2026').json['state']['totals'],{})
        self.assertEqual(self.review(row['id'],'under_review',note='Checking the receipt with Logistics',request_key=key).status_code,200)
        self.assertEqual(m.StaffReimbursementEvent.query.filter_by(action='under_review').count(),1)
        self.assertEqual(self.review(row['id'],'approve',revision=before['revision']).status_code,409)

    def test_pending_is_default_and_reset_destination(self):
        self.create();row=self.row()
        self.assertEqual(row['status'],'Pending')
        self.assertEqual(self.admin_state()['approval'][0]['items'][0]['status'],'Pending')
        self.review(row['id'],'approve')
        self.assertEqual(self.review(row['id'],'reset',confirmed='1').status_code,200)
        self.assertEqual(self.row()['status'],'Pending')

    def test_pending_migration_preserves_expenses_receipts_and_original_audit_history(self):
        from app.schema_migrations import migrate_reimbursement_pending_status
        self.create();legacy=db.session.get(m.StaffReimbursement,self.row()['id'])
        legacy.status='In review'
        entry=m.StaffReimbursementEvent.query.filter_by(reimbursement_id=legacy.id).one()
        payload=json.loads(entry.payload);payload['record']['status']='In review';entry.payload=json.dumps(payload)
        db.session.commit();db.session.refresh(legacy)
        before={column.name:getattr(legacy,column.name) for column in legacy.__table__.columns}
        for action,amount in [('under_review','20'),('approve','30'),('reject','40')]:
            self.create(amount=amount);ident=self.row()['id']
            self.assertEqual(self.review(ident,action,reason='Not eligible').status_code,200)
        other_states={item.id:item.status for item in m.StaffReimbursement.query.filter(m.StaffReimbursement.id!=legacy.id)}
        events=[(entry.id,entry.payload) for entry in m.StaffReimbursementEvent.query.order_by(m.StaffReimbursementEvent.id)]
        receipt_ids=[receipt.id for receipt in m.StaffReimbursementReceipt.query.all()]
        migrate_reimbursement_pending_status();db.session.refresh(legacy)
        self.assertEqual(legacy.status,'Pending')
        self.assertEqual(legacy.revision,before['revision']+1)
        for field,value in before.items():
            if field not in {'status','revision'}:self.assertEqual(getattr(legacy,field),value)
        self.assertEqual(other_states,{item.id:item.status for item in m.StaffReimbursement.query.filter(m.StaffReimbursement.id!=legacy.id)})
        self.assertEqual(events,[(entry.id,entry.payload) for entry in m.StaffReimbursementEvent.query.order_by(m.StaffReimbursementEvent.id)])
        self.assertEqual(receipt_ids,[receipt.id for receipt in m.StaffReimbursementReceipt.query.all()])
        migrate_reimbursement_pending_status();db.session.refresh(legacy)
        self.assertEqual(legacy.revision,before['revision']+1)
        self.assertEqual(self.admin_state()['counts']['approval'],2)
        self.trash.assert_not_called()

    def test_under_review_can_be_approved_or_rejected_but_not_set_from_final_states(self):
        for decision in ['approve','reject']:
            self.create();ident=self.row()['id']
            self.assertEqual(self.review(ident,'under_review').status_code,200)
            self.assertEqual(self.row()['review_note'],'')
            self.assertEqual(self.review(ident,'under_review').status_code,409)
            fields={'reason':'Receipt not eligible'} if decision=='reject' else {}
            self.assertEqual(self.review(ident,decision,**fields).status_code,200)
            item=db.session.get(m.StaffReimbursement,ident)
            self.assertEqual(item.status,'Approved' if decision=='approve' else 'Rejected')
            self.assertEqual(self.review(ident,'under_review').status_code,409)
        self.assertEqual(self.admin_state()['counts']['approval'],0)
        self.assertEqual(self.admin_state()['totals'],{'ARS':'100.25'})

    def test_under_review_note_validation_csrf_and_permissions(self):
        self.create();ident=self.row()['id']
        self.assertEqual(self.review(ident,'under_review',note='x'*10001).status_code,400)
        self.assertEqual(self.row()['status'],'Pending')
        self.assertEqual(self.review(ident,'under_review',csrf_token='wrong').status_code,403)
        self.admin_user.is_superadmin=False
        db.session.add(m.UserMenuPermission(user_id=self.admin_user.id,menu_key='staff_payments',can_view=True,can_edit=False));db.session.commit()
        self.assertEqual(self.review(ident,'under_review').status_code,403)
        self.assertEqual(self.row()['status'],'Pending')

    def test_staff_can_still_edit_and_delete_under_review_without_approving_it(self):
        self.create();ident=self.row()['id'];self.review(ident,'under_review')
        row=self.row()
        response=self.client.post(self.portal,data=dict(csrf_token='test',request_key=str(uuid.uuid4()),action='save',
            id=ident,revision=row['revision'],amount='120',currency='ARS',concept='Correct taxi fare',description=''))
        self.assertEqual(response.status_code,200,response.json)
        row=self.row();self.assertEqual(row['status'],'Under review');self.assertEqual(row['amount'],'120.00')
        self.assertFalse(m.StaffReimbursementPayment.query.count())
        response=self.client.post(self.portal,data=dict(csrf_token='test',request_key=str(uuid.uuid4()),action='delete',
            id=ident,revision=row['revision'],confirmed='1'))
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(response.json['state']['rows'],[])
        self.assertEqual(self.admin_state()['counts']['approval'],0)

    def test_paid_reopening_reapproval_and_rejection_never_create_duplicate_payment(self):
        self.create();item=self.row()['id'];self.review(item,'approve')
        batch=self.admin_state()['payments'][0];self.assertEqual(self.pay(batch).status_code,200)
        self.assertEqual(self.review(item,'reset',confirmed='1').status_code,403)
        self.assertEqual(self.review(item,'reset',confirmed='1',password='EditOK').status_code,200)
        row=self.row();self.assertTrue(row['paid']);self.assertFalse(row['can_edit']);self.assertFalse(row['can_delete'])
        self.assertEqual(self.client.post(self.portal,data=dict(csrf_token='test',action='delete',request_key=str(uuid.uuid4()),id=row['id'],revision=row['revision'],confirmed='1')).status_code,403)
        self.assertEqual(self.review(item,'approve').status_code,200)
        self.assertEqual(self.admin_state()['counts']['payments'],0)
        self.assertEqual(len(self.admin_state()['payments']),1)
        self.review(item,'reset',confirmed='1',password='EditOK');self.review(item,'reject',reason='Rejected after review')
        state=self.admin_state();self.assertEqual(state['rejected'][0]['status'],'Rejected');self.assertTrue(state['rejected'][0]['paid'])
        self.assertEqual(state['payments'][0]['total'],'100.25')
        self.assertEqual(state['items_count'],0)
        self.person.account_id='NEW-ACCOUNT';db.session.commit()
        self.assertEqual(self.admin_state()['payments'][0]['account_id'],'ACCOUNT-123')

    def test_new_approval_after_payment_gets_new_batch_and_individual_reset(self):
        self.create();first=self.row()['id'];self.review(first,'approve');self.pay()
        self.create(amount='10');second=self.row()['id'];self.review(second,'approve')
        state=self.admin_state();self.assertEqual(len(state['payments']),2);self.assertEqual(state['counts']['payments'],1)
        self.assertEqual(self.review(second,'reset',confirmed='1').status_code,200)
        state=self.admin_state();self.assertEqual(len(state['payments']),1);self.assertEqual(state['counts']['payments'],0)
        self.assertEqual(state['counts']['approval'],1)

    def test_permissions_ownership_conflicts_and_idempotent_submission(self):
        key=str(uuid.uuid4());self.assertEqual(self.create(request_key=key).status_code,200)
        self.assertEqual(self.create(request_key=key).status_code,200);self.assertEqual(len(self.uploaded),1)
        row=self.row();self.assertEqual(m.StaffReimbursement.query.count(),1)
        other=m.StaffExamSessionsShare(person_ref='different',token='other');db.session.add(other);db.session.commit()
        self.assertEqual(self.client.get('/my-exam-sessions/other/reimbursements/receipts/'+row['receipts'][0]['id']).status_code,404)
        self.assertEqual(self.client.post('/staff-payments/reimbursements/'+row['id'],data={}).status_code,302)
        self.assertEqual(self.review(row['id'],'approve').status_code,200)
        values=dict(csrf_token='test',request_key=str(uuid.uuid4()),action='reject',revision=row['revision'],reason='Changed')
        self.assertEqual(self.admin.post('/staff-payments/reimbursements/'+row['id'],data=values).status_code,409)
        self.assertEqual(m.StaffReimbursement.query.one().status,'Approved')

    def test_drive_failure_keeps_original_receipts_and_pending_request(self):
        self.create();row=self.row()
        self.trash.side_effect=lambda ident,trashed=True: (_ for _ in ()).throw(OSError('Drive unavailable')) if trashed else None
        response=self.client.post(self.portal,data=dict(csrf_token='test',request_key=str(uuid.uuid4()),action='delete',id=row['id'],revision=row['revision'],confirmed='1'))
        self.assertEqual(response.status_code,500)
        self.assertEqual(len(self.row()['receipts']),1)
        self.assertFalse(m.StaffReimbursement.query.one().deleted)

    def test_separate_currency_batches_and_stale_payment_cannot_pay_new_items(self):
        self.create();first=self.row()['id'];self.review(first,'approve')
        stale=self.admin_state()['payments'][0]
        self.create(amount='20');second=self.row()['id'];self.review(second,'approve')
        self.assertEqual(self.pay(stale).status_code,409)
        self.assertFalse(any(item.paid_at for item in m.StaffReimbursement.query.all()))
        self.create(currency='USD',amount='30');third=self.row()['id'];self.review(third,'approve')
        state=self.admin_state();self.assertEqual(state['counts']['payments'],2)
        self.assertEqual({row['currency']:row['total'] for row in state['payments']},{'ARS':'120.25','USD':'30.00'})
        ars=next(row for row in state['payments'] if row['currency']=='ARS')
        key=str(uuid.uuid4());self.assertEqual(self.pay(ars,request_key=key).status_code,200)
        self.assertEqual(self.pay(ars,request_key=key).status_code,200)
        self.assertEqual(m.StaffReimbursementEvent.query.filter_by(action='payment').count(),1)
        self.assertEqual(self.admin_state()['counts']['payments'],1)

    def test_disabled_flag_blocks_new_requests_but_preserves_existing_review_edits(self):
        self.create();row=self.row();self.card.reimbursements_enabled=False;db.session.commit()
        self.assertEqual(self.create().status_code,403)
        self.assertTrue(self.row()['can_edit'])
        response=self.client.post(self.portal,data=dict(csrf_token='test',request_key=str(uuid.uuid4()),action='save',id=row['id'],revision=row['revision'],amount='120',currency='ARS',concept='Correct taxi fare',description=''))
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(self.row()['amount'],'120.00')

    def test_only_card_owner_has_capability_and_read_only_review_is_forbidden(self):
        other=m.AcademicStaff(full_name='Linked Staff',status='Active',roles='Examiner')
        db.session.add(other);db.session.flush()
        assignment=m.ExamSessionExaminerAssignment(exam_session_id=self.record.id,team_member_id=other.id,participation_status='Confirmed',logistics_type='Does not apply')
        share=m.StaffExamSessionsShare(person_ref=str(other.id),token='linked-staff')
        db.session.add_all([assignment,share]);db.session.flush()
        db.session.add(m.StaffExamSessionSubmission(share_id=share.id,exam_session_id=self.record.id,assignment_type='examiner',assignment_id=assignment.id));db.session.commit()
        self.assertFalse(eligibility(share,self.record)['visible'])
        self.create();row=self.row()
        self.admin_user.is_superadmin=False
        db.session.add(m.UserMenuPermission(user_id=self.admin_user.id,menu_key='staff_payments',can_view=True,can_edit=False));db.session.commit()
        self.assertEqual(self.admin.get('/staff-payments/reimbursements/data?year=2026').status_code,200)
        self.assertEqual(self.review(row['id'],'approve').status_code,403)

    def test_checkbox_autosave_and_upgrade_default_leave_existing_card_fields_intact(self):
        endpoint='/pre-session-control-tower/logistics/cards/'+str(self.card.id)
        values=dict(csrf_token='test',session_year='2026',session_ids=[str(self.record.id)],status='In process',instructions_html='<p>Travel instructions</p>',links='[]',reimbursements_configured='1')
        with patch('app.routes.logistics_actions_are_blocked',return_value=False):
            response=self.admin.post(endpoint,data=values)
        self.assertEqual(response.status_code,200)
        self.assertFalse(self.card.reimbursements_enabled)
        self.assertEqual(self.card.status,'In process');self.assertEqual(self.card.instructions_html,'<p>Travel instructions</p>')
        from sqlalchemy import text
        from app.staff_logistics import ensure_schema
        db.session.execute(text('ALTER TABLE staff_logistics_card DROP COLUMN reimbursements_enabled'));db.session.commit()
        ensure_schema();db.session.expire_all()
        self.assertFalse(self.card.reimbursements_enabled)

    def test_fee_totals_include_all_pages_completed_rows_and_separate_currencies(self):
        rows=[dict(member=self.person,account_id='',total_label='100',currency_label='ARS',
                   session_count=0,sessions=[],invoice_verified=False,payment_completed=index==5,
                   status='Pending',popover_total_label='ARS 100') for index in range(6)]
        rows.append(dict(rows[0],total_label='12',currency_label='USD'))
        with patch('app.routes.build_staff_payment_rows',return_value=rows):
            response=self.admin.get('/staff-payments?session_year=2026&page_size=5')
        self.assertEqual(response.status_code,200)
        html=response.get_data(as_text=True)
        footer=html.split('<tfoot class="staff-fee-totals">')[1].split('</tfoot>')[0]
        self.assertIn('600',footer);self.assertIn('12',footer)
        self.assertIn('ARS',footer);self.assertIn('USD',footer)
        self.assertIn('7 entries',footer)
        self.assertEqual(html.count('<tr data-staff-payment-row '),5)

    def test_portal_section_requires_enabled_session_or_existing_requests(self):
        url='/my-exam-sessions/'+self.share.token+'?session_year=2026'
        def visible():
            with patch('app.routes.today_local',return_value=date(2026,11,13)):
                response=self.client.get(url)
            self.assertEqual(response.status_code,200)
            return 'data-reimbursements-portal' in response.get_data(as_text=True)
        self.card.reimbursements_enabled=False;db.session.commit()
        self.assertFalse(visible())
        self.card.reimbursements_enabled=True;db.session.commit()
        self.assertTrue(visible())
        self.assertEqual(self.create().status_code,200)
        self.card.reimbursements_enabled=False;db.session.commit()
        self.assertTrue(visible())
        item=m.StaffReimbursement.query.one();item.deleted=True;db.session.commit()
        self.assertFalse(visible())

    def test_render_views_original_fee_table_and_portal_capability(self):
        for tab in ['fees','approval','payments']:
            response=self.admin.get('/staff-payments?session_year=2026&tab='+tab)
            self.assertEqual(response.status_code,200,response.get_data(as_text=True)[:500])
            html=response.get_data(as_text=True)
            self.assertIn('Fee payments',html);self.assertIn('Reimbursement approval',html);self.assertIn('Reimbursement payments',html)
            if tab=='fees':self.assertIn('staff-payments-table',html)
        page=self.client.get('/my-exam-sessions/'+self.share.token+'?session_year=2026')
        self.assertEqual(page.status_code,200)
        self.assertIn('data-reimbursement-open=',page.get_data(as_text=True))
        self.assertIn('Logistics reimbursements',page.get_data(as_text=True))
