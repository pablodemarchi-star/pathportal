import io
import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from app import db, models as m
from app import post_attendance as attendance
from app import absence_window
from tests import test_post_attendance as base


class FixedDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 11, 18, 12, tzinfo=timezone.utc).astimezone(tz)


class AbsenceWindowTest(unittest.TestCase):
    tearDown = base.PostAttendanceTest.tearDown
    new_session = base.PostAttendanceTest.new_session
    fake_upload = base.PostAttendanceTest.fake_upload
    prepare_review = base.PostAttendanceTest.prepare_review
    open_window = base.PostAttendanceTest.open_window

    def setUp(self):
        base.PostAttendanceTest.setUp(self)
        self.root = m.User(full_name='Window Superadmin', email='window-root@example.com', department='Management',
                           password_hash='unused', is_superadmin=True)
        db.session.add(self.root); db.session.commit()
        self.superclient = self.app.test_client()
        with self.superclient.session_transaction() as state:
            state.update(user='Window Superadmin', user_id=self.root.id, user_email=self.root.email,
                         user_department='Management', csrf_token='test')
        self.endpoint = self.url+'/window'
        clock = patch('app.absence_window.datetime', FixedDateTime)
        clock.start(); self.addCleanup(clock.stop)

    def change(self, action='force_end', **overrides):
        version = absence_window.internal_state(self.record)['version']
        values = dict(csrf_token='test', action=action, confirmed='1', window_version=str(version))
        values.update(overrides)
        return self.superclient.post(self.endpoint, data=values)

    def test_permissions_confirmation_csrf_and_stale_requests(self):
        self.assertFalse(self.client.get(self.url).json['state']['can_manage_absence_window'])
        self.assertTrue(self.superclient.get(self.url).json['state']['can_manage_absence_window'])
        values = dict(csrf_token='test',action='force_end',confirmed='1',window_version='0')
        self.assertEqual(self.client.post(self.endpoint,data=values).status_code,403)
        self.assertEqual(self.change(confirmed='0').status_code,400)
        self.assertEqual(self.change(csrf_token='wrong').status_code,400)
        self.assertEqual(self.change(window_version='999').status_code,409)
        self.assertIsNone(absence_window.latest(self.record))
        self.assertEqual(self.change().status_code,200)
        self.assertEqual(self.change('reactivate',window_version='0').status_code,409)
        self.root.is_superadmin=False; db.session.commit()
        self.assertEqual(self.change('reactivate').status_code,403)

    def test_close_blocks_both_journeys_preserves_documents_and_is_session_scoped(self):
        original = self.client.get(self.public).json['window']
        self.assertEqual(original['state'],'open')
        data = dict(csrf_token='test',candidate_number='123',candidate_name='Candidate',language='en',
                    rescheduled_for='next_july_online',document=(io.BytesIO(b'pdf'),'original.pdf'))
        self.assertEqual(self.client.post(self.public,data=data).status_code,200)
        self.prepare_review()
        candidate = m.AbsenceCandidate.query.one()
        saved_document = candidate.document_id
        neighbour = self.new_session('Neighbour session', self.record.session_date); db.session.commit()
        result = self.change()
        self.assertEqual(result.status_code,200,result.json)
        state = result.json['state']
        self.assertEqual(state['window']['state'],'expired')
        self.assertTrue(state['review_allowed'])
        self.assertTrue(state['absence_window_control']['forced_closed'])
        self.assertEqual(state['absence_window_control']['actor'],'Window Superadmin')
        for audience in ['institution','external']:
            self.share.audience=audience; db.session.commit()
            public = self.client.get(self.public)
            self.assertEqual(public.json['window']['state'],'expired')
            self.assertNotIn('Window Superadmin',public.get_data(as_text=True))
            self.assertNotIn('forced_closed',public.get_data(as_text=True))
            self.assertEqual(self.client.post(self.public,data={'csrf_token':'test'}).status_code,403)
            page=self.client.get(f'/path-session-journey/{self.share.token}/{audience}')
            self.assertEqual(page.status_code,200)
            self.assertNotIn(b'Deadline ended manually',page.data)
            self.assertNotIn(b'Window Superadmin',page.data)
        self.assertEqual(db.session.get(m.AbsenceCandidate,candidate.id).document_id,saved_document)
        self.assertIsNotNone(db.session.get(m.AttendanceDocument,saved_document))
        self.trash.assert_not_called()
        from app.routes import journey_absence_upload_window
        self.assertEqual(journey_absence_upload_window(neighbour)['state'],'open')
        event = absence_window.latest(self.record)
        self.assertTrue(json.loads(event.payload)['forced_closed'])

    def test_reactivation_restores_original_deadline_without_extension(self):
        original = self.client.get(self.public).json['window']
        self.assertEqual(self.change().status_code,200)
        value=attendance.control(self.record)
        value.review_results_notified=True;value.no_documentation_received=True;db.session.commit()
        result=self.change('reactivate')
        self.assertEqual(result.status_code,200,result.json)
        state=result.json['state']
        self.assertEqual(state['window'],original)
        self.assertFalse(state['absence_window_control']['forced_closed'])
        self.assertFalse(value.review_results_notified)
        self.assertFalse(value.no_documentation_received)
        self.assertEqual(m.AttendanceEvent.query.filter_by(action=absence_window.ACTION).count(),2)
        self.assertEqual(self.change('reactivate').status_code,400)

    def test_reactivation_after_original_deadline_keeps_uploads_closed(self):
        original=self.client.get(self.public).json['window']['expires_at']
        self.assertEqual(self.change().status_code,200)
        from app.routes import journey_absence_upload_window
        after=datetime(2027,1,1,12,tzinfo=timezone.utc)
        with patch('app.routes.journey_absence_upload_window',side_effect=lambda record,now=None:journey_absence_upload_window(record,now=after)):
            result=self.change('reactivate')
            self.assertEqual(result.status_code,200,result.json)
            self.assertEqual(result.json['state']['window']['expires_at'],original)
            self.assertEqual(result.json['state']['window']['state'],'expired')
            self.assertFalse(result.json['state']['absence_window_control']['forced_closed'])
            self.assertEqual(self.change().status_code,400)
