import json
import unittest
from datetime import date, datetime, timezone
from unittest.mock import patch
from app import db, models as m
from app.return_package import presentation
from app.final_checks import return_configuration_complete
from tests import test_return_arrival as fixtures


class ReturnPackageTest(unittest.TestCase):
    setUpBase=fixtures.ReturnArrivalTest.setUpBase
    tearDown=fixtures.ReturnArrivalTest.tearDown
    peer=fixtures.ReturnArrivalTest.peer

    def setUp(self):
        fixtures.ReturnArrivalTest.setUp(self)
        self.clock=patch('app.return_package.local_today',return_value=date(2026,11,15))
        self.clock.start();self.addCleanup(self.clock.stop)
        self.url=f'/pre-session-control-tower/post/sessions/{self.record.id}/return-package'
        self.control.return_estimated_arrival_date=date(2026,11,20)
        db.session.commit()

    def state(self):
        response=self.client.get(self.url)
        self.assertEqual(response.status_code,200,response.get_data(as_text=True))
        return response.json['state']

    def post(self,action,**fields):
        revision=fields.pop('revision',self.state()['revision'])
        return self.client.post(self.url,data={'csrf_token':'test','revision':revision,'action':action,'confirm_receipt':'1','received_location':'Depot',**fields})

    def test_gate_boundaries_estimate_and_receipt_are_both_required(self):
        self.complete_records()
        self.assertEqual(presentation(self.record,today=date(2026,11,10))['gate'],'BLOCKED')
        self.assertEqual(presentation(self.record,today=date(2026,11,11))['gate'],'SEMI-UNBLOCKED')
        self.assertEqual(presentation(self.record,today=date(2026,11,20))['gate'],'SEMI-UNBLOCKED')
        self.control.return_received_date=date(2026,11,15)
        self.control.return_received_at=datetime.now(timezone.utc)
        self.control.return_received_location='Depot'
        db.session.commit()
        self.assertEqual(presentation(self.record,today=date(2026,11,19))['gate'],'SEMI-UNBLOCKED')
        self.assertEqual(presentation(self.record,today=date(2026,11,20))['gate'],'UNBLOCKED')
        self.control.return_estimated_arrival_date=None;db.session.commit()
        self.assertEqual(presentation(self.record,today=date(2026,11,21))['gate'],'SEMI-UNBLOCKED')

    def test_early_receipt_is_atomic_and_reconfirmation_updates_prechecks(self):
        first=self.post('early',actual_arrival_date='14/11/2026')
        self.assertEqual(first.status_code,409)
        self.assertTrue(first.json['confirmation_required'])
        self.assertIsNone(self.control.return_received_date)
        self.assertEqual(self.control.return_estimated_arrival_date,date(2026,11,20))
        accepted=self.post('early',actual_arrival_date='14/11/2026',confirm_early='1')
        self.assertEqual(accepted.status_code,200,accepted.json)
        self.assertEqual(accepted.json['state']['gate'],'SEMI-UNBLOCKED')
        self.assertEqual(self.control.return_received_date,date(2026,11,14))
        self.assertEqual(self.control.return_estimated_arrival_date,date(2026,11,14))
        self.assertIn('20/11/2026 → 14/11/2026',accepted.json['state']['history'][0]['text'])
        self.assertEqual(accepted.json['state']['history'][0]['by'],'admin')

    def test_actual_receipt_is_between_last_combined_session_and_today(self):
        peer,other=self.peer(date(2026,11,13))
        other.return_estimated_arrival_date=date(2026,11,20);db.session.commit()
        for value in ['12/11/2026','16/11/2026','31/11/2026','2026-11-14']:
            self.assertEqual(self.post('early',actual_arrival_date=value,confirm_early='1').status_code,400)
        result=self.post('early',actual_arrival_date='13/11/2026',confirm_early='1')
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(other.return_received_date,date(2026,11,13))
        self.assertEqual(other.return_estimated_arrival_date,date(2026,11,13))
        self.assertEqual({row['gate'] for row in result.json['states']},{'SEMI-UNBLOCKED'})

    def test_late_receipt_does_not_rewrite_the_estimate(self):
        self.control.return_estimated_arrival_date=date(2026,11,12);db.session.commit()
        self.assertTrue(self.state()['overdue'])
        result=self.post('receive',actual_arrival_date='01/01/2000')
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(result.json['state']['gate'],'SEMI-UNBLOCKED')
        self.assertFalse(result.json['state']['overdue'])
        self.assertEqual(self.control.return_estimated_arrival_date,date(2026,11,12))
        self.assertEqual(self.post('delay',estimated_arrival_date='20/11/2026').status_code,400)

    def test_overdue_begins_next_day_and_delay_updates_all_combined_sessions(self):
        peer,other=self.peer(date(2026,11,11))
        self.control.return_estimated_arrival_date=other.return_estimated_arrival_date=date(2026,11,12)
        db.session.commit()
        self.assertFalse(presentation(self.record,today=date(2026,11,12))['overdue'])
        self.assertTrue(presentation(self.record,today=date(2026,11,13))['overdue'])
        for value in ['12/11/2026','14/11/2026']:
            self.assertEqual(self.post('delay',estimated_arrival_date=value).status_code,400)
        result=self.post('delay',estimated_arrival_date='15/11/2026')
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(other.return_estimated_arrival_date,date(2026,11,15))
        self.assertEqual(result.json['state']['gate'],'SEMI-UNBLOCKED')
        self.assertFalse(result.json['state']['overdue'])
        self.assertIn('12/11/2026 → 15/11/2026',result.json['state']['history'][0]['text'])

    def test_year_exception_is_only_available_through_delay_and_stays_complete(self):
        self.control.return_estimated_arrival_date=date(2026,11,12);db.session.commit()
        result=self.post('delay',estimated_arrival_date='03/01/2027')
        self.assertEqual(result.status_code,200,result.json)
        self.assertTrue(self.control.return_arrival_year_override)
        self.assertTrue(result.json['arrival']['extended'])
        self.assertTrue(return_configuration_complete(self.record,self.control))
        from app.return_arrival import reconcile
        reconcile(self.record,self.control);db.session.commit()
        self.assertEqual(self.control.return_estimated_arrival_date,date(2027,1,3))
        rejected=self.client.post(f'/pre-session-control-tower/sessions/{self.record.id}/return-estimated-arrival',
            data={'csrf_token':'test','estimated_arrival_date':'04/01/2027'})
        self.assertEqual(rejected.status_code,400)
        self.assertEqual(self.control.return_estimated_arrival_date,date(2027,1,3))
        with patch('app.return_package.local_today',return_value=date(2027,1,2)):
            accepted=self.post('early',actual_arrival_date='02/01/2027',confirm_early='1')
        self.assertEqual(accepted.status_code,200,accepted.json)
        self.assertTrue(return_configuration_complete(self.record,self.control))

    def test_blocked_security_and_stale_request_do_not_change_records(self):
        with patch('app.return_package.local_today',return_value=self.record.session_date):
            self.assertEqual(self.post('early',actual_arrival_date='10/11/2026',confirm_early='1').status_code,403)
        self.assertEqual(self.post('receive').status_code,400)
        self.assertEqual(self.post('early',revision='stale',actual_arrival_date='14/11/2026',confirm_early='1').status_code,409)
        response=self.client.post(self.url,data={'csrf_token':'bad','action':'delay'})
        self.assertEqual(response.status_code,403)
        self.assertIsNone(self.control.return_received_at)
        for format_name in ['Online','Online at exam centre']:
            self.record.format=format_name;db.session.commit()
            self.assertEqual(self.client.get(self.url).status_code,404)

    def test_prechecks_changes_and_exam_day_estimate_update_gate(self):
        self.complete_records()
        self.control.return_received_date=self.record.session_date
        self.control.return_received_at=datetime.now(timezone.utc)
        self.control.return_received_location='Depot'
        self.control.return_estimated_arrival_date=self.record.session_date;db.session.commit()
        self.assertEqual(presentation(self.record,today=self.record.session_date)['gate'],'BLOCKED')
        self.assertEqual(self.state()['gate'],'UNBLOCKED')
        result=self.client.post(f'/pre-session-control-tower/sessions/{self.record.id}/return-estimated-arrival',
            data={'csrf_token':'test','estimated_arrival_date':'20/11/2026'})
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(self.state()['gate'],'SEMI-UNBLOCKED')

    def test_view_only_users_can_read_but_cannot_confirm_receipt(self):
        with patch('app.routes.user_can_edit',return_value=False):
            self.assertFalse(self.state()['can_edit'])
            result=self.post('early',actual_arrival_date='14/11/2026',confirm_early='1')
            self.assertEqual(result.status_code,403)
        self.assertIsNone(self.control.return_received_at)

    def test_revised_estimate_after_opening_rejects_old_confirmation(self):
        revision=self.state()['revision']
        self.control.return_estimated_arrival_date=date(2026,11,21);db.session.commit()
        result=self.post('early',revision=revision,actual_arrival_date='14/11/2026',confirm_early='1')
        self.assertEqual(result.status_code,409)
        self.assertTrue(result.json['conflict'])
        self.assertIsNone(self.control.return_received_date)

    def test_delay_exception_does_not_extend_beyond_the_following_year(self):
        self.control.return_estimated_arrival_date=date(2026,11,12);db.session.commit()
        result=self.post('delay',estimated_arrival_date='01/01/2028')
        self.assertEqual(result.status_code,400)
        self.assertEqual(self.control.return_estimated_arrival_date,date(2026,11,12))


    def test_receipt_requires_a_valid_location_before_early_confirmation(self):
        for location in ['', 'Other', 'depot']:
            with self.subTest(location=location):
                result=self.post('early',actual_arrival_date='14/11/2026',confirm_early='1',received_location=location)
                self.assertEqual(result.status_code,400,result.json)
                self.assertIn('Depot or Delivery point',result.json['error'])
                self.assertIsNone(self.control.return_received_date)
                self.assertIsNone(self.control.return_received_location)

    def test_delivery_point_is_stored_and_replicated_to_combined_sessions(self):
        peer,other=self.peer(date(2026,11,13))
        other.return_estimated_arrival_date=date(2026,11,20);db.session.commit()
        result=self.post('early',actual_arrival_date='14/11/2026',confirm_early='1',received_location='Delivery point')
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(self.control.return_received_location,'Delivery point')
        self.assertEqual(other.return_received_location,'Delivery point')
        self.assertEqual(result.json['state']['received_location'],'Delivery point')
        self.assertTrue(all(row['received_location']=='Delivery point' for row in result.json['states']))
        self.assertIn('Delivery point',result.json['state']['history'][0]['text'])

    def test_post_controls_use_package_gate_design_and_required_location(self):
        html=self.client.get('/pre-session-control-tower?view=post&session_year=2026').get_data(as_text=True)
        self.assertIn('packages-gate-chip packages-gate-semi-unblocked',html)
        self.assertIn('data-rp-gate-path',html)
        self.assertIn('<select name="received_location" disabled>',html)
        self.assertIn('<option value="Depot">Depot</option>',html)
        self.assertIn('<option value="Delivery point">Delivery point</option>',html)
        self.assertNotIn('class="rp-availability',html)
        self.assertNotIn('<script',html.split('<title>',1)[1].split('</title>',1)[0])
        self.assertLess(html.index('data-return-package-dialog'),html.index('/js/return_package.js'))

    def test_admin_action_and_radio_availability_follow_current_estimate(self):
        before=presentation(self.record,today=date(2026,11,19))
        self.assertTrue(before['can_early'])
        self.assertFalse(before['action_due'])
        self.assertFalse(before['can_receive'])
        due=presentation(self.record,today=date(2026,11,20))
        self.assertTrue(due['action_due'])
        self.assertTrue(due['can_receive'])
        self.assertTrue(due['can_delay'])
        self.assertEqual(due['department'],'ADMIN')
        self.assertFalse(due['overdue'])
        self.assertTrue(presentation(self.record,today=date(2026,11,21))['overdue'])
        with patch('app.return_package.local_today',return_value=date(2026,11,20)):
            delayed=self.post('delay',estimated_arrival_date='25/11/2026')
        self.assertEqual(delayed.status_code,200,delayed.json)
        self.assertFalse(delayed.json['state']['action_due'])
        with patch('app.return_package.local_today',return_value=date(2026,11,25)):
            received=self.post('receive')
        self.assertEqual(received.status_code,200,received.json)
        self.assertEqual(self.control.return_received_date,date(2026,11,25))
        self.assertFalse(received.json['state']['action_due'])

    def test_admin_my_actions_and_post_table_include_arrival_task(self):
        user=m.User(full_name='QA Admin',email='qa@example.com',department='Admin',is_superadmin=True,is_active=True,password_hash='test')
        db.session.add(user)
        self.control.return_estimated_arrival_date=date(2026,11,12)
        db.session.commit()
        with self.client.session_transaction() as session:
            session.update(user='QA Admin',user_id=user.id,user_email=user.email,user_department='Admin')
        response=self.client.get('/my-actions?session_year=2026&actions_section=return_package')
        self.assertEqual(response.status_code,200)
        html=response.get_data(as_text=True)
        self.assertIn('Confirm return package arrival with Logistics/Management',html)
        self.assertIn('open_return_package=',html)
        post=self.client.get('/pre-session-control-tower?view=post&session_year=2026')
        self.assertEqual(post.status_code,200)
        self.assertIn('data-return-package-due="1"',post.get_data(as_text=True))
        self.assertIn('Confirm return package arrival with Logistics/Management',post.get_data(as_text=True))

    def test_missing_estimate_blocks_all_receipt_updates(self):
        self.control.return_estimated_arrival_date=None
        db.session.commit()
        state=self.state()
        for key in ['can_early','can_receive','can_delay','action_due']:
            self.assertFalse(state[key])
        self.assertEqual(state['message'],'Set the estimated arrival date in Final checks.')
        for action in ['early','receive','delay']:
            result=self.post(action,actual_arrival_date='14/11/2026',confirm_early='1',estimated_arrival_date='25/11/2026')
            self.assertEqual(result.status_code,400,result.json)
        self.assertIsNone(self.control.return_received_date)
        self.assertIsNone(self.control.return_estimated_arrival_date)

    def test_combined_returns_produce_one_admin_action_per_session(self):
        peer,other=self.peer(date(2026,11,11))
        self.control.return_estimated_arrival_date=other.return_estimated_arrival_date=date(2026,11,12)
        db.session.commit()
        user=m.User(full_name='QA Admin',email='combined@example.com',department='Admin',is_superadmin=True,is_active=True,password_hash='test')
        db.session.add(user);db.session.commit()
        with self.client.session_transaction() as session:
            session.update(user='QA Admin',user_id=user.id,user_email=user.email,user_department='Admin')
        response=self.client.get('/my-actions?session_year=2026&actions_section=return_package')
        self.assertEqual(response.status_code,200)
        html=response.get_data(as_text=True)
        self.assertEqual(html.count('Confirm return package arrival with Logistics/Management'),2)
        for record in [self.record,peer]:
            marker=f'data-my-action-section="return_package" data-my-action-session="{record.id}"'
            self.assertIn(marker,html)
            row=html.split(marker,1)[1].split('</tr>',1)[0]
            self.assertIn(record.exam_session_name,row)
            self.assertIn(f'open_return_package={record.id}',row)
            self.assertEqual(row.count('class="bundle-session-date"'),1)

    def complete_records(self, record=None):
        from app.post_attendance import modules
        record=record or self.record
        for module in modules(record):
            document=m.AttendanceDocument(file_id=f'gate-{record.id}-{module}',folder_id='test',filename='Submitted.xlsx',mime_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            db.session.add(document)
            db.session.add(m.ReturnSubmittedExam(exam_session_id=record.id,module=module,candidates=1,document=document))
        db.session.commit()

    def test_unblocked_requires_own_documents_and_reopens_if_a_document_is_removed(self):
        self.control.return_estimated_arrival_date=date(2026,11,12)
        self.control.return_received_date=date(2026,11,14)
        self.control.return_received_at=datetime.now(timezone.utc)
        self.control.return_received_location='Depot'
        db.session.commit()
        self.assertEqual(self.state()['gate'],'SEMI-UNBLOCKED')
        self.complete_records()
        self.assertEqual(self.state()['gate'],'UNBLOCKED')
        item=m.ReturnSubmittedExam.query.filter_by(exam_session_id=self.record.id).one()
        item.candidates=None;db.session.commit()
        self.assertEqual(self.state()['gate'],'SEMI-UNBLOCKED')
        item.candidates=1;item.document=None;db.session.commit()
        self.assertEqual(self.state()['gate'],'SEMI-UNBLOCKED')

    def test_combined_return_unlocks_each_session_using_only_its_own_documents(self):
        peer,other=self.peer(date(2026,11,13))
        for control in [self.control,other]:
            control.return_estimated_arrival_date=date(2026,11,14)
            control.return_received_date=date(2026,11,14)
            control.return_received_at=datetime.now(timezone.utc)
            control.return_received_location='Delivery point'
        db.session.commit()
        self.complete_records()
        self.assertEqual(self.state()['gate'],'UNBLOCKED')
        self.assertEqual(presentation(peer,today=date(2026,11,15))['gate'],'SEMI-UNBLOCKED')
        self.complete_records(peer)
        self.assertEqual(presentation(peer,today=date(2026,11,15))['gate'],'UNBLOCKED')

    def test_progress_ignores_delays_and_counts_saved_section_actions(self):
        self.assertEqual(self.state()['progress'],'Not started')
        with patch('app.return_package.local_today',return_value=date(2026,11,21)):
            response=self.post('delay',estimated_arrival_date='25/11/2026')
            self.assertEqual(response.status_code,200,response.json)
            self.assertEqual(response.json['state']['progress'],'Not started')
        item=m.ReturnSubmittedExam(exam_session_id=self.record.id,module='Speaking',candidates=1)
        db.session.add(item);db.session.commit()
        self.assertEqual(self.state()['progress'],'In progress')
