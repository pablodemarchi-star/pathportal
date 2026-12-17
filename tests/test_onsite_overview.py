import json
import unittest
from datetime import date

import test_schedule_workflow as fixtures
from app import db, models as m
from app.onsite_overview import overview_data
from app.session_reports import load_report_rows, summarise_scores


class OnsiteOverviewTest(unittest.TestCase):
    setUp = fixtures.ScheduleWorkflowTest.setUp
    tearDown = fixtures.ScheduleWorkflowTest.tearDown
    login_client_for_user = fixtures.ScheduleWorkflowTest.login_client_for_user

    def person(self):
        row = m.AcademicStaff(full_name='Overview Staff', status='Active', roles='Examiner')
        db.session.add(row)
        db.session.flush()
        return row

    def record(self, day, city='Mendoza', province='Mendoza', format='Onsite'):
        row = m.ExamSession(exam_session_name='Overview session', category='Path School',
            status='Pending', session_date=day, city=city, province=province, format=format)
        db.session.add(row)
        db.session.flush()
        return row

    def assignment(self, record, start='08:00', end='18:00', model=m.ExamSessionExaminerAssignment, **kwargs):
        row = model(exam_session_id=record.id, team_member_id=self.person().id,
            start_time=start, end_time=end, **kwargs)
        db.session.add(row)
        db.session.flush()
        return row

    def feedback(self, record, overall, external=False, **scores):
        audience='external' if external else 'institution'
        share=m.ExamSessionJourneyShare.query.filter_by(exam_session_id=record.id,audience=audience).first()
        if not share:
            share=m.ExamSessionJourneyShare(exam_session_id=record.id,audience=audience,
                token=f'satisfaction-{record.id}-{audience}')
            db.session.add(share);db.session.flush()
        values=dict(exam_session_id=record.id,share_id=share.id,session_year=record.session_date.year,
            session_name=record.exam_session_name,language='en',overall_score=overall,
            organisation_score=1,candidate_experience_score=1,communication_score=1)
        values.update(scores)
        if external:
            institution=m.ExamFeedbackInstitution(exam_session_id=record.id,name='External institution')
            db.session.add(institution);db.session.flush()
            row=m.ExternalInstitutionFeedback(**values,institution_id=institution.id,institution_name=institution.name)
        else:
            row=m.ExamCentreFeedback(**values)
        db.session.add(row);db.session.flush()
        return row

    def test_satisfaction_matches_combined_average_from_all_onsite_responses_for_year(self):
        self.feedback(self.session_record,8)
        self.feedback(self.session_record,10,external=True)
        path=self.record(date(2026,12,1),city='San Rafael')
        path.exam_session_organised_by='Path Examinations'
        self.feedback(path,6,external=True)
        self.record(date(2026,12,2))  # No feedback must not lower the score.
        for format_name in ('Online','Online at exam centre'):
            self.feedback(self.record(date(2026,12,3),format=format_name),1)
        self.feedback(self.record(date(2025,12,1)),1)
        db.session.commit()
        data=overview_data(2026)
        self.assertEqual(data['satisfaction'],2.8)  # All 12 ratings, including the other criteria.
        self.assertEqual(data['satisfaction'],summarise_scores(load_report_rows(2026,'Onsite'))['average'])
        self.assertEqual(data['submitted_feedback_count'],3)
        self.assertEqual(data['feedback_count'],9)

    def test_satisfaction_rounding_and_updated_feedback_preserve_multiplied_count(self):
        scores=dict(organisation_score=8,candidate_experience_score=8,communication_score=8)
        self.feedback(self.session_record,8,**scores)
        self.feedback(self.session_record,8,external=True,**scores)
        self.feedback(self.session_record,8,external=True,**scores)
        corrected=self.feedback(self.session_record,9,external=True,
            organisation_score=9,candidate_experience_score=9,communication_score=9)
        db.session.commit()
        data=overview_data(2026)
        self.assertEqual(data['satisfaction'],8.3)
        self.assertEqual((data['submitted_feedback_count'],data['feedback_count']),(4,12))
        corrected.communication_score=5;db.session.commit()
        data=overview_data(2026)
        self.assertEqual(data['satisfaction'],8.0)
        self.assertEqual(data['satisfaction'],summarise_scores(load_report_rows(2026,'Onsite'))['average'])
        self.assertEqual((data['submitted_feedback_count'],data['feedback_count']),(4,12))

    def test_satisfaction_without_submissions_is_unavailable_not_zero(self):
        for year in (2026,2027):
            data=overview_data(year)
            self.assertIsNone(data['satisfaction'])
            self.assertEqual(data['submitted_feedback_count'],0)
            self.assertEqual(data['feedback_count'],0)

    def test_annual_scope_distinct_cities_and_multiple_examiner_ranges(self):
        first = self.session_record
        first.city, first.province = ' Mendoza ', 'Mendoza'
        self.assignment(first, '09:00', '17:00', model=m.ExamSessionSupervisorAssignment)
        same = self.record(date(2026, 7, 1), city='MENDOZA')
        last = self.record(date(2026, 12, 15), city='San Rafael')
        self.assignment(last, '10:00', '17:00', model=m.ExamSessionSupervisorAssignment)
        self.assignment(last, model=m.ExamSessionExaminerAssignment,
            time_ranges=json.dumps([{'start':'09:00','end':'13:00'}, {'start':'15:00','end':'21:45'}]))
        self.record(date(2025, 1, 1), city='Outside year')
        self.record(date(2026, 1, 1), city='Online city', format='Online')
        db.session.commit()
        data = overview_data(2026)
        self.assertEqual((data['session_count'], data['city_count']), (3, 2))
        self.assertEqual((data['cities_visited'], data['exam_sessions'], data['annual_growth']), (6, 9, 12))
        self.assertEqual(data['start_at'], '2026-06-25T09:00:00-03:00')
        self.assertEqual(data['end_at'], '2026-12-15T21:45:00-03:00')

    def test_all_sessions_on_boundary_dates_and_overnight(self):
        self.assignment(self.session_record, '09:00', '17:00')
        same_day = self.record(self.session_record.session_date)
        self.assignment(same_day, '06:15', '12:00', model=m.ExamSessionSupervisorAssignment)
        self.assignment(same_day, '22:00', '01:30', model=m.ExamSessionSupervisorAssignment, is_remote=True)
        self.assignment(same_day, '01:00', '23:59', participation_status='Cancelled')
        self.assignment(same_day, '01:00', '23:59', participation_status='Declined')
        db.session.commit()
        data = overview_data(2026)
        self.assertEqual(data['start_at'], '2026-06-25T06:15:00-03:00')
        self.assertEqual(data['end_at'], '2026-06-26T01:30:00-03:00')

    def test_missing_boundary_schedule_does_not_skip_to_later_session(self):
        later = self.record(date(2026, 12, 1))
        self.assignment(later)
        db.session.commit()
        data = overview_data(2026)
        self.assertIsNone(data['start_at'])
        self.assertIsNotNone(data['end_at'])
        # A populated first assignment cannot conceal another missing start.
        self.assignment(self.session_record)
        self.assignment(self.session_record, start='', end='19:00')
        db.session.commit()
        self.assertIsNone(overview_data(2026)['start_at'])

    def test_missing_end_does_not_claim_season_completed(self):
        self.assignment(self.session_record)
        self.assignment(self.session_record, start='10:00', end='')
        db.session.commit()
        data = overview_data(2026)
        self.assertIsNotNone(data['start_at'])
        self.assertIsNone(data['end_at'])

    def test_emergency_contacts_and_interns_cannot_extend_countdowns(self):
        self.assignment(self.session_record)
        self.assignment(self.session_record, model=m.ExamSessionInternAssignment,
            time_ranges=json.dumps([{'start':'05:00','end':'07:00'}, {'start':'21:00','end':'23:00'}]))
        row = self.session_record
        row.emergency_contact_required = True
        row.emergency_contact_member_id = self.person().id
        row.emergency_contact_start_time = '07:00'
        row.emergency_contact_end_time = '19:00'
        row.emergency_contact_additional_contacts = json.dumps([dict(member_id=self.person().id,
            status='Confirmed', start_time='06:00', end_time='20:00')])
        db.session.commit()
        data = overview_data(2026)
        self.assertEqual(data['start_at'], '2026-06-25T08:00:00-03:00')
        self.assertEqual(data['end_at'], '2026-06-25T18:00:00-03:00')
        self.assertEqual(data['missing_cities'], 1)
        empty = overview_data(2027)
        self.assertEqual(empty['session_count'], 0)
        self.assertIsNone(empty['start_at'])
        self.assertIsNone(empty['end_at'])

    def test_missing_excluded_role_schedules_do_not_block_staff_countdowns(self):
        first = self.session_record
        last = self.record(date(2026, 12, 30))
        for row in (first, last):
            self.assignment(row, '10:00', '17:00')
            self.assignment(row, '', '', model=m.ExamSessionInternAssignment)
            row.emergency_contact_required = True
            row.emergency_contact_member_id = self.person().id
            row.emergency_contact_participation_status = 'Confirmed'
            row.emergency_contact_additional_contacts = json.dumps([
                dict(member_id=self.person().id, status='Confirmed', start_time='', end_time=''),
                dict(member_id=self.person().id, status='Confirmed', start_time='06:00', end_time=''),
                dict(member_id=self.person().id, status='Confirmed', start_time='', end_time='23:00'),
                dict(member_id=self.person().id, status='Cancelled', start_time='05:00', end_time='23:00'),
            ])
        db.session.commit()
        data = overview_data(2026)
        self.assertEqual(data['start_at'], '2026-06-25T10:00:00-03:00')
        self.assertEqual(data['end_at'], '2026-12-30T17:00:00-03:00')
        # A genuinely incomplete staff shift must still block a false end time.
        self.assignment(last, '12:00', '')
        db.session.commit()
        self.assertIsNone(overview_data(2026)['end_at'])

    def test_remote_supervisor_sets_1820_end_despite_intern_1845(self):
        self.assignment(self.session_record, '10:00', '18:00')
        self.assignment(self.session_record, '09:00', '18:20',
            model=m.ExamSessionSupervisorAssignment, is_remote=True)
        self.assignment(self.session_record, '07:00', '18:45', model=m.ExamSessionInternAssignment)
        self.assignment(self.session_record, '06:00', '23:00',
            model=m.ExamSessionSupervisorAssignment, is_remote=True, participation_status='Cancelled')
        db.session.commit()
        data = overview_data(2026)
        self.assertEqual(data['start_at'], '2026-06-25T09:00:00-03:00')
        self.assertEqual(data['end_at'], '2026-06-25T18:20:00-03:00')

    def test_only_excluded_roles_cannot_supply_missing_staff_schedules(self):
        row = self.session_record
        self.assignment(row, '07:00', '18:45', model=m.ExamSessionInternAssignment)
        row.emergency_contact_required = True
        row.emergency_contact_member_id = self.person().id
        row.emergency_contact_start_time = '06:00'
        row.emergency_contact_end_time = '20:00'
        db.session.commit()
        data = overview_data(2026)
        self.assertIsNone(data['start_at'])
        self.assertIsNone(data['end_at'])
        self.assertEqual(data['session_count'], 1)

    def test_view_and_live_data_require_quality_permissions(self):
        user = m.User(full_name='Overview Admin', email='overview@example.com', department='Management',
                      is_active=True, is_superadmin=False)
        user.set_password('test-password')
        db.session.add(user); db.session.commit()
        client = self.login_client_for_user(user)
        url = '/quality-control?tab=onsite_overview&session_year=2026'
        self.assertEqual(client.get(url).status_code, 403)
        self.assertEqual(client.get(url + '&overview_data=1').status_code, 403)
        user.is_superadmin = True; db.session.commit()
        response = client.get(url + '&lang=es')
        self.assertEqual(response.status_code, 200)
        self.assertRegex(response.text, r'<html\b[^>]*\blang="es"')
        self.assertIn('data-unit="seconds"', response.text)
        self.assertIn('data-result="satisfaction"', response.text)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        response = client.get(url + '&overview_data=1')
        self.assertTrue(response.is_json)
        self.assertEqual(response.json['session_count'], 1)
        self.assertIsNone(response.json['satisfaction'])
        self.assertEqual(response.json['feedback_count'],0)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertEqual(client.get(url.replace('2026', '9999')).status_code, 400)
        self.assertIn('Onsite session overview', client.get('/quality-control?session_year=2026').text)
        self.assertFalse(db.session.new)


if __name__ == '__main__':
    unittest.main()
