"""Blind annual reviews: permissions, disclosure, revisions and retained history."""
import json
import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from sqlalchemy import event
from sqlalchemy.orm import Session

os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
from app import create_app, db, models as m
from app.team_feedback import fields_for, flat_fields, normalise_answers


class TeamFeedbackTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config['TESTING'] = True
        self.context = self.app.app_context()
        self.context.push()
        db.drop_all(); db.create_all()
        self.clock = patch('app.team_feedback.datetime', wraps=datetime)
        self.mock_clock = self.clock.start(); self.addCleanup(self.clock.stop)
        self.mock_clock.now.return_value = datetime(2026, 12, 21, 12, tzinfo=timezone.utc)
        self.admin = self.user('Avery Admin', 'Admin')
        self.other_admin = self.user('Other Admin', 'Admin')
        self.manager = self.user('Morgan Management', 'Management')
        self.manager2 = self.user('Second Manager', 'Management')
        self.a = self.client(self.admin)
        self.b = self.client(self.manager)
        self.c = self.client(self.manager2)
        self.url = f'/team-feedback/2026/{self.admin.id}'

    def tearDown(self):
        db.session.remove(); db.drop_all(); self.context.pop()

    def user(self, name, department, active=True, superadmin=False):
        user = m.User(full_name=name, email=name.lower().replace(' ', '.') + '@example.test',
                      department=department, is_active=active, is_superadmin=superadmin, password_hash='not-a-login')
        db.session.add(user); db.session.commit()
        return user

    def client(self, user):
        client = self.app.test_client()
        with client.session_transaction() as state:
            state.update(user=user.full_name, user_id=user.id, user_email=user.email,
                         user_department=user.department, csrf_token='test')
        return client

    def post(self, client, action='save', answers=None, revision=0, url=None, status=200, **extra):
        payload = dict(action=action, revision=revision, csrf='test')
        payload.update(extra)
        if answers is not None:
            payload['answers'] = answers
        response = client.post(url or self.url, json=payload)
        self.assertEqual(response.status_code, status, response.text[:1500])
        return response.get_json()

    def answers(self, side, secret):
        result = {field['key']: 'developing' for field in flat_fields(side) if field['kind'] == 'rating'}
        if side == 'ADMIN':
            result.update(goals=[dict(objective='Achievement', evidence='Verified result', adjustment='Keep improving')],
                          additional_comments=secret)
        else:
            result['shared_strength'] = secret
        return result

    def state(self, side):
        record = m.TeamFeedback.query.filter_by(user_id=self.admin.id, year=2026).one()
        db.session.expire_all()
        return next(part for part in record.parts if part.department == side)

    def complete(self):
        self.post(self.a, 'submit', self.answers('ADMIN', 'ADMIN_PRIVATE_SENTINEL'))
        self.post(self.b, 'submit', self.answers('MANAGEMENT', 'MANAGEMENT_PRIVATE_SENTINEL'))

    def test_department_access_is_independent_from_other_quality_views(self):
        response = self.b.get('/quality-control/team-feedback')
        self.assertEqual(response.status_code, 200)
        self.assertIn('Avery Admin', response.text)
        self.assertIn('Other Admin', response.text)
        self.assertNotIn('Live readiness', response.text)
        self.assertEqual(self.b.get('/quality-control').status_code, 403)
        self.assertEqual(self.b.get('/quality-control?tab=team_feedback&session_year=2026').status_code, 200)
        self.assertEqual(self.b.get('/quality-control?tab=team_feedback').headers['Cache-Control'], 'private, no-store')
        for client in [self.a, self.client(self.user('Super Admin', 'Admin', superadmin=True))]:
            self.assertEqual(client.get('/quality-control/team-feedback').status_code, 403)
            self.assertEqual(client.get('/quality-control?tab=team_feedback').status_code, 403)
            self.assertNotIn('>Team feedback</a>', client.get('/quality-control').text)
        self.assertEqual(self.app.test_client().get(self.url).status_code, 302)

    def test_owner_only_admin_and_actual_active_department_required(self):
        self.assertEqual(self.client(self.other_admin).get(self.url).status_code, 403)
        self.post(self.client(self.other_admin), answers={}, status=403)
        for department in ['Finance', 'Logistics', 'Admissions']:
            client = self.client(self.user('Super ' + department, department, superadmin=True))
            self.assertEqual(client.get(self.url).status_code, 403)
            self.assertEqual(client.get('/quality-control/team-feedback').status_code, 403)
            self.post(client, answers={}, status=403)
        self.admin.is_active = False; db.session.commit()
        self.assertEqual(self.a.get(self.url).status_code, 403)
        self.admin.is_active = True; self.admin.department = 'Finance'; db.session.commit()
        self.assertEqual(self.a.get(self.url).status_code, 403)  # stale session still says Admin
        legacy = self.app.test_client()
        with legacy.session_transaction() as state: state.update(user='admin', user_department='Management')
        self.assertEqual(legacy.get(self.url).status_code, 403)

    def test_navigation_keeps_feedback_year_independent_of_future_exam_session_years(self):
        db.session.add(m.UserMenuPermission(user_id=self.manager.id, menu_key='quality_control', can_view=True))
        db.session.add(m.ExamSession(exam_session_name='Future session', category='Path School', status='Confirmed',
                                    session_date=datetime(2027, 6, 1).date(), format='Online', modules='Speaking'))
        db.session.commit()
        operational = self.b.get('/quality-control?session_year=2027')
        self.assertEqual(operational.status_code, 200)
        self.assertIn('href="/quality-control/team-feedback">Team feedback</a>', operational.text)
        annual = self.b.get('/quality-control/team-feedback')
        self.assertEqual(annual.status_code, 200)
        self.assertIn('href="/quality-control?tab=readiness"', annual.text)
        self.assertEqual(self.b.get('/quality-control?tab=readiness').status_code, 200)

    def test_get_requests_do_not_create_reviews_or_drafts(self):
        writes = []
        def capture(conn, cursor, statement, *args):
            if 'team_feedback' in statement and statement.lstrip().upper().startswith(('INSERT', 'UPDATE', 'DELETE')):
                writes.append(statement)
        event.listen(db.engine, 'before_cursor_execute', capture)
        try:
            for client, path in [(self.a, self.url), (self.b, self.url), (self.b, '/quality-control/team-feedback'), (self.a, '/')]:
                self.assertEqual(client.get(path).status_code, 200)
        finally:
            event.remove(db.engine, 'before_cursor_execute', capture)
        self.assertEqual(writes, [])
        self.assertEqual(m.TeamFeedback.query.count(), 0)

    def test_document_fields_scales_and_button_contract(self):
        self.assertEqual(sum(field['kind'] == 'rating' for field in flat_fields('ADMIN')), 9)
        self.assertEqual(sum(field['kind'] == 'rating' for field in flat_fields('MANAGEMENT')), 9)
        admin = self.a.get(self.url).text
        manager = self.b.get(self.url).text
        for text in ['Cancel', 'Save for later', 'Submit', 'Consolidado', 'Sin evidencia', 'Resumen']:
            self.assertIn(text, admin)
        self.assertIn('data-rows="goals"', admin)
        self.assertNotIn('data-answer="client_care_note"', admin)
        self.assertNotIn('data-rows="goals"', manager)
        self.assertIn('data-answer="first_review"', manager)
        self.assertIn('Sugerida: julio 2027', manager)
        self.assertIn('Dirección<span', manager)
        self.assertIn('data-team-feedback-card', self.a.get('/').text)
        self.assertIn('data-team-feedback-card', self.b.get('/').text)
        finance = self.client(self.user('Finance Person', 'Finance'))
        self.assertNotIn('data-team-feedback-card', finance.get('/').text)

    def test_admin_first_blind_until_both_submit_and_admin_never_sees_management(self):
        self.post(self.a, 'submit', self.answers('ADMIN', 'ADMIN_PRIVATE_SENTINEL'))
        self.assertNotIn('ADMIN_PRIVATE_SENTINEL', self.b.get(self.url).text)
        self.assertNotIn('ADMIN_PRIVATE_SENTINEL', self.c.get(self.url).text)
        self.assertNotIn('ADMIN_PRIVATE_SENTINEL', self.b.get('/quality-control/team-feedback').text)
        draft = self.answers('MANAGEMENT', 'MANAGEMENT_PRIVATE_SENTINEL')
        self.post(self.b, answers=draft)
        self.assertNotIn('ADMIN_PRIVATE_SENTINEL', self.b.get(self.url).text)
        self.assertNotIn('MANAGEMENT_PRIVATE_SENTINEL', self.a.get(self.url).text)
        self.post(self.b, 'submit', draft, revision=1)
        html = self.b.get(self.url).text
        self.assertIn('ADMIN_PRIVATE_SENTINEL', html)
        self.assertIn('MANAGEMENT_PRIVATE_SENTINEL', html)
        self.assertIn('Dos perspectivas, una conversación', html)
        admin = self.a.get(self.url).text
        self.assertNotIn('MANAGEMENT_PRIVATE_SENTINEL', admin)
        self.assertNotIn('data-save-later', admin)
        self.assertIn('View my feedback', self.a.get('/').text)

    def test_management_can_submit_first_without_reading_admin_draft(self):
        self.post(self.a, answers=self.answers('ADMIN', 'HIDDEN_DRAFT'))
        self.post(self.b, 'submit', self.answers('MANAGEMENT', 'HIDDEN_MANAGEMENT'))
        self.assertNotIn('HIDDEN_DRAFT', self.b.get(self.url).text)
        self.assertNotIn('HIDDEN_MANAGEMENT', self.a.get(self.url).text)
        self.post(self.a, 'submit', self.answers('ADMIN', 'ADMIN_DONE'), revision=1)
        html = self.b.get(self.url).text
        self.assertIn('ADMIN_DONE', html)
        self.assertIn('HIDDEN_DRAFT', html)  # history only becomes available after both submit
        self.assertIn('HIDDEN_MANAGEMENT', html)

    def test_shared_management_draft_and_stale_writes_do_not_overwrite(self):
        first = self.post(self.b, answers={'shared_strength': 'FIRST_MANAGER'})
        self.assertIn('FIRST_MANAGER', self.c.get(self.url).text)
        self.post(self.c, answers={'shared_strength': 'STALE_OVERWRITE'}, status=409)
        self.assertEqual(json.loads(self.state('MANAGEMENT').answers_json)['shared_strength'], 'FIRST_MANAGER')
        self.post(self.c, answers={'shared_strength': 'SECOND_MANAGER'}, revision=first['revision'])
        self.assertEqual(self.state('MANAGEMENT').updated_by, self.manager2.full_name)
        self.assertEqual(m.TeamFeedback.query.count(), 1)
        self.assertEqual(m.TeamFeedbackPart.query.count(), 2)
        self.assertEqual(m.TeamFeedbackHistory.query.count(), 2)

    def test_two_departments_have_independent_versions(self):
        self.post(self.a, answers={'additional_comments': 'ADMIN_DRAFT'})
        self.post(self.b, answers={'shared_strength': 'MANAGEMENT_DRAFT'})
        self.assertEqual(self.state('ADMIN').revision, 1)
        self.assertEqual(self.state('MANAGEMENT').revision, 1)
        self.post(self.a, answers={'additional_comments': 'ADMIN_UPDATED'}, revision=1)
        self.assertEqual(json.loads(self.state('MANAGEMENT').answers_json)['shared_strength'], 'MANAGEMENT_DRAFT')
        self.assertNotIn('ADMIN_DRAFT', self.b.get(self.url).text)
        self.assertNotIn('ADMIN_UPDATED', self.b.get(self.url).text)

    def test_atomic_version_guard_catches_an_update_after_the_initial_revision_check(self):
        self.post(self.b, answers={'shared_strength': 'ORIGINAL'})
        part = self.state('MANAGEMENT')
        feedback_id = part.feedback_id
        local_session = db.session()
        called = [False]
        def once(session, context, instances):
            if called[0]: return
            called[0] = True
            with Session(db.engine) as other_session:
                other = other_session.get(m.TeamFeedbackPart, (feedback_id, 'MANAGEMENT'))
                other.answers_json = json.dumps({'shared_strength': 'CONCURRENT_WRITER'})
                other.revision += 1
                other_session.commit()
        event.listen(local_session, 'before_flush', once)
        try:
            self.post(self.b, answers={'shared_strength': 'LATE_OVERWRITE'}, revision=1, status=409)
        finally:
            event.remove(local_session, 'before_flush', once)
        self.assertTrue(called[0])
        self.assertEqual(json.loads(self.state('MANAGEMENT').answers_json)['shared_strength'], 'CONCURRENT_WRITER')
        self.assertEqual(m.TeamFeedbackHistory.query.count(), 1)

    def test_validation_required_rows_ratings_and_dates_is_atomic(self):
        self.post(self.a, 'submit', {}, status=400)
        self.assertEqual(m.TeamFeedback.query.count(), 0)
        answers = self.answers('ADMIN', 'test')
        answers['goals'][0]['evidence'] = ''
        self.post(self.a, 'submit', answers, status=400)
        answers = self.answers('ADMIN', 'test'); answers['client_care'] = 'made-up'
        self.post(self.a, answers=answers, status=400)
        self.post(self.a, answers={'goals': [{'objective': 'Draft only'}]})
        self.assertEqual(self.state('ADMIN').revision, 1)
        self.post(self.a, 'submit', {'goals': [{'objective': 'Draft only'}]}, revision=1, status=400)
        manager = self.answers('MANAGEMENT', 'test'); manager['first_review'] = '31/02/2027'
        self.post(self.b, 'submit', manager, status=400)
        manager['first_review'] = '12/07/2027'; manager['final_review'] = '15/12/2027'
        self.post(self.b, 'submit', manager)

    def test_cross_department_fields_and_invalid_types_are_rejected(self):
        self.post(self.a, answers={'shared_strength': 'Admin cannot assess'}, status=400)
        self.post(self.b, answers={'additional_comments': 'Manager cannot edit Admin'}, status=400)
        self.post(self.a, answers={'goals': [{'objective': 'x', 'extra': 'wrong'}]}, status=400)
        self.post(self.a, answers={'additional_comments': 42}, status=400)
        self.post(self.b, answers={'priorities': [{}] * 4}, status=400)
        self.post(self.a, answers={'additional_comments': 'x' * 8001}, status=400)
        self.assertEqual(m.TeamFeedback.query.count(), 0)

    def test_csrf_revision_and_action_guards(self):
        self.post(self.a, answers={}, csrf='wrong', status=403)
        self.post(self.a, answers={}, revision='0', status=400)
        self.post(self.a, action='delete', status=400)
        for action in ['edit', 'reopen', 'acknowledge']:
            self.post(self.a, action=action, status=403)
        self.assertEqual(m.TeamFeedback.query.count(), 0)

    def test_submitted_parts_are_read_only_until_explicitly_reopened(self):
        self.complete()
        for client, side in [(self.a, 'ADMIN'), (self.b, 'MANAGEMENT')]:
            for action in ['save', 'submit']:
                self.post(client, action, self.answers(side, 'ILLEGAL_CHANGE'), revision=1, status=409)
        self.assertNotIn('ILLEGAL_CHANGE', self.b.get(self.url).text)
        self.post(self.b, 'edit', revision=1)
        self.assertFalse(self.state('MANAGEMENT').submitted_at)
        self.assertIn('MANAGEMENT_PRIVATE_SENTINEL', self.b.get(self.url).text)
        self.assertNotIn('ADMIN_PRIVATE_SENTINEL', self.b.get(self.url).text)
        self.assertTrue(self.state('ADMIN').submitted_at)
        self.post(self.b, 'submit', self.answers('MANAGEMENT', 'NEW_MANAGEMENT'), revision=2)
        self.assertIn('ADMIN_PRIVATE_SENTINEL', self.b.get(self.url).text)
        self.assertNotIn('NEW_MANAGEMENT', self.a.get(self.url).text)

    def test_reopening_preserves_answers_and_history_and_hides_comparison(self):
        self.complete()
        self.post(self.b, 'reopen', revision=1)
        self.assertFalse(self.state('ADMIN').submitted_at)
        self.assertTrue(self.state('MANAGEMENT').submitted_at)
        admin = self.a.get(self.url).text
        self.assertIn('ADMIN_PRIVATE_SENTINEL', admin)
        self.assertIn('data-save-later', admin)
        self.assertNotIn('MANAGEMENT_PRIVATE_SENTINEL', admin)
        self.assertNotIn('ADMIN_PRIVATE_SENTINEL', self.b.get(self.url).text)
        self.post(self.a, 'submit', self.answers('ADMIN', 'UPDATED_ADMIN'), revision=2)
        manager = self.b.get(self.url).text
        self.assertIn('UPDATED_ADMIN', manager)
        self.assertIn('ADMIN_PRIVATE_SENTINEL', manager)
        self.assertIn('ADMIN actualizó sus respuestas', manager)
        self.post(self.b, 'acknowledge', revision=1)
        self.assertNotIn('ADMIN actualizó sus respuestas', self.b.get(self.url).text)
        self.assertEqual(m.TeamFeedbackHistory.query.count(), 5)

    def test_reopening_can_happen_before_management_submission(self):
        self.post(self.a, 'submit', self.answers('ADMIN', 'OLD_ADMIN'))
        self.post(self.b, 'reopen', revision=1)
        self.post(self.a, 'submit', self.answers('ADMIN', 'NEW_ADMIN'), revision=2)
        self.assertNotIn('NEW_ADMIN', self.b.get(self.url).text)
        self.post(self.b, 'submit', self.answers('MANAGEMENT', 'MANAGEMENT'))
        self.assertIn('NEW_ADMIN', self.b.get(self.url).text)
        self.assertNotIn('ADMIN actualizó sus respuestas', self.b.get(self.url).text)

    def test_annual_history_is_isolated_and_does_not_depend_on_exam_session_years(self):
        self.complete()
        with patch('app.team_feedback.datetime', wraps=datetime) as clock:
            clock.now.return_value = datetime(2027, 1, 3, 12, tzinfo=timezone.utc)
            new = self.url.replace('/2026/', '/2027/')
            self.assertNotIn('ADMIN_PRIVATE_SENTINEL', self.a.get(new).text)
            self.post(self.a, answers={'additional_comments': 'NEXT_YEAR'}, url=new)
            self.assertNotIn('NEXT_YEAR', self.a.get(self.url).text)
            self.assertNotIn('NEXT_YEAR', self.b.get(new).text)
            self.assertIn('ADMIN_PRIVATE_SENTINEL', self.b.get(self.url).text)
            self.assertIn('data-feedback-year', self.a.get(new).text)
            self.assertIn(self.url, self.a.get(new).text)
            self.assertEqual(self.b.get('/quality-control?tab=team_feedback&session_year=2026').status_code, 200)
        self.assertEqual(self.a.get(self.url.replace('/2026/', '/2025/')).status_code, 404)
        self.assertEqual(self.b.get('/quality-control/team-feedback?year=bad').status_code, 400)

    def test_noop_saves_do_not_add_revisions_or_history(self):
        answers = {'additional_comments': 'Already saved'}
        self.post(self.a, answers=answers)
        result = self.post(self.a, answers=answers, revision=1)
        self.assertEqual(result['revision'], 1)
        self.assertEqual(m.TeamFeedbackHistory.query.count(), 1)

    def test_management_resubmitting_during_admin_reopening_does_not_acknowledge_unseen_changes(self):
        self.complete()
        self.post(self.b, 'reopen', revision=1)
        self.post(self.b, 'edit', revision=1)
        self.post(self.b, 'submit', self.answers('MANAGEMENT', 'REVISED_MANAGEMENT'), revision=2)
        self.post(self.a, 'submit', self.answers('ADMIN', 'REVISED_ADMIN'), revision=2)
        self.assertIn('ADMIN actualizó sus respuestas', self.b.get(self.url).text)

    def test_historical_reviews_remain_visible_for_inactive_or_transferred_staff(self):
        self.complete()
        self.admin.is_active = False; self.admin.department = 'Logistics'; db.session.commit()
        self.assertIn('Historical review', self.b.get('/quality-control/team-feedback').text)
        self.assertIn('ADMIN_PRIVATE_SENTINEL', self.b.get(self.url).text)
        inactive = self.user('Inactive Admin', 'Admin', active=False)
        self.assertNotIn('Inactive Admin', self.b.get('/quality-control/team-feedback').text)
        self.post(self.b, answers={}, url=f'/team-feedback/2026/{inactive.id}', status=403)

    def test_user_text_is_escaped_in_form_and_comparison(self):
        attack = '</textarea><script>window.XSS_TEST=1</script>'
        self.post(self.a, 'submit', self.answers('ADMIN', attack))
        self.assertNotIn(attack, self.a.get(self.url).text)
        self.post(self.b, 'submit', self.answers('MANAGEMENT', attack))
        html = self.b.get(self.url).text
        self.assertNotIn(attack, html)
        self.assertIn('&lt;script&gt;', html)
        self.assertEqual(self.b.get(self.url).headers['Cache-Control'], 'private, no-store')


if __name__ == '__main__':
    unittest.main()
