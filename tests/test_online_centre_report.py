import json
import unittest
from datetime import datetime
from unittest.mock import patch
from app import db,models as m
from tests import test_staff_session_report as fixtures

class OnlineCentreReportTest(unittest.TestCase):
    setUpBase=fixtures.StaffSessionReportTest.setUp
    tearDown=fixtures.StaffSessionReportTest.tearDown
    post=fixtures.StaffSessionReportTest.post

    def setUp(self):
        self.setUpBase()
        self.record.format='Online at exam centre'
        self.record.modules='Reading and writing,Listening and speaking'
        self.app.config['STAFF_END_OF_SESSION_REPORT_URL']='https://example.com/old-report'
        db.session.commit()

    def test_native_form_same_online_sections_no_checks_or_external_link(self):
        page=self.client.get('/my-exam-sessions/'+self.share.token).get_data(as_text=True)
        self.assertIn('data-online-report-flow',page)
        self.assertIn('Candidate IT issues',page)
        self.assertIn('Listening and Speaking module completion',page)
        self.assertIn('Reading and Writing module verification',page)
        self.assertNotIn('data-staff-end-checks ',page)
        self.assertNotIn('https://example.com/old-report',page)
        self.assertNotIn('Exam return package verification',page)

    def test_same_validations_and_success_without_onsite_requirements(self):
        self.assertEqual(self.post(it_issues='').status_code,400)
        self.assertEqual(self.post(rw_files_uploaded_checked='').status_code,400)
        self.assertEqual(self.post(recordings_reminder_confirmed='').status_code,400)
        self.assertEqual(self.post(component_completion='').status_code,400)
        self.record.digitalised_exams_url='';db.session.commit()
        self.assertEqual(self.post().status_code,400)
        self.record.digitalised_exams_url='https://drive.google.com/drive/folders/records'
        self.record.session_pictures_folder_url='';db.session.commit()
        result=self.post(_feedback_submitted=False,facilities_outcome='',emergency_pack_outcome='',marketing_confirmed='',centre_feedback_confirmed='',comments_listening='Listening note')
        self.assertEqual(result.status_code,200,result.json)
        saved=m.StaffExamSessionReport.query.one()
        self.assertEqual(saved.facilities_outcome,'')
        self.assertEqual(saved.emergency_pack_outcome,'')
        self.assertEqual(json.loads(saved.module_comments)['listening'],'Listening note')
        self.assertEqual(self.post().status_code,409)

    def test_pending_blocked_remote_confirmed_can_submit(self):
        self.assignment.participation_status='Pending';db.session.commit()
        self.assertEqual(self.post().status_code,403)
        self.assignment.participation_status='Confirmed';self.assignment.is_remote=True;db.session.commit()
        self.assertEqual(self.post().status_code,200)

    def test_two_argentina_calendar_days_only(self):
        from app.routes import staff_report_available
        for instant,expected in [('2026-11-13T02:59:59+00:00',False),('2026-11-13T03:00:00+00:00',True),('2026-11-14T02:59:59+00:00',True),('2026-11-14T03:00:00+00:00',True),('2026-11-15T02:59:59+00:00',True),('2026-11-15T03:00:00+00:00',False)]:
            self.assertEqual(staff_report_available(self.record,datetime.fromisoformat(instant)),expected)
        with patch('app.routes.staff_report_available',return_value=False):
            self.assertEqual(self.client.post(self.url,data={'csrf_token':'test'}).status_code,403)

    def test_delete_legacy_checks_and_reject_stale_checklist_requests(self):
        db.session.add(m.StaffExamSessionEndChecks(submission_id=self.submission.id,attendance=True,return_papers=True,recordings=True,audiovisual=True,end_report=True,centre_feedback=True))
        other=m.ExamSession(exam_session_name='Preserve Online',format='Online',category='Path School',status='Pending',session_date=self.record.session_date,shifts='Morning',modules='Speaking')
        db.session.add(other);db.session.flush()
        submission=m.StaffExamSessionSubmission(share_id=self.share.id,exam_session_id=other.id,assignment_type='supervisor',assignment_id=self.assignment.id)
        db.session.add(submission);db.session.flush();db.session.add(m.StaffExamSessionEndChecks(submission_id=submission.id,attendance=True));db.session.commit()
        from app.shared_staff_report import discard_legacy_checks
        discard_legacy_checks()
        self.assertEqual(m.StaffExamSessionEndChecks.query.count(),1)
        self.assertEqual(m.StaffExamSessionEndChecks.query.one().submission_id,submission.id)
        response=self.client.post(self.url.replace('/report','/end-checks'),data={'csrf_token':'test','check':'attendance','checked':'1'})
        self.assertEqual(response.status_code,404)

    def test_next_day_submission_and_rendered_expiration(self):
        data=dict(csrf_token='test',schedule_outcome='There were no delays',absent_candidates_checked='1',submitted_candidates_checked='1',rw_files_uploaded_checked='1',rw_files_matched_checked='1',listening_files_uploaded_checked='1',listening_files_matched_checked='1',examiner_marks_checked='1',recordings_reminder_confirmed='1',component_completion='complete',it_issues='0')
        with patch('app.routes.datetime',wraps=datetime) as clock:
            clock.now.return_value=datetime.fromisoformat('2026-11-14T18:00:00+00:00')
            page=self.client.get('/my-exam-sessions/'+self.share.token).get_data(as_text=True)
            self.assertIn('data-closes-at="2026-11-15T00:00:00-03:00"',page)
            self.assertIn('on the exam day and the following day',page)
            response=self.client.post(self.url,data=data)
        self.assertEqual(response.status_code,200,response.json)
        with patch('app.routes.datetime',wraps=datetime) as clock:
            clock.now.return_value=datetime.fromisoformat('2026-11-15T03:00:00+00:00')
            self.assertEqual(self.client.post(self.url,data=data).status_code,403)
