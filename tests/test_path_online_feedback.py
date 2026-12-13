import unittest
from datetime import datetime, timezone
from app import db,models as m
from app.exam_centre_feedback import feedback_complete,feedback_requirements
from app.session_reports import load_report_rows
from app.session_form_access import targets
from app.session_form_actions import action_rows
from tests import test_staff_session_report as staff,test_session_reports as reports


class PathOnlineFeedbackTest(unittest.TestCase):
    setUp=staff.StaffSessionReportTest.setUp
    tearDown=staff.StaffSessionReportTest.tearDown
    post=staff.StaffSessionReportTest.post
    admin_client=reports.SessionReportsTest.admin_client

    def configure(self):
        self.record.format='Online'
        self.record.exam_session_organised_by='Path Examinations'
        db.session.commit()
        response=self.post()
        self.assertEqual(response.status_code,200,response.json)

    def test_no_main_feedback_requirement_pending_alert_or_completion_block_for_both_online_formats(self):
        self.configure();admin,_=self.admin_client()
        for format_name in ['Online','Online at exam centre']:
            with self.subTest(format=format_name):
                self.record.format=format_name;db.session.commit()
                self.assertEqual(feedback_requirements(self.record),[])
                self.assertTrue(feedback_complete(self.record))
                row=load_report_rows(2026,format_name)[0]
                self.assertFalse(row['feedback_applicable'])
                self.assertEqual(row['feedback_status'],'Not applicable')
                self.assertTrue(row['complete'])
                self.assertFalse(any('feedback' in alert.lower() for alert in row['alerts']))
                self.assertEqual([kind for kind,_,_ in targets(self.record)],['report'])
                with self.app.test_request_context():
                    self.assertEqual(action_rows(2026,now=datetime(2026,12,15,12,tzinfo=timezone.utc)),[])
                page=admin.get('/quality-control?tab=reports&session_year=2026&format='+format_name)
                self.assertEqual(page.status_code,200)
                html=page.get_data(as_text=True)
                self.assertIn('data-feedback-applicable="0"',html)
                self.assertIn('Not applicable',html)
                detail=admin.get(f'/quality-control/session-reports/{self.record.id}')
                self.assertIn('Not applicable · No institution feedback is required',detail.get_data(as_text=True))
                self.assertNotIn('Pending · Configure external institutions',detail.get_data(as_text=True))

    def test_active_external_feedback_still_required_and_is_the_only_feedback_action(self):
        self.configure()
        school=m.ExamFeedbackInstitution(exam_session_id=self.record.id,name='External School')
        share=m.ExamSessionJourneyShare(exam_session_id=self.record.id,audience='external',token='path-feedback-test')
        db.session.add_all([school,share]);db.session.commit()
        for format_name in ['Online','Online at exam centre']:
            with self.subTest(format=format_name):
                self.record.format=format_name;db.session.commit()
                self.assertFalse(feedback_complete(self.record))
                row=load_report_rows(2026,format_name)[0]
                self.assertTrue(row['feedback_applicable'])
                self.assertFalse(row['complete'])
                self.assertIn('External institution feedback not submitted',row['alerts'])
                self.assertFalse(any(card['title']=='Exam centre feedback' for card in feedback_requirements(self.record)))
                with self.app.test_request_context():
                    actions=action_rows(2026,now=datetime(2026,12,15,12,tzinfo=timezone.utc))
                self.assertEqual([action['form_kind'] for action in actions],['external'])
                self.assertEqual(actions[0]['institution_id'],school.id)
        saved=m.ExternalInstitutionFeedback(exam_session_id=self.record.id,institution_id=school.id,institution_name=school.name,
            share_id=share.id,session_year=2026,session_name=self.record.exam_session_name,language='en',
            organisation_score=8,candidate_experience_score=8,communication_score=8,overall_score=8)
        db.session.add(saved);db.session.commit()
        self.assertTrue(feedback_complete(self.record))
        self.assertTrue(load_report_rows(2026,self.record.format)[0]['complete'])
        school.active=False;db.session.commit()
        admin,_=self.admin_client()
        response=admin.get('/quality-control?tab=reports&session_year=2026&format=Online+at+exam+centre')
        self.assertEqual(response.status_code,200)
        self.assertIn('Not applicable',response.get_data(as_text=True))

    def test_onsite_path_and_non_path_online_keep_their_existing_requirements(self):
        self.record.exam_session_organised_by='Path Examinations';db.session.commit()
        self.assertFalse(feedback_complete(self.record))
        row=load_report_rows(2026,'Onsite')[0]
        self.assertTrue(row['feedback_applicable'])
        self.assertIn('Institution feedback not submitted',row['alerts'])
        self.record.exam_session_organised_by='the exam centre'
        for format_name in ['Online','Online at exam centre']:
            self.record.format=format_name;db.session.commit()
            self.assertFalse(feedback_complete(self.record))
            self.assertEqual(feedback_requirements(self.record)[0]['title'],'Exam centre feedback')
            self.assertTrue(load_report_rows(2026,format_name)[0]['feedback_applicable'])
