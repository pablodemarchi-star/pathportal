import io
import unittest
from unittest.mock import patch
from app import db,models as m
from app.shipped_packages import FOLDER
from tests import test_digitalisation_process as fixtures


class ShippedPackagesTest(unittest.TestCase):
    setUpBase=fixtures.DigitalisationProcessTest.setUpBase
    tearDown=fixtures.DigitalisationProcessTest.tearDown
    complete_records=fixtures.DigitalisationProcessTest.complete_records
    state=fixtures.DigitalisationProcessTest.state
    peer=fixtures.DigitalisationProcessTest.peer
    review=fixtures.DigitalisationProcessTest.review
    column=fixtures.DigitalisationProcessTest.column
    item=fixtures.DigitalisationProcessTest.item
    send=fixtures.DigitalisationProcessTest.send
    advance=fixtures.DigitalisationProcessTest.advance
    upload=fixtures.DigitalisationProcessTest.upload
    ship=fixtures.DigitalisationProcessTest.ship

    def setUp(self):
        fixtures.DigitalisationProcessTest.setUp(self)
        self.files_url=f'/pre-session-control-tower/post/sessions/{self.record.id}/shipped-packages'
        self.uploader=patch('app.shipped_packages.drive.upload',side_effect=self.upload).start()
        self.trash=patch('app.shipped_packages.drive.trash').start()

    def files(self,key='rw',action='upload',**fields):
        data=dict(csrf_token='test',group=key,action=action,revision=self.column(key)['addition']['revision'])
        if action=='upload':data['documents']=[(io.BytesIO(b'file'),'photo.png')]
        data.update(fields)
        return self.client.post(self.files_url,data=data,content_type='multipart/form-data')

    def add(self,key='rw'):
        return self.send('add_to_bundle',key=key,revision=self.column(key)['addition']['revision'])

    def test_upload_gate_names_deletion_reopen_and_shipped_snapshot(self):
        self.assertEqual(self.files().status_code,403)
        self.advance('rw')
        self.assertFalse(self.column()['addition']['can_add'])
        self.assertEqual(self.add().status_code,403)
        response=self.files();self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(self.uploads[-1][1],FOLDER)
        self.assertEqual(self.uploads[-1][2],f'Submitted Reading and writing - {self.record.exam_session_name} - {self.record.session_date:%d-%m-%Y}')
        self.assertTrue(self.column()['addition']['can_add'])
        self.assertEqual(self.files().status_code,200)
        self.assertIn('Reading and writing 2 -',self.uploads[-1][2])
        self.assertEqual(self.add().status_code,200)
        first,second=self.column()['addition']['files']
        self.assertEqual(self.files(action='delete',file_id=first['id'],confirmed='1').status_code,200)
        self.assertTrue(self.column()['addition']['added'])
        self.assertEqual(self.files(action='delete',file_id=second['id'],confirmed='1').status_code,200)
        self.assertFalse(self.column()['addition']['added'])
        self.assertFalse(self.column()['addition']['can_add'])
        self.assertEqual(self.trash.call_count,2)
        self.assertEqual(self.files().status_code,200)
        self.assertIn('Reading and writing 3 -',self.uploads[-1][2])
        self.assertEqual(self.add().status_code,200)
        self.send('reopen',step=7,password='EditOK')
        self.assertEqual(len(self.column()['addition']['files']),1)
        self.assertFalse(self.column()['addition']['added'])
        self.send(step=7);self.add()
        self.advance('ls');self.assertEqual(self.files('ls').status_code,200);self.add('ls')
        self.assertEqual(self.ship().status_code,200)
        self.assertEqual(self.files().status_code,403)
        file=self.column()['addition']['files'][0]
        self.assertEqual(self.files(action='delete',file_id=file['id'],confirmed='1').status_code,403)
        row=m.DigitalisationProcessRow.query.filter_by(module_group='rw').one()
        import json
        snapshot=json.loads(row.snapshot)
        self.assertEqual(snapshot['shipped_packages'][0]['name'],file['name'])
        self.assertIn('/preview',snapshot['shipped_packages'][0]['preview'])

    def test_legacy_confirmation_requires_files_and_new_confirmation(self):
        self.advance('rw')
        signature=self.column()['addition']['signature']
        db.session.add(m.DigitalisationAddition(exam_session_id=self.record.id,module_group='rw',bundle_id=self.bundle_id,signature=signature));db.session.commit()
        self.assertFalse(self.column()['addition']['added'])
        self.assertEqual(self.files().status_code,200)
        self.assertFalse(self.column()['addition']['added'])
        self.assertEqual(self.add().status_code,200)
        self.assertTrue(self.column()['addition']['added'])

    def test_security_conflicts_and_drive_failure_leave_confirmation_unchanged(self):
        self.advance('rw')
        self.assertEqual(self.files(csrf_token='bad').status_code,403)
        with patch('app.routes.user_can_edit',return_value=False):self.assertEqual(self.files().status_code,403)
        self.assertEqual(self.files(revision='stale').status_code,409)
        self.assertEqual(self.files().status_code,200);self.add()
        file=self.column()['addition']['files'][0]
        with patch('app.shipped_packages.drive.trash',side_effect=RuntimeError('Drive unavailable')):
            self.assertEqual(self.files(action='delete',file_id=file['id'],confirmed='1').status_code,500)
        self.assertTrue(self.column()['addition']['added'])
        self.assertEqual(len(self.column()['addition']['files']),1)

    def test_upload_rollback_trashes_new_files_and_retains_no_rows(self):
        self.advance('rw')
        with patch.object(db.session,'commit',side_effect=RuntimeError('Database unavailable')):
            response=self.files()
        self.assertEqual(response.status_code,500)
        self.assertEqual(m.ReturnPackageFile.query.count(),0)
        self.assertFalse(self.column()['addition']['can_add'])
        self.trash.assert_called_with(self.uploads[-1][0])
