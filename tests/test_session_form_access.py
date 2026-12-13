"""Public and Quality control flows for audited, single-use form reopening."""
import json
import re
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch
from app import db, models as m
from app.session_form_access import opened, access, version
from app.routes import LOCAL_TZ, staff_report_available
from tests import test_staff_session_report as staff, test_session_reports as reports
from tests import test_exam_centre_feedback as feedback, test_shared_staff_report as shared


class ReopeningReportTest(unittest.TestCase):
    setUp=staff.StaffSessionReportTest.setUp
    tearDown=staff.StaffSessionReportTest.tearDown
    post=staff.StaffSessionReportTest.post
    admin_client=reports.SessionReportsTest.admin_client

    def toggle(self,kind='report',ident=0,enabled=True,client=None,**extra):
        client=client or self.admin
        values = dict(csrf_token='test',kind=kind,institution_id=ident,is_open='1' if enabled else '0',
            revision=version(self.record,kind,ident))
        values.update(extra)
        return client.post(f'/quality-control/session-reports/{self.record.id}/access',data=values)

    def configure(self):
        self.admin,self.user=self.admin_client()

    def test_reopening_uses_token_rendered_by_reports_page(self):
        self.configure()
        for missing in (False, True):
            if missing:
                with self.admin.session_transaction() as state:
                    state.pop('csrf_token', None)
            page = self.admin.get('/quality-control?tab=reports&session_year=2026')
            self.assertEqual(page.status_code, 200)
            token = re.search(r'data-form-access-csrf="([^"]+)"', page.get_data(as_text=True)).group(1)
            with self.admin.session_transaction() as state:
                self.assertEqual(token, state['csrf_token'])
            for kind in ('report', 'feedback'):
                response = self.toggle(kind=kind, csrf_token=token)
                self.assertEqual(response.status_code, 200, response.json)
                self.assertTrue(opened(self.record, kind))

    def test_reopening_is_date_scoped_and_manually_closed_with_audit(self):
        self.configure()
        self.assertFalse(staff_report_available(self.record))
        self.assertEqual(self.toggle().status_code,200)
        self.assertTrue(staff_report_available(self.record))
        self.assertEqual(self.toggle(enabled=False).status_code,200)
        self.assertFalse(staff_report_available(self.record))
        self.assertEqual([e.action for e in m.SessionFormEvent.query.order_by(m.SessionFormEvent.id)],['reopened','closed'])
        self.record.session_date=datetime.now(LOCAL_TZ).date()+timedelta(days=1);db.session.commit()
        self.assertEqual(self.toggle().status_code,400)
        self.assertFalse(opened(self.record,'report'))

    def test_reopened_pending_report_submits_once_and_closes(self):
        self.configure();self.assertEqual(self.toggle().status_code,200)
        response=self.post(_access_revision=version(self.record,'report'))
        self.assertEqual(response.status_code,200,response.json)
        self.assertFalse(opened(self.record,'report'))
        self.assertEqual(self.post().status_code,409)
        self.assertEqual(m.StaffExamSessionReport.query.count(),1)

    def test_submitted_report_prefills_updates_history_and_preserves_completion(self):
        self.assertEqual(self.post(optional_comments='Original answer').status_code,200)
        self.configure();self.assertEqual(self.toggle().status_code,200)
        portal=self.client.get(f'/my-exam-sessions/{self.share.token}')
        self.assertEqual(portal.status_code,200)
        self.assertIn('Original answer',portal.get_data(as_text=True))
        self.assertIn('data-report-reopened="true"',portal.get_data(as_text=True))
        self.assertEqual(m.StaffExamSessionReport.query.count(),1)
        response=self.post(_access_revision=version(self.record,'report'),_report_revision='0',optional_comments='Corrected answer')
        self.assertEqual(response.status_code,200,response.json)
        report=m.StaffExamSessionReport.query.one()
        self.assertEqual(report.optional_comments,'Corrected answer')
        self.assertEqual(json.loads(report.edit_history)[0]['before']['optional_comments'],'Original answer')
        self.assertFalse(opened(self.record,'report'))
        event=m.SessionFormEvent.query.filter_by(action='resubmitted').one()
        self.assertEqual(json.loads(event.payload)['before']['optional_comments'],'Original answer')
        detail=self.admin.get(f'/quality-control/session-reports/{self.record.id}')
        self.assertEqual(detail.status_code,200)
        self.assertIn('Answer history',detail.get_data(as_text=True))

    def test_invalid_submission_keeps_open_and_onsite_feedback_remains_required(self):
        self.configure();self.toggle()
        revision=version(self.record,'report')
        result=self.post(_access_revision=revision,_feedback_submitted=False)
        self.assertEqual(result.status_code,400)
        self.assertTrue(opened(self.record,'report'))
        self.assignment.participation_status='Declined';db.session.commit()
        self.assertEqual(self.post(_access_revision=revision).status_code,403)

    def test_permissions_csrf_and_stale_grants(self):
        self.configure()
        self.assertEqual(self.client.post(f'/quality-control/session-reports/{self.record.id}/access').status_code,302)
        self.assertEqual(self.admin.post(f'/quality-control/session-reports/{self.record.id}/access',data={'kind':'report'}).status_code,400)
        self.toggle();old=version(self.record,'report');self.toggle(enabled=False);self.toggle()
        self.assertEqual(self.post(_access_revision=old).status_code,409)
        self.assertTrue(opened(self.record,'report'))
        self.user.is_superadmin=False
        db.session.add(m.UserMenuPermission(user_id=self.user.id,menu_key='quality_control',can_view=True,can_edit=False));db.session.commit()
        self.assertEqual(self.toggle().status_code,403)
        permission=m.UserMenuPermission.query.filter_by(user_id=self.user.id,menu_key='quality_control').one()
        permission.can_edit=True;db.session.commit()
        self.assertEqual(self.toggle().status_code,200)
        self.assertEqual(self.admin.get('/quality-control?tab=reports&session_year=2026').status_code,200)

    def test_online_and_online_at_centre_reopen_without_feedback_dependency(self):
        self.configure()
        for format_name in ['Online','Online at exam centre']:
            with self.subTest(format=format_name):
                self.record.format=format_name;db.session.commit();self.toggle()
                saved=m.StaffExamSessionReport.query.filter_by(exam_session_id=self.record.id).first()
                result=self.post(_access_revision=version(self.record,'report'),_report_revision=str(len(json.loads(saved.edit_history or '[]'))) if saved else '0',_feedback_submitted=False)
                self.assertEqual(result.status_code,200,result.json)
                self.assertFalse(opened(self.record,'report'))

    def test_reopened_online_correction_updates_linked_attendance(self):
        self.record.format='Online';self.record.modules='Listening and speaking';db.session.commit()
        candidate=dict(number='00120',name='Candidate',institution='School',exam='B2 Competency',component='Listening',reason='Component explanation')
        result=self.post(component_completion='component_absences',component_absences=json.dumps([candidate]))
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(m.AbsenceCandidate.query.count(),1)
        self.configure();self.toggle()
        result=self.post(_access_revision=version(self.record,'report'),_report_revision='0',component_completion='complete',component_absences='[]')
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(m.AbsenceCandidate.query.count(),0)
        self.assertEqual(m.StaffExamSessionReport.query.count(),1)


