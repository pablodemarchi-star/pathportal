import io
import json
import unittest
from datetime import date, datetime, timedelta
from unittest.mock import patch
from app import db
from app import models as m
from app import staff_feedback as feedback
from app.routes import LOCAL_TZ
from tests import test_staff_invoice_upload as invoices


class StaffFeedbackTest(unittest.TestCase):
    setUp = invoices.StaffInvoiceUploadTest.setUp
    tearDown = invoices.StaffInvoiceUploadTest.tearDown
    setUpBase = invoices.StaffInvoiceUploadTest.setUpBase
    tearDownBase = invoices.StaffInvoiceUploadTest.tearDownBase
    setUpDrive = invoices.StaffInvoiceUploadTest.setUpDrive
    api = invoices.StaffInvoiceUploadTest.api
    http = invoices.StaffInvoiceUploadTest.http
    folder = invoices.StaffInvoiceUploadTest.folder
    upload = invoices.StaffInvoiceUploadTest.upload

    def pending(self):
        m.StaffFeedbackCompletion.query.delete(); db.session.commit()

    def groups(self):
        return feedback.questionnaire(self.person, feedback.assignments(str(self.person.id),2026),2026,date(2026,12,15))

    def answers(self, named=False):
        values={'identity_mode':'profile' if named else 'anonymous'}
        for group in self.groups():
            for q in group['questions']:
                if q.get('condition'):continue
                values[q['key']]=8 if q['kind']=='scale' else 'No' if q['kind']=='choice' else ''
        return values

    def send(self, values=None, revision=None, client=None, token=None):
        receipt=feedback.receipt_for(str(self.person.id),2026)
        revision=receipt.revision if revision is None and receipt else 0 if revision is None else revision
        return (client or self.portal).post(f'/my-exam-sessions/{token or self.share.token}/staff-feedback/2026',data={
            'csrf_token':self.csrf,'revision':revision,'answers':json.dumps(values if values is not None else self.answers())})

    def admin(self):
        client=self.app.test_client()
        with client.session_transaction() as state:state.update(user='admin',csrf_token='admin-csrf')
        return client

    def reopen(self,client=None):
        receipt=feedback.receipt_for(str(self.person.id),2026)
        return (client or self.admin()).post('/quality-control/staff-feedback/2026/reopen',data={
            'csrf_token':'admin-csrf','person_ref':str(self.person.id),'revision':receipt.revision})

    def exception(self,enabled=True,client=None,revision=None):
        row=feedback.deadline_exception_for(str(self.person.id),2026)
        if revision is None: revision=row.revision if row else 0
        return (client or self.admin()).post('/quality-control/staff-feedback/2026/deadline-exception',data={
            'csrf_token':'admin-csrf','person_ref':str(self.person.id),'revision':revision,'enabled':'1' if enabled else '0'})

    def test_common_deadline_uses_payment_date_minus_27_hours(self):
        settings=m.StaffPaymentSettings.query.first()
        self.assertEqual(feedback.submission_deadline(2026),datetime(2026,12,28,14,tzinfo=LOCAL_TZ))
        self.assertEqual(feedback.submission_deadline(2027),feedback.submission_deadline(2026))
        self.assertEqual(feedback.portal_state(str(self.person.id),2026)['submission_deadline_label'],
                         '28/12/2026 at 02:00 pm (GMT-3)')
        for payment_date, expected in [(date(2027,1,1),datetime(2026,12,31,14,tzinfo=LOCAL_TZ)),
                                       (date(2026,12,28),datetime(2026,12,27,14,tzinfo=LOCAL_TZ))]:
            settings.next_payment_date=payment_date; db.session.commit()
            self.assertEqual(feedback.submission_deadline(2026),expected)
        settings.next_payment_date=None; db.session.commit()
        self.assertIsNone(feedback.submission_deadline(2026))
        state=feedback.portal_state(str(self.person.id),2026)
        self.assertFalse(state['available']); self.assertFalse(state['invoice_allowed'])
        self.assertEqual(state['submission_deadline_label'],'To be confirmed')

    def test_deadline_blocks_both_endpoints_and_exception_is_individual_revocable(self):
        self.pending()
        for second,allowed in [(0,True),(1,False)]:
            with patch('app.staff_feedback.now_local',return_value=datetime(2026,12,28,14,0,second,tzinfo=LOCAL_TZ)):
                self.assertEqual(feedback.portal_state(str(self.person.id),2026)['available'],allowed)
        with patch('app.staff_feedback.now_local',return_value=datetime(2026,12,28,14,1,tzinfo=LOCAL_TZ)):
            self.assertEqual(self.send().status_code,403)
            with patch('app.staff_invoices.upload_document') as drive_upload:
                result=self.upload()
                drive_upload.assert_not_called()
                self.assertIn('The submission deadline was 28/12/2026 at 02:00 pm (GMT-3). Staff feedback and invoice uploads are closed. Please contact Path Examinations to confirm the next scheduled payment date.',result.get_data(as_text=True))
            self.assertEqual(self.exception().status_code,302)
            state=feedback.portal_state(str(self.person.id),2026)
            self.assertTrue(state['available']);self.assertFalse(state['invoice_allowed'])
            other=m.AcademicStaff(full_name='Other staff',status='Active',roles='Examiner')
            db.session.add(other);db.session.flush()
            db.session.add(m.ExamSessionExaminerAssignment(exam_session_id=self.record.id,team_member_id=other.id,participation_status='Confirmed'))
            db.session.commit()
            self.assertFalse(feedback.portal_state(str(other.id),2026)['available'])
            self.assertIsNone(feedback.deadline_exception_for(str(self.person.id),2027))
            self.assertEqual(self.send().status_code,200)
            self.assertTrue(feedback.portal_state(str(self.person.id),2026)['invoice_allowed'])
            self.assertEqual(self.exception(False).status_code,302)
            self.assertFalse(feedback.portal_state(str(self.person.id),2026)['invoice_allowed'])
            self.assertEqual(self.exception().status_code,302)
            self.assertEqual(self.upload().status_code,200)
            self.assertEqual(m.GoogleDriveStaffInvoiceUpload.query.count(),1)
        self.assertEqual(m.StaffSubmissionDeadlineExceptionEvent.query.count(),3)

    def test_exception_cannot_skip_opening_time_and_requires_admin_csrf_revision(self):
        self.pending()
        no_csrf=self.admin().post('/quality-control/staff-feedback/2026/deadline-exception',data={'person_ref':str(self.person.id),'revision':'0','enabled':'1'})
        self.assertEqual(no_csrf.status_code,400)
        self.assertEqual(self.exception().status_code,302)
        self.assertEqual(self.exception(False,revision=0).status_code,409)
        with patch('app.staff_feedback.now_local',return_value=datetime(2026,11,3,16,59,tzinfo=LOCAL_TZ)):
            state=feedback.portal_state(str(self.person.id),2026)
            self.assertTrue(state['deadline_exception']);self.assertFalse(state['available'])
            self.assertEqual(self.send().status_code,403)
        user=m.User(full_name='No edit',email='deadline-read@example.com',department='Management',is_active=True,is_superadmin=False,password_hash='test')
        db.session.add(user);db.session.flush();db.session.add(m.UserMenuPermission(user_id=user.id,menu_key='quality_control',can_view=True,can_edit=False));db.session.commit()
        admin=self.admin()
        with admin.session_transaction() as state:state.update(user_id=user.id,user_email=user.email,user_department=user.department)
        self.assertEqual(self.exception(False,client=admin).status_code,403)
        self.assertTrue(feedback.deadline_exception_for(str(self.person.id),2026).enabled)
        page=admin.get('/quality-control?tab=staff_feedback&session_year=2026')
        self.assertEqual(page.status_code,200)
        self.assertIn('Exception enabled',page.get_data(as_text=True))
        self.assertNotIn('Revoke exception',page.get_data(as_text=True))

    def test_intern_only_profile_has_no_invoicing_section_or_upload_access(self):
        self.person.roles='Intern';db.session.commit()
        html=self.portal.get(self.page).get_data(as_text=True)
        self.assertNotIn('Invoicing instructions',html)
        self.assertNotIn('data-staff-invoice-form',html)
        self.assertFalse(feedback.portal_state(str(self.person.id),2026)['invoice_allowed'])
        with patch('app.staff_invoices.upload_document') as drive_upload:
            self.assertEqual(self.upload().status_code,403)
            drive_upload.assert_not_called()
        self.person.roles='Intern, Examiner';db.session.commit()
        self.assertTrue(feedback.portal_state(str(self.person.id),2026)['invoice_profile_allowed'])
        self.assertIn('Invoicing instructions',self.portal.get(self.page).get_data(as_text=True))

    def test_last_active_assignment_opens_exactly_at_seventeen_and_restricts_invoices(self):
        self.pending()
        for minute,available in [(59,False),(0,True)]:
            instant=datetime(2026,11,3,16 if minute==59 else 17,minute,tzinfo=LOCAL_TZ)
            with patch('app.staff_feedback.now_local',return_value=instant):
                state=feedback.portal_state(str(self.person.id),2026)
                self.assertEqual(state['available'],available)
                if not available:self.assertEqual(self.send().status_code,403)
        with patch('app.staff_invoices.upload_document') as upload:
            response=self.upload()
            upload.assert_not_called()
            self.assertIn('Complete Staff feedback',response.get_data(as_text=True))
        self.assertEqual(self.send().status_code,200)
        later=m.ExamSession(exam_session_name='Later',category='Path School',status='Pending',format='Online',session_date=date(2026,12,20))
        db.session.add(later);db.session.flush()
        assignment=m.ExamSessionSupervisorAssignment(exam_session_id=later.id,team_member_id=self.person.id,participation_status='Pending')
        db.session.add(assignment);db.session.commit()
        with patch('app.staff_feedback.now_local',return_value=datetime(2026,12,19,18,tzinfo=LOCAL_TZ)):
            state=feedback.portal_state(str(self.person.id),2026)
            self.assertTrue(state['completed']);self.assertFalse(state['invoice_allowed'])
        assignment.participation_status='Cancelled';db.session.commit()
        self.assertTrue(feedback.portal_state(str(self.person.id),2026)['invoice_allowed'])

    def test_anonymous_submission_scrubs_identity_preferences_and_reopens_empty(self):
        self.pending()
        values=self.answers()
        values.update(continue_next_year='Yes',explore_roles='Yes',roles=['Supervisor'],other_role='Secret preference',person_ref=str(self.person.id))
        response=self.send(values)
        self.assertEqual(response.status_code,200,response.json)
        item=m.StaffFeedbackResponse.query.one()
        self.assertIsNone(item.person_ref);self.assertIsNone(item.profile_name)
        self.assertEqual(item.entered_name,'')
        answers=json.loads(item.answers_json)
        for key in ('continue_next_year','explore_roles','roles','other_role','person_ref','_revision'):
            self.assertNotIn(key,answers)
        public=self.portal.get(f'/my-exam-sessions/{self.share.token}/staff-feedback/2026').json['state']
        self.assertTrue(public['completed']);self.assertNotIn('values',public);self.assertNotIn('groups',public)
        self.assertEqual(self.reopen().status_code,302)
        self.assertFalse(feedback.portal_state(str(self.person.id),2026)['invoice_allowed'])
        state=self.portal.get(f'/my-exam-sessions/{self.share.token}/staff-feedback/2026').json['state']
        self.assertEqual(state['values'],{})
        self.assertEqual(m.StaffFeedbackResponse.query.count(),1)
        self.assertEqual(self.send().status_code,200)
        self.assertEqual(m.StaffFeedbackResponse.query.count(),2)

    def test_identified_reopen_prefills_latest_and_retains_history(self):
        self.pending()
        self.assertEqual(self.send(self.answers(named=True)).status_code,200)
        self.assertEqual(self.reopen().status_code,302)
        state=self.portal.get(f'/my-exam-sessions/{self.share.token}/staff-feedback/2026').json['state']
        self.assertEqual(state['values']['identity_mode'],'profile')
        self.assertEqual(state['values']['sinapsis'],8)
        values=self.answers(named=True);values['sinapsis']=5
        self.assertEqual(self.send(values).status_code,200)
        self.assertEqual(self.reopen().status_code,302)
        state=self.portal.get(f'/my-exam-sessions/{self.share.token}/staff-feedback/2026').json['state']
        self.assertEqual(state['values']['sinapsis'],5)
        self.assertEqual(m.StaffFeedbackResponse.query.filter_by(person_ref=str(self.person.id)).count(),2)
        self.assertEqual(m.StaffFeedbackReopenEvent.query.count(),2)
        history=self.admin().get('/quality-control?tab=staff_feedback&session_year=2026')
        self.assertEqual(history.status_code,200)
        self.assertIn('Submission 1',history.get_data(as_text=True))
        self.assertIn('Submission 2',history.get_data(as_text=True))

    def test_multiple_portal_links_share_one_annual_receipt_and_reject_duplicate(self):
        self.pending()
        self.assertEqual(self.send().status_code,200)
        self.share.token='another-feedback-link';db.session.commit()
        self.assertEqual(self.send(token=self.share.token,revision=0).status_code,409)
        self.assertEqual(m.StaffFeedbackResponse.query.count(),1)
        self.assertTrue(self.portal.get(f'/my-exam-sessions/{self.share.token}/staff-feedback/2026').json['state']['completed'])

    def test_server_validation_skips_and_conditional_roles(self):
        self.pending()
        values=self.answers(named=True);values['sinapsis']=11
        self.assertEqual(self.send(values).status_code,400)
        values=self.answers(named=True);values['both_modules']='not_applicable';values['online_support']='not_applicable'
        values['explore_roles']='Yes';values['roles']=[]
        self.assertEqual(self.send(values).status_code,400)
        values['roles']=['Supervisor']
        self.assertEqual(self.send(values).status_code,400,'Existing profile roles cannot be selected')
        values['roles']=['Other (not listed above)'];values['other_role']=''
        self.assertEqual(self.send(values).status_code,400)
        values['other_role']='Academic mentoring'
        self.assertEqual(self.send(values).status_code,200)
        self.assertEqual(json.loads(m.StaffFeedbackResponse.query.one().answers_json)['both_modules'],'not_applicable')

    def test_sections_use_confirmed_participation_current_year_and_started_in(self):
        self.person.started_in='2026'
        self.record.format='Onsite';db.session.commit()
        groups=self.groups();numbers=[g['number'] for g in groups]
        self.assertIn(5,numbers);self.assertNotIn(4,numbers);self.assertNotIn(6,numbers)
        looking=next(g for g in groups if g['number']==7)['questions']
        self.assertEqual(looking[0]['key'],'academic_improvements');self.assertEqual(looking[0]['number'],'7.1')
        self.assignment.is_remote=True;db.session.commit()
        groups=self.groups();self.assertNotIn(5,[g['number'] for g in groups])
        roleq=next(q for g in groups for q in g['questions'] if q['key']=='roles')
        self.assertNotIn('Remote Supervisor',roleq['choices']);self.assertIn('Emergency Contact',roleq['choices'])
        self.record.emergency_contact_member_id=self.person.id
        self.record.emergency_contact_participation_status='Confirmed';db.session.commit()
        roleq=next(q for g in self.groups() for q in g['questions'] if q['key']=='roles')
        self.assertNotIn('Emergency Contact',roleq['choices'])

    def test_existing_invoice_stays_and_feedback_button_remains_available(self):
        self.assertEqual(self.upload().status_code,200)
        self.pending()
        html=self.portal.get(self.page).get_data(as_text=True)
        self.assertIn('data-feedback-open',html)
        self.assertIn('Uploaded invoice:',html)
        self.assertEqual(m.GoogleDriveStaffInvoiceUpload.query.count(),1)
        self.assertEqual(self.send().status_code,200)
        self.assertEqual(m.GoogleDriveStaffInvoiceUpload.query.count(),1)

    def test_quality_control_pending_responses_and_permissions(self):
        self.pending()
        admin=self.admin()
        page=admin.get('/quality-control?tab=staff_feedback&session_year=2026')
        self.assertEqual(page.status_code,200)
        self.assertIn(self.person.full_name,page.get_data(as_text=True));self.assertIn('Pending',page.get_data(as_text=True))
        self.assertEqual(self.send().status_code,200)
        item=m.StaffFeedbackResponse.query.one()
        detail=admin.get(f'/quality-control/staff-feedback/responses/{item.id}')
        self.assertEqual(detail.status_code,200);self.assertIn('Anonymous response',detail.get_data(as_text=True))
        self.assertNotIn(self.person.full_name,detail.get_data(as_text=True))
        self.assertEqual(self.portal.get(f'/quality-control/staff-feedback/responses/{item.id}').status_code,302)
        user=m.User(full_name='View only',email='feedback-view@example.com',department='Management',is_active=True,is_superadmin=False,password_hash='test')
        db.session.add(user);db.session.flush();db.session.add(m.UserMenuPermission(user_id=user.id,menu_key='quality_control',can_view=True,can_edit=False));db.session.commit()
        with admin.session_transaction() as state:state.update(user_id=user.id,user_department=user.department,user_email=user.email)
        self.assertEqual(admin.get(f'/quality-control/staff-feedback/responses/{item.id}').status_code,200)
        self.assertEqual(self.reopen(admin).status_code,403)

    def test_identity_choice_is_explicit_and_cannot_be_forged_with_a_name(self):
        self.pending()
        values=self.answers();values.pop('identity_mode');values['full_name']='A supplied name'
        self.assertEqual(self.send(values).status_code,400)
        values['identity_mode']='invalid'
        self.assertEqual(self.send(values).status_code,400)
        self.assertEqual(m.StaffFeedbackResponse.query.count(),0)
        values['identity_mode']='anonymous'
        self.assertEqual(self.send(values).status_code,200)
        item=m.StaffFeedbackResponse.query.one()
        self.assertIsNone(item.person_ref);self.assertEqual(item.entered_name,'')

    def test_csrf_and_role_exclusion(self):
        self.pending()
        response=self.portal.post(f'/my-exam-sessions/{self.share.token}/staff-feedback/2026',data={'answers':json.dumps(self.answers()),'revision':'0'})
        self.assertEqual(response.status_code,400)
        self.person.roles='Intern';db.session.commit()
        self.assertEqual(self.send().status_code,404)
