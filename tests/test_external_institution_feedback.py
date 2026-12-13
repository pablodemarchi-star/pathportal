import unittest
from unittest.mock import patch
from datetime import datetime, timezone
from app import db, models as m
from app.exam_centre_feedback import feedback_complete, feedback_requirements, feedback_states
from tests import test_exam_centre_feedback as fixtures


class ExternalInstitutionFeedbackTest(unittest.TestCase):
    setUp=fixtures.ExamCentreFeedbackTest.setUp
    tearDown=fixtures.ExamCentreFeedbackTest.tearDown
    answers=fixtures.ExamCentreFeedbackTest.answers
    post=fixtures.ExamCentreFeedbackTest.post

    def configure(self,path=False):
        self.record.exam_session_organised_by='Path Examinations' if path else 'the exam centre'
        self.record.external_feedback_enabled=True
        self.institutions=[m.ExamFeedbackInstitution(exam_session_id=self.record.id,name=name) for name in ['North Institute','South Institute']]
        self.external=m.ExamSessionJourneyShare(exam_session_id=self.record.id,audience='external',token='external-feedback')
        db.session.add_all(self.institutions+[self.external]);db.session.commit()
        self.external_page=f'/path-session-journey/{self.external.token}/external'
        self.external_url=f'/path-session-journey/{self.external.token}/institution/feedback/{self.record.id}'

    def external_post(self,index=0,**changes):
        with patch('app.exam_centre_feedback.feedback_available',return_value=True):
            return self.client.post(self.external_url,data=self.answers(external_institution_id=str(self.institutions[index].id),**changes))

    def admin(self):
        user=m.User(full_name='Feedback Admin',email='feedback-admin@example.test',department='Management',is_active=True,is_superadmin=True,password_hash='test')
        db.session.add(user);db.session.commit()
        client=self.app.test_client()
        with client.session_transaction() as state:state.update(user=user.full_name,user_id=user.id,user_full_name=user.full_name,user_email=user.email,user_department=user.department,csrf_token='test')
        return client

    def edit(self,client,**changes):
        values=dict(csrf_token='test',session_year=str(self.record.session_date.year),exam_session_name=self.record.exam_session_name,category=self.record.category,status=self.record.status,session_date=self.record.session_date.strftime('%d/%m/%Y'),minimum_candidates_required='30',exam_session_organised_by='Path Examinations',shifts='Morning',modules='Speaking',format=self.record.format,external_feedback_names=['North Institute','South Institute'])
        values.update(changes)
        return client.post(f'/exam-session-planner/sessions/{self.record.id}',data=values)

    def test_primary_plus_all_external_feedbacks_are_required_and_resubmission_is_blocked(self):
        self.configure()
        self.assertFalse(feedback_complete(self.record))
        self.assertEqual(self.post().status_code,200)
        self.assertEqual(self.external_post().status_code,200)
        self.assertFalse(feedback_complete(self.record))
        self.assertEqual(self.external_post(language='es').status_code,409)
        self.assertEqual(self.external_post(1).status_code,200)
        self.assertTrue(feedback_complete(self.record))
        self.assertEqual([card['title'] for card in feedback_requirements(self.record)],['Exam centre feedback','External feedback - North Institute','External feedback - South Institute'])
        self.assertEqual(m.ExternalInstitutionFeedback.query.count(),2)
        html=self.client.get(self.external_page).get_data(as_text=True)
        self.assertIn('value="'+str(self.institutions[0].id)+'" disabled',html)
        self.assertIn('value="'+str(self.institutions[1].id)+'" disabled',html)
        self.assertEqual(m.ExamCentreFeedback.query.count(),1)

    def test_path_all_formats_only_external_forms_and_pending_without_configuration(self):
        self.configure(path=True)
        for format_name in ['Onsite','Online','Online at exam centre']:
            self.record.format=format_name;db.session.commit()
            self.assertEqual(self.post().status_code,403)
            primary=self.client.get(self.page).get_data(as_text=True)
            self.assertNotIn('data-centre-feedback-form',primary)
            external=self.client.get(self.external_page+'?lang=es').get_data(as_text=True)
            self.assertIn('data-centre-feedback-form',external)
            self.assertIn('Seleccione su institución',external)
            self.assertIn('North Institute',external)
        self.assertEqual(len(feedback_requirements(self.record)),2)
        self.assertEqual(self.external_post().status_code,200)
        self.assertFalse(feedback_complete(self.record))
        self.assertEqual(self.external_post(1).status_code,200)
        self.assertTrue(feedback_complete(self.record))
        for item in self.institutions:item.active=False
        db.session.commit()
        self.assertEqual(feedback_requirements(self.record),[])
        self.assertTrue(feedback_complete(self.record))
        self.record.format='Onsite';db.session.commit()
        self.assertFalse(feedback_complete(self.record))

    def test_external_validation_scope_security_and_original_rules(self):
        self.configure()
        self.assertEqual(self.external_post(overall_score='').status_code,400)
        self.assertEqual(self.external_post(organisation_score='6',organisation_comment='').status_code,400)
        self.assertEqual(self.external_post(csrf_token='bad').status_code,400)
        self.assertEqual(self.client.post(self.external_url,data=self.answers(external_institution_id='99999')).status_code,400)
        with patch('app.exam_centre_feedback.feedback_available',return_value=False):
            self.assertEqual(self.client.post(self.external_url,data=self.answers(external_institution_id=str(self.institutions[0].id))).status_code,403)
        self.institutions[0].active=False;db.session.commit()
        self.assertEqual(self.external_post().status_code,400)
        self.external.revoked_at=datetime.now(timezone.utc);db.session.commit()
        self.assertEqual(self.external_post(1).status_code,410)
        self.assertEqual(m.ExternalInstitutionFeedback.query.count(),0)

    def test_planner_path_requires_no_manager_and_does_not_create_logistics(self):
        client=self.admin()
        for format_name in ['Onsite','Online','Online at exam centre']:
            response=self.edit(client,format=format_name)
            self.assertEqual(response.status_code,302)
            db.session.expire_all()
            self.assertEqual(self.record.exam_session_organised_by,'Path Examinations')
            self.assertTrue(self.record.external_feedback_enabled)
            self.assertEqual(m.ExamSessionLogisticsConcept.query.count(),0)
            self.assertEqual(m.ExamSessionLogistics.query.count(),0)
        html=client.get('/exam-session-planner?session_year='+str(self.record.session_date.year)).get_data(as_text=True)
        self.assertIn('Organised by Path Examinations',html)
        self.assertNotIn('data-disabled-path-organiser-option',html)
        self.assertIn('Feedback from external institutions',html)
        self.assertEqual(m.ExamFeedbackInstitution.query.count(),2)

    def test_configuration_rejects_duplicates_and_retains_historical_responses(self):
        self.configure(path=True);client=self.admin()
        self.assertEqual(self.external_post().status_code,200)
        response=self.edit(client,external_feedback_names=['North Institute','north institute'])
        self.assertEqual(response.status_code,302)
        self.assertEqual(sum(item.active for item in m.ExamFeedbackInstitution.query.all()),2)
        response=self.edit(client,external_feedback_names=['South Institute'])
        self.assertEqual(response.status_code,302)
        self.assertFalse(db.session.get(m.ExamFeedbackInstitution,self.institutions[0].id).active)
        self.assertEqual(m.ExternalInstitutionFeedback.query.count(),1)
        detail=client.get(f'/quality-control/session-reports/{self.record.id}')
        self.assertEqual(detail.status_code,200)
        self.assertIn('External feedback - North Institute',detail.get_data(as_text=True))
        self.assertIn('External feedback - South Institute',detail.get_data(as_text=True))

    def test_quality_control_aggregates_all_feedbacks_and_titles(self):
        from app.session_reports import load_report_rows
        self.configure();client=self.admin()
        self.post();self.external_post(overall_score='7',overall_comment='Improve the timing')
        row=load_report_rows(self.record.session_date.year,self.record.format)[0]
        self.assertFalse(row['feedback_complete'])
        self.assertEqual(row['feedback_status'],'2/3 submitted')
        self.assertEqual(len(row['scores']),8)
        self.external_post(1)
        row=load_report_rows(self.record.session_date.year,self.record.format)[0]
        self.assertTrue(row['feedback_complete'])
        self.assertEqual(len(row['scores']),12)
        response=client.get(f'/quality-control/session-reports/{self.record.id}')
        html=response.get_data(as_text=True)
        self.assertEqual(response.status_code,200)
        for title in ['Exam centre feedback','External feedback - North Institute','External feedback - South Institute']:self.assertIn('<h3>'+title+'</h3>',html)
        self.assertIn('Improve the timing',html)

    def test_availability_tag_precedes_selector_and_exists_without_institutions(self):
        from datetime import timedelta
        self.configure(path=True)
        for language,available,unavailable in [('en','Available','Available on exam date'),('es','Disponible','Disponible el día del examen')]:
            html=self.client.get(self.external_page+'?lang='+language).get_data(as_text=True)
            self.assertIn('css/exam_centre_feedback.css',html)
            self.assertIn('js/exam_centre_feedback.js',html)
            self.assertIn('data-feedback-status>'+available+'</span>',html)
            self.assertLess(html.index('data-feedback-status'),html.index('data-feedback-institution>'))
            for item in self.institutions:item.active=False
            db.session.commit()
            html=self.client.get(self.external_page+'?lang='+language).get_data(as_text=True)
            self.assertIn('data-feedback-status>'+available+'</span>',html)
            self.assertNotIn('data-centre-feedback-form',html)
            for item in self.institutions:item.active=True
            db.session.commit()
            self.record.session_date+=timedelta(days=1);db.session.commit()
            html=self.client.get(self.external_page+'?lang='+language).get_data(as_text=True)
            self.assertIn('data-feedback-status>'+unavailable+'</span>',html)
            self.record.session_date-=timedelta(days=1);db.session.commit()
        self.external_post();self.external_post(1)
        html=self.client.get(self.external_page).get_data(as_text=True)
        self.assertIn('data-feedback-status>Feedback form submitted</span>',html)

    def test_existing_database_gets_feedback_configuration_default(self):
        from sqlalchemy import text
        from app.schema_migrations import migrate_final_checks_workflow
        db.session.execute(text('ALTER TABLE exam_session DROP COLUMN external_feedback_enabled'));db.session.commit()
        migrate_final_checks_workflow();db.session.expire_all()
        self.assertFalse(self.record.external_feedback_enabled)
