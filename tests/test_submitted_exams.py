import io
import unittest
import zipfile
from datetime import date
from unittest.mock import patch
from app import db, models as m
from app.submitted_exams import FOLDER
from tests import test_return_package as fixtures


class SubmittedExamsTest(unittest.TestCase):
    setUpBase=fixtures.ReturnPackageTest.setUpBase
    tearDown=fixtures.ReturnPackageTest.tearDown
    peer=fixtures.ReturnPackageTest.peer
    state=fixtures.ReturnPackageTest.state

    def setUp(self):
        fixtures.ReturnPackageTest.setUp(self)
        self.record.modules='Speaking,Reading and writing'
        db.session.commit()
        self.uploads=[]
        self.upload_patch=patch('app.submitted_exams.drive.upload',side_effect=self.upload)
        self.upload_patch.start();self.addCleanup(self.upload_patch.stop)
        self.trash=patch('app.submitted_exams.drive.trash').start()
        self.addCleanup(patch.stopall)

    def upload(self,file,folder,name):
        self.uploads.append((folder,name,file.filename))
        document=m.AttendanceDocument(file_id=f'file{len(self.uploads)}',folder_id=folder,filename=name+'.xlsx',mime_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        db.session.add(document)
        return document

    def workbook(self):
        out=io.BytesIO()
        with zipfile.ZipFile(out,'w') as workbook:
            workbook.writestr('[Content_Types].xml','<Types/>')
            workbook.writestr('xl/workbook.xml','<workbook/>')
        out.seek(0);return out

    def send(self,action='upload',module='Speaking',count='2',file=True,**fields):
        cards=self.state()['submitted_exams']['cards']
        card=next((card for card in cards if card['module']==module),cards[0])
        data=dict(csrf_token='test',action=action,module=module,count=count,revision=card['revision'],**fields)
        if action=='upload' and file:data['document']=(self.workbook(),'Original.xlsx')
        return self.client.post(f'/pre-session-control-tower/post/sessions/{self.record.id}/submitted-exams',data=data)

    def test_own_modules_supervisor_upload_name_and_completion(self):
        state=self.state()['submitted_exams']
        self.assertEqual([card['module'] for card in state['cards']],['Speaking','Reading and writing'])
        self.assertIn(self.person.full_name,state['supervisors'])
        self.assertFalse(state['completed'])
        first=self.send()
        self.assertEqual(first.status_code,200,first.json)
        self.assertEqual(self.uploads[0],(FOLDER,'Submitted exams - '+self.record.exam_session_name+' - 10-11-2026 - Speaking','submitted.xlsx'))
        self.assertFalse(first.json['submitted_exams']['completed'])
        second=self.send(module='Reading and writing',count='1')
        self.assertEqual(second.status_code,200,second.json)
        self.assertTrue(second.json['submitted_exams']['completed'])

    def test_replace_delete_trash_only_previous_file(self):
        self.assertEqual(self.send().status_code,200)
        self.assertEqual(self.send(count='3').status_code,200)
        self.trash.assert_called_once_with('file1')
        self.assertIsNone(db.session.get(m.AttendanceDocument,'file1'))
        result=self.send('delete',file=False,count='3')
        self.assertEqual(result.status_code,200,result.json)
        self.trash.assert_called_with('file2')
        self.assertIsNone(result.json['submitted_exams']['cards'][0]['file'])
        self.assertFalse(result.json['submitted_exams']['completed'])

    def test_invalid_counts_files_and_modules_do_not_upload(self):
        for value in ['0','-1','1.5','1e3','2147483648']:
            self.assertEqual(self.send(count=value).status_code,400)
        self.assertEqual(self.send(module='Not enabled').status_code,400)
        url=f'/pre-session-control-tower/post/sessions/{self.record.id}/submitted-exams'
        card=self.state()['submitted_exams']['cards'][0]
        for name in ['fake.xlsx','fake.xls','file.pdf']:
            response=self.client.post(url,data=dict(csrf_token='test',action='upload',module='Speaking',count='2',revision=card['revision'],document=(io.BytesIO(b'not excel'),name)))
            self.assertEqual(response.status_code,400,response.json)
        self.assertFalse(self.uploads)

    def test_count_autosave_upload_without_count_and_no_combined_replication(self):
        peer,other=self.peer(date(2026,11,11))
        result=self.send(count='')
        self.assertEqual(result.status_code,200,result.json)
        self.assertFalse(result.json['submitted_exams']['completed'])
        result=self.send('count',file=False,count='5')
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(result.json['submitted_exams']['cards'][0]['count'],5)
        self.assertEqual(m.ReturnSubmittedExam.query.filter_by(exam_session_id=peer.id).count(),0)
        self.assertEqual(len(result.json['submitted_exams']['cards']),2)

    def test_gate_permissions_csrf_and_stale_replacement(self):
        self.control.return_estimated_arrival_date=None;db.session.commit()
        # Submitted records are independent of the missing package receipt estimate.
        self.assertEqual(self.send().status_code,200)
        stale=self.state()['submitted_exams']['cards'][0]['revision']
        self.assertEqual(self.send('count',file=False,count='3').status_code,200)
        url=f'/pre-session-control-tower/post/sessions/{self.record.id}/submitted-exams'
        response=self.client.post(url,data=dict(csrf_token='test',action='delete',module='Speaking',count='3',revision=stale))
        self.assertEqual(response.status_code,409)
        self.trash.assert_not_called()
        with patch('app.return_package.local_today',return_value=self.record.session_date):
            self.assertFalse(self.state()['submitted_exams']['enabled'])
            self.assertEqual(self.send().status_code,403)
        self.assertTrue(self.state()['submitted_exams']['enabled'])
        with patch('app.routes.user_can_edit',return_value=False):
            self.assertEqual(self.send().status_code,403)
        self.assertEqual(self.client.post(url,data={'csrf_token':'wrong'}).status_code,403)

    def test_drive_error_keeps_previous_record_and_restores_file(self):
        self.assertEqual(self.send().status_code,200)
        self.trash.side_effect=[RuntimeError('Drive unavailable'),None]
        result=self.send('delete',file=False)
        self.assertEqual(result.status_code,500)
        self.assertEqual(m.ReturnSubmittedExam.query.filter_by(module='Speaking').one().document_id,'file1')
        self.assertEqual(self.trash.call_args_list[-1].args,('file1',False))

    def test_xls_multiple_files_and_failed_commit_recovery(self):
        url=f'/pre-session-control-tower/post/sessions/{self.record.id}/submitted-exams'
        revision=self.state()['submitted_exams']['cards'][0]['revision']
        result=self.client.post(url,data=dict(csrf_token='test',module='Speaking',action='upload',count='1',revision=revision,
            document=(io.BytesIO(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'+b'xls content'),'list.xls')))
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(self.uploads[0][-1],'submitted.xls')
        revision=self.state()['submitted_exams']['cards'][0]['revision']
        result=self.client.post(url,data=dict(csrf_token='test',module='Speaking',action='upload',count='1',revision=revision,
            document=[(self.workbook(),'one.xlsx'),(self.workbook(),'two.xlsx')]))
        self.assertEqual(result.status_code,400)
        self.trash.assert_not_called()
        with patch.object(db.session,'commit',side_effect=RuntimeError('DB unavailable')):
            result=self.send(count='4')
        self.assertEqual(result.status_code,500)
        self.assertEqual(self.trash.call_args_list[-1].args,('file1',False))
        saved=m.ReturnSubmittedExam.query.filter_by(module='Speaking').one()
        self.assertEqual(saved.document_id,'file1')
        self.assertEqual(saved.candidates,1)

    def test_deadline_skips_weekends_argentine_holidays_and_year_boundary(self):
        from app.submitted_exams import tracking
        cases=[(date(2026,11,6),'10/11/2026'),(date(2026,11,20),'24/11/2026'),
               (date(2026,12,4),'09/12/2026'),(date(2026,12,31),'04/01/2027')]
        from datetime import datetime, timedelta
        for exam,expected in cases:
            with self.subTest(exam=exam):
                self.record.session_date=exam
                due=datetime.strptime(expected,'%d/%m/%Y').date()
                before=tracking(self.record,today=exam,enabled=False)
                self.assertFalse(before['active'])
                on_due=tracking(self.record,today=due,enabled=True)
                self.assertTrue(on_due['active'])
                self.assertFalse(on_due['overdue'])
                self.assertEqual(on_due['deadline'],expected)
                self.assertTrue(on_due['due_at'].endswith('23:59:59.999999-03:00'))
                self.assertTrue(tracking(self.record,today=due+timedelta(days=1),enabled=True)['overdue'])

    def test_completed_records_remove_only_this_action_and_deletion_reopens_it(self):
        first=self.state()['submitted_action']
        self.assertTrue(first['active'])
        self.assertEqual(first['deadline'],'11/11/2026')
        self.assertTrue(first['overdue'])
        self.assertEqual(self.send().status_code,200)
        result=self.send(module='Reading and writing')
        self.assertEqual(result.status_code,200)
        self.assertFalse(result.json['submitted_exams']['action']['active'])
        self.assertFalse(self.state()['submitted_action']['active'])
        self.assertFalse(self.state()['action_due'])  # Receipt estimate is still in the future.
        result=self.send('delete',file=False)
        self.assertTrue(result.json['submitted_exams']['action']['active'])
        self.assertTrue(result.json['submitted_exams']['action']['overdue'])

    def test_action_stays_per_session_and_is_independent_of_receipt(self):
        from app.submitted_exams import tracking
        peer,other=self.peer(date(2026,11,13))
        other.return_estimated_arrival_date=self.control.return_estimated_arrival_date=date(2026,11,14)
        db.session.commit()
        own=tracking(self.record);combined=tracking(peer)
        self.assertEqual(own['deadline'],'11/11/2026')
        self.assertEqual(combined['deadline'],'16/11/2026')
        state=self.state()
        self.assertTrue(state['submitted_action']['active'])
        receipt=self.client.post(self.url,data=dict(csrf_token='test',revision=state['revision'],action='receive',received_location='Depot'))
        self.assertEqual(receipt.status_code,200,receipt.json)
        self.assertEqual(receipt.json['state']['gate'],'SEMI-UNBLOCKED')
        self.assertTrue(receipt.json['state']['submitted_action']['active'])

    def test_admin_my_actions_and_post_repeat_chip_for_each_pending_action(self):
        import html
        user=m.User(full_name='QA Admin',email='tasks@example.com',department='Admin',is_superadmin=True,is_active=True,password_hash='test')
        self.control.return_estimated_arrival_date=date(2026,11,12)
        db.session.add(user);db.session.commit()
        with self.client.session_transaction() as session:
            session.update(user='QA Admin',user_id=user.id,user_email=user.email,user_department='Admin')
        response=self.client.get('/my-actions?session_year=2026&actions_section=submitted_exams')
        self.assertEqual(response.status_code,200)
        rendered=html.unescape(response.get_data(as_text=True))
        self.assertIn("Complete session's submitted exam records",rendered)
        self.assertIn('open_return_package=',rendered)
        self.assertIn('Deadline 11/11/2026',rendered)
        post=self.client.get('/pre-session-control-tower?session_year=2026&view=post').get_data(as_text=True)
        row=post.split('data-post-row ',1)[1].split('</tr>',1)[0]
        departments=row.split('data-post-department>',1)[1].split('</td>',1)[0]
        self.assertEqual(departments.count('>ADMIN</span>'),3)
        self.assertIn('data-submitted-exams-due="1"',row)
        self.send();self.send(module='Reading and writing')
        response=self.client.get('/my-actions?session_year=2026&actions_section=submitted_exams')
        self.assertNotIn("Complete session's submitted exam records",html.unescape(response.get_data(as_text=True)))
        self.assertTrue(self.state()['action_due'])

    def test_saving_last_module_and_deleting_file_return_updated_package_gate(self):
        self.control.return_estimated_arrival_date=date(2026,11,12)
        self.control.return_received_date=date(2026,11,14)
        from datetime import datetime, timezone
        self.control.return_received_at=datetime.now(timezone.utc)
        self.control.return_received_location='Depot'
        db.session.commit()
        first=self.send()
        self.assertEqual(first.json['return_package']['gate'],'SEMI-UNBLOCKED')
        last=self.send(module='Reading and writing')
        self.assertEqual(last.json['return_package']['gate'],'UNBLOCKED')
        removed=self.send('delete',file=False)
        self.assertEqual(removed.json['return_package']['gate'],'SEMI-UNBLOCKED')
