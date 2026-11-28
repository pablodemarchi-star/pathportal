import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from app import db
from app import models as m
from app import routes as r
from tests import test_staff_portal_logistics as fixtures


class ShipmentReassignmentTest(unittest.TestCase):
    setUpBase = fixtures.StaffPortalLogisticsTest.setUp
    tearDown = fixtures.StaffPortalLogisticsTest.tearDown

    def setUp(self):
        self.setUpBase()
        self.other = m.AcademicStaff(full_name='New recipient', roles='Supervisor, Examiner', status='Active', city='Cordoba')
        db.session.add(self.other)
        self.assignment = m.ExamSessionSupervisorAssignment(exam_session_id=self.record.id, team_member_id=self.person.id,
            participation_status='Confirmed', staffing_role_check_verified=True, is_shipment_recipient=True, logistics_type='')
        db.session.add(self.assignment); db.session.commit()
        self.source = r.create_auto_shipment_bundle(self.person, [self.record], self.record.session_date.year)
        self.source.status = 'Delivered successfully'
        self.source.tracking_number = 'ORIGINAL-TRACKING'
        self.source.dispatched_at = datetime.now(timezone.utc)
        self.source.delivered_at = datetime.now(timezone.utc)
        for item in self.source.checklist_items:
            item.is_checked = True
            item.checked_by = 'original'
        db.session.commit()

    def extra_session(self, name, member, status='Confirmed'):
        record = m.ExamSession(exam_session_name=name, category='Path School', status='Pending',
            session_date=self.record.session_date, shifts='Morning', modules='Speaking', format='Onsite')
        db.session.add(record); db.session.flush()
        db.session.add(m.ExamSessionScheduleWorkflow(exam_session_id=record.id, status='Approved'))
        db.session.add(m.ExamSessionSupervisorAssignment(exam_session_id=record.id, team_member_id=member.id,
            participation_status=status, is_shipment_recipient=True))
        db.session.commit()
        return record

    def change(self):
        self.assignment.team_member_id = self.other.id
        self.assignment.participation_status = 'Pre-confirmed'
        db.session.commit()
        row = db.session.get(m.ShipmentRecipientReassignment, self.record.id)
        self.assertIsNotNone(row)
        self.assertEqual(row.status, 'pending')
        return row

    def resolve(self, review, decision, **extra):
        return self.client.post(f'/pre-session-control-tower/sessions/{self.record.id}/shipments/recipient-review',
            data=dict(csrf_token='test', review_revision=str(review.revision), decision=decision, **extra))

    def test_move_is_immediate_preserves_source_and_joins_target(self):
        sibling = self.extra_session('Original sibling', self.person)
        db.session.add(m.ExamSessionShipmentBundleSession(bundle=self.source, exam_session_id=sibling.id))
        other_session = self.extra_session('New recipient existing session', self.other)
        target = r.create_auto_shipment_bundle(self.other, [other_session], self.record.session_date.year)
        target.status = 'Recipient review successful'
        db.session.commit()
        original = (self.source.status, self.source.tracking_number, self.source.delivered_at,
                    [(i.item_key, i.is_checked) for i in self.source.checklist_items])
        review = self.change()
        self.assertEqual(review.bundle_id, target.id)
        self.assertEqual({link.exam_session_id for link in self.source.session_links}, {sibling.id})
        self.assertEqual({link.exam_session_id for link in target.session_links}, {self.record.id, other_session.id})
        self.assertEqual(original, (self.source.status, self.source.tracking_number, self.source.delivered_at,
                    [(i.item_key, i.is_checked) for i in self.source.checklist_items]))
        view = r.shipment_bundle_view(target)
        self.assertTrue(view['review_required'])
        self.assertFalse(view['completed'])
        self.assertEqual(view['gate']['status'], 'REVIEW REQUIRED')
        self.assertFalse(view['gate']['blocked'])
        self.assertEqual(self.resolve(review, 'transferred').status_code, 302)
        self.assertEqual(target.status, 'Recipient review successful')
        self.assertFalse(r.shipment_bundle_view(target)['review_required'])
        self.assertEqual(self.assignment.participation_status, 'Pre-confirmed')
        self.assignment.participation_status = 'Confirmed'; db.session.commit()
        self.assertEqual(target.status, 'Recipient review successful')
        self.assertEqual(self.source.status, original[0])

    def test_empty_source_is_deleted_and_transfer_keeps_original_evidence(self):
        source_id = self.source.id
        review = self.change()
        target = review.bundle
        self.assertIsNone(db.session.get(m.ExamSessionShipmentBundle, source_id))
        self.assertEqual(m.ExamSessionShipmentBundle.query.count(), 1)
        self.assertEqual(json.loads(review.snapshot_json)['tracking_number'], 'ORIGINAL-TRACKING')
        self.assertEqual(self.resolve(review, 'transferred').status_code, 302)
        self.assertEqual(target.status, 'Delivered successfully')
        self.assertEqual(target.tracking_number, 'ORIGINAL-TRACKING')
        self.assertTrue(all(i.is_checked for i in target.checklist_items))
        self.assertEqual(r.shipment_bundle_gate_contract([self.record])['status'], 'UNBLOCKED')

    def test_new_shipment_separates_dispatched_target_without_changing_its_sessions(self):
        peer = self.extra_session('Already dispatched peer', self.other)
        target = r.create_auto_shipment_bundle(self.other, [peer], self.record.session_date.year)
        target.status = 'Dispatched'; target.tracking_number = 'TARGET-TRACKING'; db.session.commit()
        review = self.change()
        self.assertEqual(review.bundle_id, target.id)
        response = self.resolve(review, 'new_shipment')
        self.assertEqual(response.status_code, 302)
        self.assertNotEqual(review.bundle_id, target.id)
        self.assertEqual(target.status, 'Dispatched')
        self.assertEqual(target.tracking_number, 'TARGET-TRACKING')
        self.assertEqual([link.exam_session_id for link in target.session_links], [peer.id])
        self.assertEqual(review.bundle.status, 'Preparing bundle')
        self.assertEqual([link.exam_session_id for link in review.bundle.session_links], [self.record.id])
        self.assertFalse(any(i.is_checked for i in review.bundle.checklist_items))
        r.reconcile_auto_shipment_bundles([self.record, peer])
        self.assertEqual(m.ExamSessionShipmentBundleSession.query.filter_by(exam_session_id=self.record.id).one().bundle_id, review.bundle_id)

    def test_new_shipment_uses_existing_preparation_bundle(self):
        peer = self.extra_session('Preparation peer', self.other)
        target = r.create_auto_shipment_bundle(self.other, [peer], self.record.session_date.year)
        target.status = 'Ready to dispatch'
        for item in target.checklist_items: item.is_checked = True
        db.session.commit()
        review = self.change()
        self.assertEqual(target.status, 'Ready to dispatch')
        self.assertEqual(self.resolve(review, 'new_shipment').status_code, 302)
        self.assertEqual(review.bundle_id, target.id)
        self.assertEqual(target.status, 'Preparing bundle')
        self.assertFalse(any(i.is_checked for i in target.checklist_items))

    def test_pending_review_blocks_mutations_and_stale_decisions(self):
        review = self.change(); target = review.bundle
        item = target.checklist_items[0]
        for url, data in [
            (f'/pre-session-control-tower/shipments/bundles/{target.id}', {}),
            (f'/pre-session-control-tower/shipments/bundles/{target.id}/status', {'new_status':'Dispatched'}),
            (f'/pre-session-control-tower/shipments/checklist-items/{item.id}', {'is_checked':'1'}),
            (f'/pre-session-control-tower/sessions/{self.record.id}/shipments/bundles', {})]:
            response = self.client.post(url, data={'csrf_token':'test', **data})
            self.assertEqual(response.status_code, 409, url)
        self.assertEqual(self.resolve(review, 'invalid').status_code, 400)
        self.assertEqual(self.client.post(f'/pre-session-control-tower/sessions/{self.record.id}/shipments/recipient-review',
            data={'csrf_token':'bad', 'review_revision':str(review.revision), 'decision':'transferred'}).status_code, 400)
        self.assertEqual(self.client.post(f'/pre-session-control-tower/sessions/{self.record.id}/shipments/recipient-review',
            data={'csrf_token':'test', 'review_revision':'0', 'decision':'transferred'}).status_code, 409)
        self.assertEqual(self.resolve(review, 'transferred').status_code, 302)
        self.assertEqual(self.resolve(review, 'new_shipment').status_code, 409)

    def test_reassignment_to_examiner_and_invitation_without_logistics(self):
        self.assignment.is_shipment_recipient = False
        examiner = m.ExamSessionExaminerAssignment(exam_session_id=self.record.id, team_member_id=self.other.id,
            participation_status='Pre-confirmed', staffing_role_check_verified=True, is_shipment_recipient=True, logistics_type='')
        db.session.add(examiner); db.session.commit()
        review = db.session.get(m.ShipmentRecipientReassignment, self.record.id)
        self.assertEqual(review.bundle.supervisor_staff_id, self.other.id)
        response = self.client.post(f'/pre-session-control-tower/sessions/{self.record.id}/staffing-assignments/examiner/{examiner.id}/submit',
            data={'csrf_token':'test'}, headers={'Accept':'application/json'})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertEqual(review.status, 'pending')
        self.assertEqual(self.assignment.participation_status, 'Confirmed')

    def test_reconciliation_is_idempotent_and_modal_has_review_choices(self):
        review = self.change(); target_id = review.bundle_id
        for _ in range(2): r.reconcile_auto_shipment_bundles([self.record])
        self.assertEqual(m.ExamSessionShipmentBundle.query.count(), 1)
        self.assertEqual(review.bundle_id, target_id)
        self.assertEqual(review.status, 'pending')
        response = self.client.get(f'/pre-session-control-tower?session_year={self.record.session_date.year}&view=sessions&session_modal={self.record.id}&open_schedule_modal={self.record.id}&shipments_only=1')
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('REVIEW REQUIRED', html)
        self.assertIn('data-shipment-recipient-review', html)
        self.assertIn('Materials already reassigned', html)
        self.assertIn('inert class="shipment-review-locked"', html)

    def test_multiple_transferred_sessions_keep_original_bundle_states(self):
        sibling = self.extra_session('Second transferred session', self.person)
        db.session.add(m.ExamSessionShipmentBundleSession(bundle=self.source, exam_session_id=sibling.id))
        db.session.commit()
        sibling_assignment = m.ExamSessionSupervisorAssignment.query.filter_by(exam_session_id=sibling.id).one()
        self.assignment.team_member_id = self.other.id
        sibling_assignment.team_member_id = self.other.id
        self.assignment.participation_status = sibling_assignment.participation_status = 'Pending'
        db.session.commit()
        first = db.session.get(m.ShipmentRecipientReassignment, self.record.id)
        second = db.session.get(m.ShipmentRecipientReassignment, sibling.id)
        self.assertEqual(first.bundle_id, second.bundle_id)
        self.assertEqual(self.resolve(first, 'transferred').status_code, 302)
        self.assertTrue(r.shipment_bundle_view(first.bundle)['review_required'])
        response = self.client.post(f'/pre-session-control-tower/sessions/{sibling.id}/shipments/recipient-review',
            data={'csrf_token':'test', 'review_revision':str(second.revision), 'decision':'transferred'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(first.bundle.status, 'Delivered successfully')
        self.assertEqual(first.bundle.tracking_number, 'ORIGINAL-TRACKING')
        self.assertEqual(r.shipment_bundle_view(first.bundle)['gate']['status'], 'UNBLOCKED')

    def test_rollback_preserves_assignment_and_original_bundle(self):
        original_id = self.source.id
        self.assignment.team_member_id = self.other.id
        with patch('app.routes.shipment_event', side_effect=RuntimeError('Simulated storage failure')):
            with self.assertRaises(RuntimeError):
                db.session.commit()
        db.session.rollback()
        self.assertEqual(self.assignment.team_member_id, self.person.id)
        self.assertEqual(m.ExamSessionShipmentBundleSession.query.filter_by(exam_session_id=self.record.id).one().bundle_id, original_id)
        self.assertEqual(m.ExamSessionShipmentBundle.query.count(), 1)
        self.assertEqual(m.ShipmentRecipientReassignment.query.count(), 0)

    def test_confirmation_does_not_reopen_review_or_reset_other_sections(self):
        review = self.change()
        self.resolve(review, 'transferred')
        target_id = review.bundle_id
        added = self.client.post(f'/pre-session-control-tower/sessions/{self.record.id}/staffing-assignments/supervisor/{self.assignment.id}/submit',
            data={'csrf_token':'test'}, headers={'Accept':'application/json'})
        self.assertEqual(added.status_code, 200)
        submission = m.StaffExamSessionSubmission.query.filter_by(assignment_type='supervisor', assignment_id=self.assignment.id).one()
        with self.client.session_transaction() as state:
            state['csrf_token'] = 'test'
        response = self.client.post(f'/my-exam-sessions/{submission.share.token}/sessions/{self.record.id}/assignments/supervisor/{self.assignment.id}/confirm',
            data={'csrf_token':'test'})
        self.assertEqual(response.status_code, 303)
        self.assertEqual(self.assignment.participation_status, 'Confirmed')
        self.assertEqual(review.status, 'transferred')
        self.assertEqual(review.bundle_id, target_id)
        self.assertEqual(review.bundle.status, 'Delivered successfully')
        self.assertEqual(m.ExamSessionScheduleWorkflow.query.filter_by(exam_session_id=self.record.id).one().status, 'Approved')
        self.assertTrue(all(item.is_checked for item in review.bundle.checklist_items))

    def test_occupied_delivered_bundle_wins_over_empty_preparation_placeholder(self):
        peer = self.extra_session('Existing delivered session', self.other)
        occupied = r.create_auto_shipment_bundle(self.other, [peer], self.record.session_date.year)
        occupied.status = 'Delivered successfully'
        occupied.tracking_number = 'DELIVERED-TRACKING'
        empty = r.create_auto_shipment_bundle(self.other, [], self.record.session_date.year)
        db.session.commit()
        review = self.change()
        self.assertEqual(review.bundle_id, occupied.id)
        self.assertEqual(empty.session_links, [])
        self.assertEqual(self.resolve(review, 'transferred').status_code, 302)
        self.assertEqual(review.bundle_id, occupied.id)
        self.assertEqual(occupied.status, 'Delivered successfully')
        self.assertEqual(occupied.tracking_number, 'DELIVERED-TRACKING')
        self.assertEqual({link.exam_session_id for link in occupied.session_links}, {peer.id, self.record.id})
        self.assertEqual(empty.session_links, [])

    def test_empty_preparation_bundle_is_used_only_after_new_shipment_decision(self):
        peer = self.extra_session('Existing dispatched session', self.other)
        occupied = r.create_auto_shipment_bundle(self.other, [peer], self.record.session_date.year)
        occupied.status = 'Dispatched'
        empty = r.create_auto_shipment_bundle(self.other, [], self.record.session_date.year)
        db.session.commit()
        review = self.change()
        self.assertEqual(review.bundle_id, occupied.id)
        self.assertEqual(self.resolve(review, 'new_shipment').status_code, 302)
        self.assertEqual(review.bundle_id, empty.id)
        self.assertEqual([link.exam_session_id for link in empty.session_links], [self.record.id])
        self.assertEqual([link.exam_session_id for link in occupied.session_links], [peer.id])
        self.assertEqual(occupied.status, 'Dispatched')
