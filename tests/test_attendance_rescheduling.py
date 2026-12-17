"""Approved absence handoff: real workflow gates, stale edits and completion."""
import json
import unittest
from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import patch
from sqlalchemy import text
from tests import test_post_attendance as fixtures
from app import db, models as m
from app import post_attendance as attendance


class AttendanceReschedulingTest(unittest.TestCase):
    setUp=fixtures.PostAttendanceTest.setUp
    tearDown=fixtures.PostAttendanceTest.tearDown
    new_session=fixtures.PostAttendanceTest.new_session
    fake_upload=fixtures.PostAttendanceTest.fake_upload
    prepare_review=fixtures.PostAttendanceTest.prepare_review
    closed_window=fixtures.PostAttendanceTest.closed_window

    def seed(self,number='001',status='Confirmed'):
        self.prepare_review()
        institution=attendance.main_institution(self.record)
        doc=m.AttendanceDocument(file_id='reschedule-'+number,folder_id='fixture',filename='Evidence.pdf',mime_type='application/pdf')
        db.session.add(doc)
        candidate=m.AbsenceCandidate(exam_session_id=self.record.id,institution_id=institution.id,
            number=number,number_key=number,name='Candidate '+number,document=doc,institution_name=self.record.exam_session_name,
            exam='Ready',absent_modules='["Speaking"]',rescheduled_for='next_july_online',review_status=status,
            approved=status=='Confirmed',currency='USD',credit_balance=Decimal('12.50'))
        db.session.add(candidate)
        attendance.touch(self.record).review_results_notified=True
        db.session.commit()
        return candidate

    def get(self):
        with self.closed_window():return self.client.get(self.url).json['state']

    def post(self,action,value='1',candidate=None,**overrides):
        state=self.get()
        candidate=candidate or m.AbsenceCandidate.query.first()
        details=next((row for row in state['candidates'] if row['id']==candidate.id),{}) if candidate else {}
        values=dict(csrf_token='test',action=action,value=value,revision=state['revision'],
            candidate_id=candidate.id if candidate else 0,candidate_version=details.get('rescheduling_version',''))
        values.update(overrides)
        with self.closed_window():return self.client.post(self.url,data=values)

    def mark(self,candidate=None):
        response=self.post('rescheduling_considerations','Use the approved credit at the selected session.',candidate)
        self.assertEqual(response.status_code,200,response.json)
        response=self.post('sinapsis_reassignment',candidate=candidate)
        self.assertEqual(response.status_code,200,response.json)
        return response.json['state']

    def test_all_formats_require_considerations_and_complete_only_after_last_candidate(self):
        first=self.seed();second=self.seed('002');self.seed('003','Declined')
        for format_name in ('Onsite','Online','Online at exam centre'):
            with self.subTest(format=format_name):
                self.record.format=format_name;db.session.commit()
                state=self.get()
                self.assertTrue(state['rescheduling_enabled'])
                self.assertEqual(state['rescheduling_total'],2)
                self.assertEqual(state['progress'],'In progress')
                self.assertEqual(state['tracking']['department'],'ADMIN')
                self.assertEqual(state['tracking']['action'],attendance.RESCHEDULING_ACTION)
                self.assertEqual(state['tracking']['controls_total'],4)
                self.assertEqual(self.post('sinapsis_reassignment',candidate=first).status_code,400)
                state=self.mark(first)
                self.assertEqual(state['rescheduling_updated'],1)
                self.assertEqual(state['progress'],'In progress')
                state=self.mark(second)
                self.assertEqual(state['progress'],'Completed')
                self.assertEqual(state['tracking']['controls_completed'],4)
                self.assertEqual(state['tracking']['department'],'')
                self.assertEqual(state['tracking']['action'],'')
                self.assertIsNotNone(state['tracking']['completed_at'])
                self.assertEqual(state['candidates'][0]['rescheduled_label'],'July, next year | Online | Digital certificate only')
                for candidate in (first,second):
                    self.assertEqual(self.post('sinapsis_reassignment','0',candidate).status_code,200)
                    self.post('rescheduling_considerations','',candidate)

    def test_all_reviews_and_institution_notification_are_required(self):
        first=self.seed();pending=self.seed('002','Pending')
        self.assertFalse(self.get()['rescheduling_enabled'])
        self.assertEqual(self.post('rescheduling_considerations','Notes',first).status_code,400)
        pending.review_status='Declined';db.session.commit()
        attendance.control(self.record).review_results_notified=False;db.session.commit()
        self.assertFalse(self.get()['rescheduling_enabled'])
        self.assertEqual(self.post('sinapsis_reassignment',candidate=first).status_code,400)
        attendance.control(self.record).review_results_notified=True;db.session.commit()
        self.assertTrue(self.get()['rescheduling_enabled'])
        self.mark(first)
        self.post('review_results_notified','0')
        self.assertEqual(self.get()['steps']['rescheduling']['status'],'locked')
        self.assertNotEqual(self.get()['progress'],'Completed')

    def test_notes_changes_reopen_and_rollback_is_audited(self):
        candidate=self.seed()
        self.mark(candidate)
        state=self.post('rescheduling_considerations','New destination instructions',candidate).json['state']
        self.assertFalse(state['candidates'][0]['sinapsis_updated'])
        self.assertEqual(state['progress'],'In progress')
        self.assertTrue(state['review_results_notified'])
        self.assertEqual(candidate.notes,'')
        self.assertIsNone(attendance.control(self.record).rescheduling_completed_at)
        self.post('sinapsis_reassignment',candidate=candidate)
        state=self.post('sinapsis_reassignment','0',candidate).json['state']
        self.assertFalse(state['candidates'][0]['sinapsis_updated'])
        events=m.AttendanceEvent.query.filter_by(action='sinapsis_reassignment').all()
        self.assertEqual([json.loads(e.payload)['updated'] for e in events],[True,True,False])
        self.assertTrue(all(json.loads(e.payload)['actor']=='admin' for e in events))

    def test_changed_destination_modules_credit_or_identity_invalidate_confirmation(self):
        candidate=self.seed()
        for field,value in [('rescheduled_for','next_novdec_onsite'),('absent_modules','["Listening and speaking"]'),
                            ('credit_balance',Decimal('25.00')),('currency','GBP'),('name','Renamed candidate')]:
            with self.subTest(field=field):
                original=getattr(candidate,field)
                self.mark(candidate)
                setattr(candidate,field,value);db.session.commit()
                state=self.get()
                self.assertFalse(state['candidates'][0]['sinapsis_updated'])
                self.assertEqual(state['tracking']['action'],attendance.RESCHEDULING_ACTION)
                setattr(candidate,field,original);attendance.reset_rescheduling(candidate);db.session.commit()
        self.mark(candidate)
        attendance.reset_review(candidate);db.session.commit()
        self.assertFalse(self.get()['rescheduling_enabled'])
        candidate.review_status='Confirmed';db.session.commit()
        self.assertFalse(self.get()['candidates'][0]['sinapsis_updated'])

    def test_permissions_csrf_candidate_scope_and_stale_edits(self):
        candidate=self.seed()
        with patch('app.routes.user_can_edit',return_value=False):
            self.assertEqual(self.post('rescheduling_considerations','Notes').status_code,403)
        self.assertEqual(self.post('rescheduling_considerations','Notes',csrf_token='invalid').status_code,400)
        self.assertEqual(self.post('rescheduling_considerations','Notes',candidate_version='stale').status_code,400)
        self.assertEqual(self.post('rescheduling_considerations','Notes',revision=-1).status_code,400)
        self.assertEqual(self.post('rescheduling_considerations','Notes',candidate_id=999999).status_code,404)
        self.assertEqual(self.post('rescheduling_considerations','x'*10001).status_code,400)
        self.assertEqual(self.post('sinapsis_reassignment','bad').status_code,400)
        self.assertEqual(self.post('rescheduling_considerations','   ').status_code,200)
        self.assertEqual(self.post('sinapsis_reassignment').status_code,400)
        state=self.mark(candidate)
        row=state['candidates'][0]
        self.post('rescheduling_considerations','Changed instructions')
        response=self.post('sinapsis_reassignment',candidate_version=row['rescheduling_version'],revision=state['revision'])
        self.assertEqual(response.status_code,400)
        self.assertFalse(self.get()['candidates'][0]['sinapsis_updated'])

    def test_rejected_only_and_no_absence_sessions_keep_existing_completion(self):
        self.seed(status='Declined')
        state=self.get()
        self.assertEqual(state['rescheduling_total'],0)
        self.assertEqual(state['steps']['rescheduling']['status'],'not_applicable')
        self.assertEqual(state['progress'],'Completed')
        self.assertEqual(state['tracking']['controls_total'],3)

    def test_batch_state_and_detail_share_completion(self):
        from app.attendance_tracking import batch_presentations
        candidate=self.seed()
        with self.closed_window():
            state=batch_presentations([self.record])[self.record.id]
            self.assertEqual(state['tracking']['action'],attendance.RESCHEDULING_ACTION)
        self.mark(candidate)
        with self.closed_window():
            state=batch_presentations([self.record])[self.record.id]
            self.assertEqual(state['flow']['attendance_progress'],'Completed')
            self.assertEqual(state['tracking']['action'],'')

    def test_path_online_counts_only_applicable_controls(self):
        self.record.format='Online';self.record.exam_session_organised_by='Path Examinations'
        self.seed()
        state=self.get()
        self.assertEqual(state['steps']['notifications']['status'],'not_applicable')
        self.assertEqual(state['tracking']['controls_total'],3)
        state=self.mark()
        self.assertEqual(state['progress'],'Completed')
        self.assertEqual((state['tracking']['controls_completed'],state['tracking']['controls_total']),(3,3))

    def test_overdue_starts_five_calendar_days_before_last_current_year_online(self):
        self.seed()
        self.new_session('Last Online',date(2026,12,20),'Online')
        self.new_session('Later Onsite',date(2026,12,31),'Onsite')
        self.new_session('Later at centre',date(2026,12,29),'Online at exam centre')
        self.new_session('Next year Online',date(2027,1,10),'Online')
        db.session.commit()
        for instant,expected in [
            (datetime(2026,12,14,12,tzinfo=timezone.utc),False),
            (datetime(2026,12,15,2,59,59,tzinfo=timezone.utc),False),
            (datetime(2026,12,15,3,tzinfo=timezone.utc),True),
            (datetime(2026,12,20,12,tzinfo=timezone.utc),True),
            (datetime(2026,12,21,12,tzinfo=timezone.utc),True),
        ]:
            with self.subTest(instant=instant),patch('app.attendance_tracking.now_utc',return_value=instant):
                state=self.get()
                self.assertEqual(state['tracking']['action'],attendance.RESCHEDULING_ACTION)
                self.assertEqual(state['tracking']['action_overdue'],expected)
                if expected:self.assertTrue(state['tracking']['overdue'])
        with patch('app.attendance_tracking.now_utc',return_value=datetime(2026,12,15,12,tzinfo=timezone.utc)):
            with self.closed_window():
                html=self.client.get('/pre-session-control-tower?view=post&session_year=2026').text
            self.assertIn(attendance.RESCHEDULING_ACTION+' <span class="bundle-action-overdue-chip">Overdue</span>',html)
            state=self.mark()
            self.assertFalse(state['tracking']['action_overdue'])
            self.assertEqual(state['tracking']['action'],'')

    def test_overdue_needs_an_online_session_in_the_current_calendar_year(self):
        self.seed()
        self.new_session('Previous year',date(2025,12,31),'Online')
        self.new_session('Next year',date(2027,1,1),'Online')
        self.new_session('Only at centre',date(2026,12,20),'Online at exam centre')
        db.session.commit()
        with patch('app.attendance_tracking.now_utc',return_value=datetime(2026,12,25,12,tzinfo=timezone.utc)):
            self.assertFalse(self.get()['tracking']['action_overdue'])

    def test_overdue_is_for_rescheduling_action_only_and_uses_current_not_source_year(self):
        candidate=self.seed()
        self.record.session_date=date(2025,11,17)
        self.new_session('Previous year deadline',date(2025,12,31),'Online')
        self.new_session('Current year deadline',date(2026,12,20),'Online')
        db.session.commit()
        with patch('app.attendance_tracking.now_utc',return_value=datetime(2026,12,15,12,tzinfo=timezone.utc)):
            self.assertTrue(self.get()['tracking']['action_overdue'])
            self.post('review_results_notified','0')
            state=self.get()
            self.assertNotEqual(state['tracking']['action'],attendance.RESCHEDULING_ACTION)
            self.assertFalse(state['tracking']['action_overdue'])

    def test_additive_migration_preserves_reviews_and_is_idempotent(self):
        from app.schema_migrations import migrate_absence_rescheduling
        candidate=self.seed()
        ident=candidate.id
        session_id=self.record.id
        db.session.remove()
        for column in ('rescheduling_considerations','sinapsis_updated_at','sinapsis_updated_by','sinapsis_fingerprint'):
            db.session.execute(text('ALTER TABLE absence_candidate DROP COLUMN '+column))
        db.session.execute(text('ALTER TABLE post_attendance DROP COLUMN rescheduling_completed_at'));db.session.commit()
        migrate_absence_rescheduling();migrate_absence_rescheduling()
        candidate=db.session.get(m.AbsenceCandidate,ident)
        self.assertEqual(candidate.review_status,'Confirmed')
        self.assertEqual(candidate.credit_balance,Decimal('12.50'))
        self.assertEqual(candidate.rescheduling_considerations,'')
        self.assertIsNone(candidate.sinapsis_updated_at)
        self.assertIsNone(db.session.get(m.PostAttendance,session_id).rescheduling_completed_at)


if __name__=='__main__':unittest.main()
