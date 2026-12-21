import json
import unittest
from datetime import date, datetime, timezone
from unittest.mock import patch

from app import db, models as m
from app.return_package import presentation
from app.supervisor_material_return import ITEMS, VERIFY_ACTION, ISSUE_ACTION
from tests import test_return_package as fixtures


class SupervisorMaterialReturnTest(unittest.TestCase):
    setUpBase = fixtures.ReturnPackageTest.setUpBase
    setUp = fixtures.ReturnPackageTest.setUp
    tearDown = fixtures.ReturnPackageTest.tearDown
    peer = fixtures.ReturnPackageTest.peer
    complete_records = fixtures.ReturnPackageTest.complete_records

    def state(self, record=None):
        response = self.client.get(f'/pre-session-control-tower/post/sessions/{(record or self.record).id}/return-package')
        self.assertEqual(response.status_code, 200, response.json)
        return response.json['state']

    def receive(self):
        from app.return_arrival import group
        for _, control in group(self.record):
            control.return_received_date = date(2026, 11, 14)
            control.return_received_at = datetime(2026, 11, 14, 15, tzinfo=timezone.utc)
            control.return_received_location = 'Depot'
        db.session.commit()

    def save(self, item='dice', value='received', record=None, **fields):
        record = record or self.record
        revision = fields.pop('materials_revision', self.state(record)['supervisor_materials']['revision'])
        return self.client.post(f'/pre-session-control-tower/post/sessions/{record.id}/return-package',
            data=dict(action='supervisor_material', item=item, value=value, csrf_token='test', materials_revision=revision, **fields))

    def set_all(self, value='received'):
        for item in ITEMS:
            response = self.save(item, value)
            self.assertEqual(response.status_code, 200, response.json)
        return self.state()

    def bundle(self, record=None, number=1, due=date(2026, 11, 14)):
        record = record or self.record
        bundle = m.DigitalisationBundle(year=2026, number=number, shipment_date=due)
        db.session.add(bundle); db.session.flush()
        db.session.add(m.DigitalisationBundleSession(exam_session_id=record.id, bundle_id=bundle.id))
        db.session.commit()
        return bundle

    def test_receipt_unlocks_independently_of_other_controls_and_counts_four_sections(self):
        state = self.state()
        self.assertEqual(state['total_sections'], 4)
        self.assertTrue(state['supervisor_materials']['applicable'])
        self.assertFalse(state['supervisor_materials']['enabled'])
        self.assertFalse(state['supervisor_materials']['verify_action']['active'])
        self.assertEqual(self.save().status_code, 403)
        self.receive()
        state = self.state()
        self.assertEqual(state['gate'], 'SEMI-UNBLOCKED')
        self.assertTrue(state['supervisor_materials']['can_edit'])
        self.assertTrue(state['supervisor_materials']['verify_action']['active'])
        self.assertEqual(state['supervisor_materials']['verify_action']['description'], VERIFY_ACTION)
        self.assertEqual(self.save().status_code, 200)

    def test_pending_missing_completed_and_reset_actions(self):
        self.receive()
        result = self.save(value='not_received')
        self.assertEqual(result.status_code, 200, result.json)
        materials = result.json['state']['supervisor_materials']
        self.assertTrue(materials['verify_action']['active'])
        self.assertTrue(materials['issue_action']['active'])
        self.assertEqual(materials['issue_action']['description'], ISSUE_ACTION)
        self.assertFalse(materials['completed'])
        for item in list(ITEMS)[1:]:
            self.assertEqual(self.save(item).status_code, 200)
        materials = self.state()['supervisor_materials']
        self.assertFalse(materials['verify_action']['active'])
        self.assertTrue(materials['issue_action']['active'])
        self.assertFalse(materials['completed'])
        self.assertEqual(self.save(value='').status_code, 200)
        materials = self.state()['supervisor_materials']
        self.assertTrue(materials['verify_action']['active'])
        self.assertFalse(materials['issue_action']['active'])
        self.assertEqual(self.save().status_code, 200)
        state = self.state()
        self.assertTrue(state['supervisor_materials']['completed'])
        self.assertEqual(state['completed_sections'], 2)
        self.assertFalse(state['supervisor_materials']['issue_action']['active'])
        self.assertFalse(state['supervisor_materials']['verify_action']['active'])
        self.assertEqual(self.save(value='').status_code, 200)
        self.assertFalse(self.state()['supervisor_materials']['completed'])
        self.assertIn('Received → Pending', self.state()['history'][0]['text'])

    def test_overall_completion_requires_all_materials_received(self):
        self.receive(); self.complete_records()
        review = dict(completed=True, started=True)
        with patch('app.package_review.presentation', return_value=review):
            self.assertEqual(self.state()['progress'], 'In progress')
            self.set_all('not_received')
            self.assertEqual(self.state()['progress'], 'In progress')
            self.set_all()
            state = self.state()
            self.assertEqual(state['progress'], 'Completed')
            self.assertEqual(state['completed_sections'], state['total_sections'])

    def test_combined_return_shares_checks_without_concatenation(self):
        peer, control = self.peer(date(2026, 11, 12))
        self.receive()
        self.assertEqual(self.save(record=peer, value='not_received').status_code, 200)
        for record in (self.record, peer):
            self.assertEqual(self.state(record)['supervisor_materials']['items'][0]['state'], 'not_received')
        self.assertEqual(self.save(record=peer, value='').status_code, 200)
        self.assertEqual(self.state()['supervisor_materials']['items'][0]['state'], '')
        self.set_all()
        self.assertTrue(self.state(peer)['supervisor_materials']['completed'])
        self.assertEqual(m.SupervisorMaterialReturn.query.count(), 2)
        self.assertTrue(any('Supervisor material return' in event['text'] for event in self.state(peer)['history']))

    def test_group_changes_reset_and_restoring_group_does_not_restore_old_checks(self):
        peer, control = self.peer(date(2026, 11, 12))
        self.receive(); self.set_all()
        original = self.control.combined_return_session_ids_json
        self.control.combined_return_session_ids_json = '[]'
        db.session.commit()
        self.assertFalse(self.state()['supervisor_materials']['completed'])
        self.control.combined_return_session_ids_json = original
        db.session.commit()
        self.assertFalse(self.state(peer)['supervisor_materials']['completed'])
        self.assertTrue(all(not item['state'] for item in self.state()['supervisor_materials']['items']))
        self.assertTrue(any('checks reset' in event['text'] for event in self.state()['history']))

    def test_receipt_reversal_resets_and_history_survives(self):
        self.receive(); self.set_all()
        original = self.control.return_received_at
        self.control.return_received_at = None; db.session.commit()
        self.assertFalse(self.state()['supervisor_materials']['enabled'])
        self.control.return_received_at = original; db.session.commit()
        self.assertFalse(self.state()['supervisor_materials']['completed'])
        self.assertGreaterEqual(len(self.state()['history']), 5)

    def test_supervisor_identity_change_resets_without_reviving_old_checks(self):
        self.receive(); self.set_all()
        person = m.AcademicStaff(full_name='Replacement Supervisor', status='Active', roles='Supervisor')
        db.session.add(person); db.session.flush()
        self.assignment.team_member_id = person.id; db.session.commit()
        self.assertFalse(self.state()['supervisor_materials']['completed'])
        self.assignment.team_member_id = self.person.id; db.session.commit()
        self.assertFalse(self.state()['supervisor_materials']['completed'])

    def test_only_final_confirmed_onsite_supervisors_apply_using_existing_notice_rule(self):
        for field, value in [('is_remote', True), ('participation_status', 'Pending')]:
            original = getattr(self.assignment, field)
            setattr(self.assignment, field, value); db.session.commit()
            state = self.state()
            self.assertFalse(state['supervisor_materials']['applicable'])
            self.assertEqual(state['total_sections'], 3)
            setattr(self.assignment, field, original); db.session.commit()
        later = m.ExamSession(exam_session_name='Later responsibility', category='Path School', status='Pending',
            session_date=date(2026, 12, 1), shifts='Morning', modules='Speaking', format='Onsite')
        db.session.add(later); db.session.flush()
        examiner = m.ExamSessionExaminerAssignment(exam_session_id=later.id, team_member_id=self.person.id,
            participation_status='Confirmed', is_shipment_recipient=True)
        db.session.add(examiner); db.session.commit()
        self.assertFalse(self.state()['supervisor_materials']['applicable'])
        examiner.is_shipment_recipient = False; db.session.commit()
        self.assertTrue(self.state()['supervisor_materials']['applicable'])
        self.record.format = 'Online'; db.session.commit()
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_counts_match_staff_notice_and_changed_quantities_reset(self):
        outbound = m.ExamSessionShipmentBundle(supervisor_staff_id=self.person.id, delivery_address='Address')
        db.session.add(outbound); db.session.flush()
        db.session.add(m.ExamSessionShipmentBundleSession(bundle_id=outbound.id, exam_session_id=self.record.id))
        examiner = m.ExamSessionExaminerAssignment(exam_session_id=self.record.id, team_member_id=self.person.id)
        db.session.add(examiner); db.session.commit()
        from app.staff_return_materials import last_session_notice
        count = last_session_notice(self.record, self.assignment, 'supervisor')['count']
        self.assertEqual(self.state()['supervisor_materials']['items'][0]['label'], f'Dice ({count} items)')
        self.receive(); self.set_all()
        extra = m.AcademicStaff(full_name='Second examiner', status='Active', roles='Examiner')
        db.session.add(extra); db.session.flush()
        db.session.add(m.ExamSessionExaminerAssignment(exam_session_id=self.record.id, team_member_id=extra.id))
        db.session.commit()
        state = self.state()['supervisor_materials']
        self.assertEqual(state['items'][0]['label'], 'Dice (2 items)')
        self.assertEqual(state['items'][1]['label'], 'Speaker (2 items)')
        self.assertFalse(state['completed'])

    def test_same_deadline_and_both_overdue_chips_with_per_session_deadlines(self):
        peer, control = self.peer(date(2026, 11, 12))
        self.bundle(); self.bundle(peer, 2, date(2026, 11, 15)); self.receive()
        self.save(value='not_received')
        for record, overdue in [(self.record, True), (peer, False)]:
            state = self.state(record)
            materials = state['supervisor_materials']
            self.assertEqual(materials['deadline'], state['review_action']['deadline'])
            self.assertEqual(materials['verify_action']['overdue'], overdue)
            self.assertEqual(materials['issue_action']['overdue'], overdue)
        response = self.client.get('/pre-session-control-tower?view=post&session_year=2026')
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn(VERIFY_ACTION, html)
        self.assertIn(ISSUE_ACTION, html)
        self.assertIn('data-supervisor-materials', html)

    def test_stale_security_and_invalid_input_leave_saved_checks_untouched(self):
        self.receive()
        revision = self.state()['supervisor_materials']['revision']
        self.assertEqual(self.save().status_code, 200)
        self.assertEqual(self.save('speaker', materials_revision=revision).status_code, 409)
        self.assertEqual(self.save('unknown').status_code, 400)
        self.assertEqual(self.save(value='invalid').status_code, 400)
        response = self.client.post(self.url, data=dict(action='supervisor_material', csrf_token='bad'))
        self.assertEqual(response.status_code, 403)
        with patch('app.routes.user_can_edit', return_value=False):
            self.assertFalse(self.state()['supervisor_materials']['can_edit'])
            self.assertEqual(self.save('speaker').status_code, 403)
        self.assertEqual([item['state'] for item in self.state()['supervisor_materials']['items']], ['received', '', '', ''])

    def test_unrelated_edits_preserve_checks(self):
        self.receive(); self.set_all()
        self.record.exam_session_name = 'Renamed session'
        self.control.note = 'An unrelated admin note'
        db.session.commit()
        self.assertTrue(self.state()['supervisor_materials']['completed'])


    def test_my_actions_tracks_logistics_verification_and_admin_missing_materials(self):
        user=m.User(full_name='QA Logistics',email='materials-logistics@example.com',department='Logistics',
                    is_superadmin=True,is_active=True,password_hash='test')
        db.session.add(user);db.session.commit()
        with self.client.session_transaction() as state:
            state.update(user=user.full_name,user_id=user.id,user_email=user.email,user_department=user.department)
        endpoint='/my-actions?session_year=2026&actions_section=supervisor_materials'
        self.assertNotIn(VERIFY_ACTION,self.client.get(endpoint).get_data(as_text=True))
        self.receive()
        response=self.client.get(endpoint)
        self.assertEqual(response.status_code,200)
        self.assertIn(VERIFY_ACTION,response.get_data(as_text=True))
        self.assertIn('open_return_package=',response.get_data(as_text=True))
        self.assertEqual(self.save(value='not_received').status_code,200)
        user.department='Admin';db.session.commit()
        response=self.client.get(endpoint)
        self.assertEqual(response.status_code,200)
        self.assertIn(ISSUE_ACTION,response.get_data(as_text=True))
        self.set_all()
        self.assertNotIn(ISSUE_ACTION,self.client.get(endpoint).get_data(as_text=True))
        user.department='Logistics';db.session.commit()
        self.assertNotIn(VERIFY_ACTION,self.client.get(endpoint).get_data(as_text=True))
