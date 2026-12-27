"""Legacy workflows keep their notification progress when adding Results release."""
import json
import unittest
from sqlalchemy import text, inspect
from app import db, models as m
from app.schema_migrations import migrate_results_release
from tests import test_post_attendance as fixtures


class ResultsReleaseMigrationTest(unittest.TestCase):
    setUp=fixtures.PostAttendanceTest.setUp
    tearDown=fixtures.PostAttendanceTest.tearDown
    new_session=fixtures.PostAttendanceTest.new_session
    fake_upload=fixtures.PostAttendanceTest.fake_upload

    def test_legacy_upgrade_preserves_notifications_and_runs_only_once(self):
        db.session.execute(text('DROP TABLE results_communication'))
        db.session.execute(text('''CREATE TABLE results_communication (
            id INTEGER PRIMARY KEY, group_key VARCHAR(1000) NOT NULL UNIQUE,
            member_ids TEXT NOT NULL, signature TEXT NOT NULL,
            moderated_at TIMESTAMP, moderated_by VARCHAR(250),
            completed_at TIMESTAMP, completed_by VARCHAR(250),
            sent TEXT NOT NULL, revision INTEGER NOT NULL)'''))
        for ident, moderated, completed, sent in [
            (1,False,False,{}), (2,True,False,{}),
            (3,True,False,{'school':{'actor':'Admin','at':'2026-11-18T12:00:00+00:00'}}),
            (4,True,True,{'school':{'actor':'Admin','at':'2026-11-18T12:00:00+00:00'}})]:
            db.session.execute(text('''INSERT INTO results_communication
                (id,group_key,member_ids,signature,moderated_at,moderated_by,completed_at,completed_by,sent,revision)
                VALUES (:id,:key,'[]','signature',:moderated,'Manager',:completed,'Admin',:sent,1)'''),
                dict(id=ident,key=str(ident),moderated='2026-11-18 10:00:00' if moderated else None,
                     completed='2026-11-18 12:00:00' if completed else None,sent=json.dumps(sent)))
        db.session.commit()
        migrate_results_release()
        columns={column['name'] for column in inspect(db.engine).get_columns('results_communication')}
        self.assertTrue({'released_at','released_by'} <= columns)
        values={value.id:value for value in m.ResultsCommunication.query.all()}
        self.assertIsNone(values[1].released_at);self.assertIsNone(values[2].released_at)
        for ident in (3,4):
            self.assertIsNotNone(values[ident].released_at)
            self.assertTrue(json.loads(values[ident].sent));self.assertEqual(values[ident].revision,2)
        self.assertIsNotNone(values[4].completed_at)
        self.assertEqual(m.ResultsCommunicationEvent.query.filter_by(action='Results release preserved').count(),2)
        # A subsequent startup must not re-release an intentionally reopened workflow.
        values[3].released_at=None;values[3].released_by=None
        db.session.commit()
        migrate_results_release()
        self.assertIsNone(values[3].released_at)
        self.assertEqual(m.ResultsCommunicationEvent.query.count(),2)
