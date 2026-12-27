import json
import unittest
from datetime import date, datetime
from unittest.mock import patch
from app import db
from app import models as m
from app import staff_feedback as feedback
from app.routes import LOCAL_TZ
from tests import test_staff_feedback as regular


class SeniorFeedbackTest(unittest.TestCase):
    setUp = regular.StaffFeedbackTest.setUp
    tearDown = regular.StaffFeedbackTest.tearDown
    setUpBase = regular.StaffFeedbackTest.setUpBase
    tearDownBase = regular.StaffFeedbackTest.tearDownBase
    setUpDrive = regular.StaffFeedbackTest.setUpDrive
    api = regular.StaffFeedbackTest.api
    http = regular.StaffFeedbackTest.http
    folder = regular.StaffFeedbackTest.folder
    upload = regular.StaffFeedbackTest.upload
    pending = regular.StaffFeedbackTest.pending
    admin = regular.StaffFeedbackTest.admin

    def senior(self):
        self.person.seniority = True
        self.record.format = 'Onsite'
        self.pending()
        db.session.commit()

    def send(self, answers, action='save', revision=None, confirm=False):
        row = feedback.receipt_for(str(self.person.id), 2026)
        return self.portal.post(f'/my-exam-sessions/{self.share.token}/staff-feedback/2026', data={
            'csrf_token':self.csrf, 'revision':str(revision if revision is not None else row.revision if row else 0),
            'action':action, 'answers':json.dumps(answers), 'confirm_incomplete':'1' if confirm else '0'})

    def test_opening_ignores_later_online_and_excluded_assignments(self):
        self.senior()
        for format_name, day, status in [('Online',10,'Confirmed'),('Onsite',12,'Cancelled'),('Online at exam centre',14,'Declined')]:
            session = m.ExamSession(exam_session_name=format_name, category='Path School', status='Pending',
                format=format_name, session_date=date(2026,11,day))
            db.session.add(session); db.session.flush()
            db.session.add(m.ExamSessionSupervisorAssignment(exam_session_id=session.id,team_member_id=self.person.id,participation_status=status))
        db.session.commit()
        for hour, available in [(16,False),(17,True)]:
            with patch('app.staff_feedback.now_local', return_value=datetime(2026,11,3,hour,tzinfo=LOCAL_TZ)):
                state = feedback.portal_state(str(self.person.id),2026)
                self.assertEqual(state['available'], available)
                self.assertFalse(state['invoice_allowed'])
        self.record.format = 'Online at exam centre'; db.session.commit()
        self.assertTrue(feedback.portal_state(str(self.person.id),2026)['available'])

    def test_manual_draft_qc_submit_and_lockout(self):
        self.senior()
        page = self.portal.get(f'/my-exam-sessions/{self.share.token}/senior-feedback/2026')
        self.assertEqual(page.status_code,200)
        self.assertIn(b'Save for later',page.data)
        self.assertIn(b'class="sf-ratings"', page.data)
        self.assertNotIn(b'<select', page.data)
        self.assertEqual(m.StaffFeedbackResponse.query.count(),0)
        result = self.send({'additional_comments':'A saved observation','overall_period':8})
        self.assertEqual(result.status_code,200)
        self.assertFalse(feedback.portal_state(str(self.person.id),2026)['invoice_allowed'])
        item = m.StaffFeedbackResponse.query.one()
        self.assertEqual(item.person_ref,str(self.person.id))
        qc = self.admin().get('/quality-control?tab=staff_feedback&session_year=2026')
        self.assertEqual(qc.status_code,200)
        self.assertIn(b'View draft',qc.data)
        detail = self.admin().get(f'/quality-control/staff-feedback/responses/{item.id}')
        self.assertIn(b'A saved observation',detail.data)
        state = self.portal.get(f'/my-exam-sessions/{self.share.token}/staff-feedback/2026').json['state']
        self.assertEqual(state['values']['additional_comments'],'A saved observation')
        restored = self.portal.get(f'/my-exam-sessions/{self.share.token}/senior-feedback/2026')
        self.assertIn(b'value="8" data-rating="overall_period" checked', restored.data)
        self.assertEqual(self.send({'additional_comments':'stale'},revision=0).status_code,409)
        result = self.send({'additional_comments':'Final observation'},action='submit')
        self.assertEqual(result.status_code,400)
        self.assertTrue(result.json['needs_confirmation'])
        self.assertGreater(result.json['unanswered'],0)
        self.assertEqual(self.send({'additional_comments':'Final observation'},action='submit',confirm=True).status_code,200)
        self.assertEqual(m.StaffFeedbackResponse.query.count(),1)
        self.assertTrue(feedback.portal_state(str(self.person.id),2026)['invoice_allowed'])
        state = self.portal.get(f'/my-exam-sessions/{self.share.token}/staff-feedback/2026').json['state']
        self.assertNotIn('values',state)
        self.assertNotIn('groups',state)
        self.assertEqual(self.send({},action='save').status_code,409)
        self.assertEqual(self.portal.get(f'/my-exam-sessions/{self.share.token}/senior-feedback/2026').status_code,302)

    def test_validation_identity_and_no_bypass(self):
        self.senior()
        self.assertEqual(self.send({'overall_period':True}).status_code,400)
        self.assertEqual(self.send({'additional_comments':'x'*5001}).status_code,400)
        self.assertEqual(self.send({'identity_mode':'anonymous','additional_comments':'Saved'}).status_code,200)
        self.assertEqual(m.StaffFeedbackResponse.query.one().person_ref,str(self.person.id))
        with patch('app.staff_feedback.now_local', return_value=datetime(2026,11,3,16,tzinfo=LOCAL_TZ)):
            self.assertEqual(self.send({}).status_code,403)
        with patch('app.staff_feedback.now_local', return_value=datetime(2026,12,28,14,1,tzinfo=LOCAL_TZ)):
            self.assertEqual(self.send({}).status_code,403)

    def test_regular_users_cannot_open_senior_form(self):
        self.assertEqual(self.portal.get(f'/my-exam-sessions/{self.share.token}/senior-feedback/2026').status_code,404)
