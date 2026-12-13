import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch
from urllib.parse import urlparse,parse_qs
from sqlalchemy import event
from app import db, models as m
from app.routes import LOCAL_TZ, department_my_actions, filter_department_my_actions, department_my_actions_count, department_my_actions_signature
from app.session_form_actions import action_rows, EXPIRED_ACTION, REOPENED_ACTIONS
from tests import test_staff_session_report as staff, test_session_reports as reports


class SessionFormActionsTest(unittest.TestCase):
    setUp=staff.StaffSessionReportTest.setUp
    tearDown=staff.StaffSessionReportTest.tearDown
    post=staff.StaffSessionReportTest.post
    admin_client=reports.SessionReportsTest.admin_client

    def rows(self,year=2026,now=None):
        with self.app.test_request_context():return action_rows(year,now=now or datetime(2026,12,15,12,tzinfo=timezone.utc))

    def grant(self,kind='report',ident=0,enabled=True,record=None):
        record=record or self.record
        row=m.SessionFormAccess.query.filter_by(exam_session_id=record.id,kind=kind,institution_id=ident).first()
        if row is None:
            row=m.SessionFormAccess(exam_session_id=record.id,kind=kind,institution_id=ident)
            db.session.add(row)
        row.is_open=enabled;db.session.commit()
        return row

    def feedback(self,record=None,institution=None):
        record=record or self.record
        share=m.ExamSessionJourneyShare.query.filter_by(exam_session_id=record.id,audience='institution').first()
        if share is None:
            share=m.ExamSessionJourneyShare(exam_session_id=record.id,audience='institution',token='form-actions-'+str(record.id))
            db.session.add(share);db.session.flush()
        model=m.ExternalInstitutionFeedback if institution else m.ExamCentreFeedback
        extra=dict(institution_id=institution.id,institution_name=institution.name) if institution else {}
        saved=model(exam_session_id=record.id,share_id=share.id,session_year=record.session_date.year,
            session_name=record.exam_session_name,language='en',organisation_score=8,candidate_experience_score=8,communication_score=8,overall_score=8,**extra)
        db.session.add(saved);db.session.commit();return saved

    def test_all_formats_have_separate_named_form_actions_and_navigation(self):
        records=[self.record]
        for kind in ['Online','Online at exam centre']:
            record=m.ExamSession(exam_session_name=kind+' session',category='Path School',status='Pending',session_date=self.record.session_date,shifts='Morning',modules='Speaking',format=kind)
            db.session.add(record);records.append(record)
        db.session.flush()
        for record in records:
            record.external_feedback_enabled=True
            db.session.add_all([m.ExamFeedbackInstitution(exam_session_id=record.id,name=name) for name in ['School A','School B']])
        db.session.commit()
        rows=self.rows()
        self.assertEqual(len(rows),12)
        self.assertEqual(len({row['id'] for row in rows}),12)
        for record in records:
            own=[row for row in rows if row['session'].id==record.id]
            self.assertEqual({row['section_label'] for row in own},{'End-of-session report','Institution feedback','External feedback · School A','External feedback · School B'})
            for row in own:
                self.assertEqual(row['department'],'ADMIN')
                expected={
                    'report':'Ask Management to reopen the form and contact session staff to resolve the issue',
                    'feedback':'Ask Management to reopen the feedback form and contact the institution to resolve the issue',
                    'external':'Ask Management to reopen the feedback form and contact the external institution to resolve the issue',
                }
                self.assertEqual(row['description'],expected[row['form_kind']])
                query=parse_qs(urlparse(row['url']).query)
                self.assertEqual(query['open_report'],[str(record.id)])
                self.assertEqual(query['format'],[record.format])
                self.assertEqual(query['tab'],['reports'])

    def test_report_deadlines_include_both_boundaries_and_centre_following_day(self):
        for format_name,days in [('Onsite',1),('Online',1),('Online at exam centre',2)]:
            self.record.format=format_name;db.session.commit()
            opens=datetime.combine(self.record.session_date,datetime.min.time(),tzinfo=LOCAL_TZ)
            closes=opens+timedelta(days=days)
            self.assertFalse(any(row['form_kind']=='report' for row in self.rows(now=opens-timedelta(seconds=1))))
            self.assertFalse(any(row['form_kind']=='report' for row in self.rows(now=closes-timedelta(seconds=1))))
            self.assertTrue(any(row['form_kind']=='report' for row in self.rows(now=closes)))

    def test_feedback_uses_online_business_day_deadline_and_external_same_day(self):
        self.record.format='Online';self.record.session_date=date(2026,12,18);self.record.external_feedback_enabled=True
        school=m.ExamFeedbackInstitution(exam_session_id=self.record.id,name='School')
        db.session.add(school);db.session.commit()
        # Friday's main feedback stays open through Monday; the external form closes Saturday.
        saturday=datetime(2026,12,19,12,tzinfo=LOCAL_TZ)
        self.assertEqual({row['form_kind'] for row in self.rows(now=saturday)},{'report','external'})
        self.assertFalse(any(row['form_kind']=='feedback' for row in self.rows(now=datetime(2026,12,21,23,59,59,tzinfo=LOCAL_TZ))))
        self.assertTrue(any(row['form_kind']=='feedback' for row in self.rows(now=datetime(2026,12,22,0,tzinfo=LOCAL_TZ))))

    def test_reopened_report_action_disappears_on_resubmit_and_on_close_if_already_sent(self):
        self.assertEqual(self.post().status_code,200)
        self.assertFalse(any(row['form_kind']=='report' for row in self.rows()))
        grant=self.grant()
        row=next(row for row in self.rows() if row['form_kind']=='report')
        self.assertEqual(row['description'],REOPENED_ACTIONS['report'])
        self.assertFalse(row['overdue'])
        self.grant(enabled=False)
        self.assertFalse(any(row['form_kind']=='report' for row in self.rows()))
        grant=self.grant();grant.revision+=1;db.session.commit()
        response=self.post(_access_revision=str(grant.revision),_report_revision='0')
        self.assertEqual(response.status_code,200,response.json)
        self.assertFalse(any(row['form_kind']=='report' for row in self.rows()))

    def test_unsubmitted_form_returns_to_reopen_request_on_manual_close(self):
        self.grant('report')
        self.assertEqual(next(row for row in self.rows() if row['form_kind']=='report')['description'],REOPENED_ACTIONS['report'])
        self.grant('report',enabled=False)
        self.assertEqual(next(row for row in self.rows() if row['form_kind']=='report')['description'],EXPIRED_ACTION)

    def test_feedback_reopening_is_named_per_recipient_and_prior_submission_controls_close(self):
        self.record.external_feedback_enabled=True
        schools=[m.ExamFeedbackInstitution(exam_session_id=self.record.id,name=name) for name in ['School A','School B']]
        db.session.add_all(schools);db.session.commit()
        self.feedback();self.feedback(institution=schools[0])
        self.grant('feedback');self.grant('external',schools[0].id)
        rows=self.rows()
        self.assertEqual(next(row for row in rows if row['form_kind']=='feedback')['description'],REOPENED_ACTIONS['feedback'])
        self.assertEqual(next(row for row in rows if row['institution_id']==schools[0].id)['description'],REOPENED_ACTIONS['external'])
        self.assertEqual(next(row for row in rows if row['institution_id']==schools[1].id)['description'],
            'Ask Management to reopen the feedback form and contact the external institution to resolve the issue')
        self.grant('feedback',enabled=False);self.grant('external',schools[0].id,enabled=False)
        rows=self.rows()
        self.assertFalse(any(row['form_kind']=='feedback' for row in rows))
        self.assertFalse(any(row['institution_id']==schools[0].id for row in rows))
        schools[1].active=False;db.session.commit()
        self.assertFalse(any(row['form_kind']=='external' for row in self.rows()))

    def test_path_sessions_exclude_main_feedback_and_missing_external_configuration(self):
        self.record.exam_session_organised_by='Path Examinations';db.session.commit()
        self.assertEqual([row['form_kind'] for row in self.rows()],['report'])

    def test_future_sessions_and_other_years_are_excluded_and_previous_years_remain_available(self):
        self.record.session_date=date(2025,12,5);db.session.commit()
        self.assertFalse(self.rows(year=2026))
        self.assertEqual(len(self.rows(year=2025)),2)
        self.record.session_date=date(2026,12,20);db.session.commit();self.grant()
        self.assertFalse(self.rows(now=datetime(2026,12,19,12,tzinfo=LOCAL_TZ)))

    def test_admin_only_no_grouping_duplicates_filters_count_and_signature(self):
        with self.app.test_request_context():
            from flask import session
            session.update(user='Admin',user_department='Admin')
            rows=department_my_actions([],[],None,{},year=2026,now=datetime(2026,12,15,12,tzinfo=LOCAL_TZ))
            forms=[row for row in rows if row['section']=='session_forms']
            self.assertEqual(department_my_actions_count(forms),2)
            self.assertEqual(len(filter_department_my_actions(rows,section='session_forms')),2)
            before=department_my_actions_signature(forms)
            self.grant()
            updated=department_my_actions([],[],None,{},year=2026,now=datetime(2026,12,15,12,tzinfo=LOCAL_TZ))
            self.assertNotEqual(before,department_my_actions_signature([row for row in updated if row['section']=='session_forms']))
            for department in ['Management','Finance','Logistics']:
                session['user_department']=department
                self.assertFalse(any(row['section']=='session_forms' for row in department_my_actions([],[],None,{},year=2026)))

    def test_my_actions_page_and_link_open_quality_detail_without_granting_edit_permissions(self):
        viewer,user=self.admin_client(False)
        user.department='Admin'
        permission=m.UserMenuPermission.query.filter_by(user_id=user.id,menu_key='quality_control').first()
        if permission is None:
            permission=m.UserMenuPermission(user_id=user.id,menu_key='quality_control');db.session.add(permission)
        permission.can_view=True;permission.can_edit=False
        db.session.add(m.UserMenuPermission(user_id=user.id,menu_key='pre_session_control_tower',can_view=True,can_edit=False))
        db.session.commit()
        page=viewer.get('/my-actions?session_year=2026&actions_section=session_forms')
        self.assertEqual(page.status_code,200)
        html=page.get_data(as_text=True)
        self.assertIn(EXPIRED_ACTION,html)
        self.assertIn('End-of-session report',html)
        self.assertIn('Institution feedback',html)
        self.assertIn('open_report='+str(self.record.id),html)
        link=self.rows()[0]['url']
        detail=viewer.get(link)
        self.assertEqual(detail.status_code,200)
        self.assertIn('data-session-id="'+str(self.record.id)+'"',detail.get_data(as_text=True))
        # Read access still cannot flip the reopening switches.
        result=viewer.post(f'/quality-control/session-reports/{self.record.id}/access',data=dict(csrf_token='test',kind='report',institution_id='0',revision='0',is_open='1'))
        self.assertEqual(result.status_code,403)

    def test_batch_loading_has_constant_query_count(self):
        for index in range(10):
            db.session.add(m.ExamSession(exam_session_name='Extra '+str(index),category='Path School',status='Pending',session_date=self.record.session_date,shifts='Morning',modules='Speaking',format='Online'))
        db.session.commit();queries=[]
        def capture(*args):queries.append(args[2])
        event.listen(db.engine,'before_cursor_execute',capture)
        try:rows=self.rows()
        finally:event.remove(db.engine,'before_cursor_execute',capture)
        self.assertEqual(len(rows),22)
        self.assertLessEqual(len(queries),6)

    def test_live_counter_includes_each_form_once_and_changes_with_reopening(self):
        admin,user=self.admin_client()
        user.department='Admin';db.session.commit()
        endpoint='/my-actions/count?session_year=2026'
        with patch('app.session_form_actions.action_rows',return_value=[]):
            without=admin.get(endpoint).get_json()
        normal=admin.get(endpoint).get_json()
        self.assertEqual(normal['count'],without['count']+2)
        self.grant()
        reopened=admin.get(endpoint).get_json()
        self.assertEqual(reopened['count'],normal['count'])
        self.assertNotEqual(reopened['signature'],normal['signature'])