class ReopeningFeedbackTest(unittest.TestCase):
    setUp=feedback.ExamCentreFeedbackTest.setUp
    tearDown=feedback.ExamCentreFeedbackTest.tearDown
    answers=feedback.ExamCentreFeedbackTest.answers
    admin_client=reports.SessionReportsTest.admin_client
    toggle=ReopeningReportTest.toggle

    def configure(self):
        self.record.session_date=datetime.now(LOCAL_TZ).date()-timedelta(days=10)
        db.session.commit();self.admin,self.user=self.admin_client()

    def test_pending_expired_feedback_can_submit_and_closes(self):
        self.configure();self.assertEqual(self.client.post(self.url,data=self.answers()).status_code,403)
        self.assertEqual(self.toggle('feedback').status_code,200)
        result=self.client.post(self.url,data=self.answers(_access_revision=version(self.record,'feedback')))
        self.assertEqual(result.status_code,200,result.json)
        self.assertFalse(opened(self.record,'feedback'))
        self.assertEqual(m.ExamCentreFeedback.query.count(),1)

    def test_previous_answers_are_restored_and_only_one_record_is_updated(self):
        self.configure();self.toggle('feedback')
        self.assertEqual(self.client.post(self.url,data=self.answers(_access_revision=version(self.record,'feedback'),worked_well='Original')).status_code,200)
        self.toggle('feedback')
        state=self.client.get(self.url)
        self.assertEqual(state.status_code,200)
        self.assertEqual(state.json['values']['worked_well'],'Original')
        html=self.client.get(self.page).get_data(as_text=True)
        self.assertIn('data-reopened="true"',html)
        self.assertIn('data-centre-feedback-form',html)
        response=self.client.post(self.url,data=self.answers(_access_revision=state.json['access_revision'],worked_well='Updated'))
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(m.ExamCentreFeedback.query.one().worked_well,'Updated')
        self.assertFalse(opened(self.record,'feedback'))
        self.assertEqual(json.loads(m.SessionFormEvent.query.filter_by(action='resubmitted').one().payload)['before']['worked_well'],'Original')

    def test_external_reopening_is_per_institution_and_revoked_links_stay_blocked(self):
        self.configure();self.share.audience='external';self.record.external_feedback_enabled=True
        schools=[m.ExamFeedbackInstitution(exam_session_id=self.record.id,name=name) for name in ['School A','School B']]
        db.session.add_all(schools);db.session.commit()
        self.assertEqual(self.toggle('external',schools[0].id).status_code,200)
        result=self.client.post(self.url,data=self.answers(external_institution_id=str(schools[1].id)))
        self.assertEqual(result.status_code,403)
        values=self.answers(external_institution_id=str(schools[0].id),_access_revision=version(self.record,'external',schools[0].id))
        self.assertEqual(self.client.post(self.url,data=values).status_code,200)
        self.assertFalse(opened(self.record,'external',schools[0].id))
        self.toggle('external',schools[0].id)
        self.assertEqual(self.client.get(self.url+'?external_institution_id='+str(schools[0].id)).json['values']['overall_score'],'8')
        self.share.is_enabled=False;db.session.commit()
        self.assertEqual(self.client.post(self.url,data=values).status_code,410)
        self.share.is_enabled=True;schools[0].active=False;db.session.commit()
        self.assertEqual(self.client.post(self.url,data=values).status_code,400)
        self.assertEqual(self.toggle('external',schools[0].id).status_code,404)

    def test_invalid_answers_and_stale_grant_do_not_consume_reopening(self):
        self.configure();self.toggle('feedback')
        values=self.answers(_access_revision=version(self.record,'feedback'),overall_score='2')
        self.assertEqual(self.client.post(self.url,data=values).status_code,400)
        self.assertTrue(opened(self.record,'feedback'))

        self.toggle('feedback',enabled=False);self.toggle('feedback')
        values['overall_score']='8'
        self.assertEqual(self.client.post(self.url,data=values).status_code,409)
        self.assertTrue(opened(self.record,'feedback'))

    def test_all_formats_and_both_feedback_audiences_reopen(self):
        self.configure()
        school=m.ExamFeedbackInstitution(exam_session_id=self.record.id,name='External school')
        self.record.external_feedback_enabled=True;db.session.add(school);db.session.commit()
        for format_name in ['Onsite','Online','Online at exam centre']:
            for audience in ['institution','external']:
                with self.subTest(format=format_name,audience=audience):
                    self.record.format=format_name;self.share.audience=audience;db.session.commit()
                    kind='external' if audience=='external' else 'feedback'
                    ident=school.id if audience=='external' else 0
                    self.assertEqual(self.toggle(kind,ident).status_code,200)
                    values=self.answers(_access_revision=version(self.record,kind,ident))
                    if ident:values['external_institution_id']=str(ident)
                    response=self.client.post(self.url,data=values)
                    self.assertEqual(response.status_code,200,response.json)
                    self.assertFalse(opened(self.record,kind,ident))
        self.assertEqual(m.ExamCentreFeedback.query.count(),1)
        self.assertEqual(m.ExternalInstitutionFeedback.query.count(),1)


class ReopeningSharedReportTest(unittest.TestCase):
    setUpBase=staff.StaffSessionReportTest.setUp
    setUp=shared.SharedStaffReportTest.setUp
    tearDown=shared.SharedStaffReportTest.tearDown
    draft=shared.SharedStaffReportTest.draft
    complete_answers=shared.SharedStaffReportTest.complete_answers
    admin_client=reports.SessionReportsTest.admin_client
    toggle=ReopeningReportTest.toggle

    def test_reopening_restores_shared_answers_preserves_roles_and_closes_on_submit(self):
        complete=self.complete_answers()
        result=self.client.post(self.remote_url,data=dict(csrf_token='test',shared_report_revision=complete['revision']))
        self.assertEqual(result.status_code,200,result.json)
        self.admin,self.user=self.admin_client();self.assertEqual(self.toggle().status_code,200)
        restored=self.draft()
        self.assertFalse(restored.json['submitted'])
        self.assertEqual(restored.json['values']['optional_comments'],'Examiner notes')
        self.assertEqual(restored.json['values']['schedule_outcome'],'There were no delays')
        self.assertEqual(restored.json['values']['return_verification'],['submitted_papers','submitted_packages','absent_packages','sealing','labelling','institutional_verification'])
        denied=self.draft(self.examiner_url,changes={'absent_candidates_checked':[]},base=restored.json['values'])
        self.assertEqual(denied.status_code,403)
        denied=self.client.post(self.examiner_url,data=dict(csrf_token='test',_access_revision=version(self.record,'report'),_report_revision='0'))
        self.assertEqual(denied.status_code,403)
        complete=self.complete_answers()
        result=self.client.post(self.remote_url,data=dict(csrf_token='test',_access_revision=version(self.record,'report'),_report_revision='0',shared_report_revision=complete['revision']))
        self.assertEqual(result.status_code,200,result.json)
        self.assertFalse(opened(self.record,'report'))
        self.assertEqual(m.StaffExamSessionReport.query.count(),1)
