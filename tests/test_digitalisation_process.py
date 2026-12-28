import io
import json
import unittest
import zipfile
from datetime import date
from unittest.mock import patch
from app import db, models as m
from tests import test_package_review as fixtures


class DigitalisationProcessTest(unittest.TestCase):
    setUpBase=fixtures.PackageReviewTest.setUpBase
    tearDown=fixtures.PackageReviewTest.tearDown
    complete_records=fixtures.PackageReviewTest.complete_records
    state=fixtures.PackageReviewTest.state
    peer=fixtures.PackageReviewTest.peer
    review=fixtures.PackageReviewTest.review
    column=fixtures.PackageReviewTest.column
    item=fixtures.PackageReviewTest.item
    send=fixtures.PackageReviewTest.send
    advance=fixtures.PackageReviewTest.advance

    def setUp(self):
        fixtures.PackageReviewTest.setUp(self)
        self.bundles='/pre-session-control-tower/post/digitalisation-bundling'
        self.process='/pre-session-control-tower/post/digitalisation-process'
        response=self.client.post(self.bundles,data=dict(year='2026',action='create',csrf_token='test',session_ids=[str(self.record.id)],shipment_date='15/11/2026'))
        self.assertEqual(response.status_code,200,response.json)
        self.bundle_id=response.json['state']['bundles'][0]['id']
        bundle=db.session.get(m.DigitalisationBundle,self.bundle_id)
        bundle.shipment_address='Correction company, Main street 123'
        bundle.exam_set_number='W1026';bundle.marking_criteria_l='https://drive.google.com/drive/folders/listening';bundle.marking_criteria_rw='https://drive.google.com/drive/folders/reading'
        self.record.digitalised_exams_url='https://drive.google.com/drive/folders/digitalised';db.session.commit()
        self.uploads=[]
        uploader=patch('app.digitalisation_process.drive.upload',side_effect=self.upload);uploader.start();self.addCleanup(uploader.stop)
        self.trash=patch('app.digitalisation_process.drive.trash').start();self.addCleanup(patch.stopall)

    def upload(self,file,folder,name):
        ident='process-file-'+str(len(self.uploads)+1)
        self.uploads.append((ident,folder,name))
        document=m.AttendanceDocument(file_id=ident,folder_id=folder,filename=name+'.xlsx',mime_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        db.session.add(document);return document

    def add(self,key):
        # Existing workflow tests use complete package evidence before confirming a module.
        if self.column(key)['checked']==7 and not self.column(key)['addition']['files']:
            document=m.AttendanceDocument(file_id='package-evidence-'+key,folder_id='15FrVypkDavpXHu8P9GcCpe6NDD3D1eJt',filename='Submitted '+key+'.jpg',mime_type='image/jpeg')
            db.session.add(m.ReturnPackageFile(id='evidence-'+key,exam_session_id=self.record.id,module_group=key,number=1,document=document));db.session.commit()
        return self.send('add_to_bundle',key=key,revision=self.column(key)['addition']['revision'])

    def prepare(self):
        self.advance('rw');self.advance('ls')
        self.assertEqual(self.add('rw').status_code,200)
        self.assertEqual(self.add('ls').status_code,200)

    def ship(self):
        view=self.client.get(self.bundles,query_string={'year':2026}).json['state']['bundles'][0]
        return self.client.post(self.bundles,data=dict(year='2026',csrf_token='test',action='ship',bundle_id=self.bundle_id,confirmed='1',revisions=json.dumps({str(self.bundle_id):view['revision']})))

    def process_state(self,client=None,url=None):
        response=(client or self.client).get(url or self.process+'/data?year=2026')
        self.assertEqual(response.status_code,200,response.get_data(as_text=True));return response.json['state']

    def row(self,index=0,client=None,url=None):return self.process_state(client,url)['bundles'][0]['rows'][index]

    def workbook(self):
        out=io.BytesIO()
        with zipfile.ZipFile(out,'w') as book:book.writestr('[Content_Types].xml','<Types/>');book.writestr('xl/workbook.xml','<workbook/>')
        out.seek(0);return out

    def action(self,action,index=0,client=None,url=None,**fields):
        row=self.row(index,client,url)
        if action in {'complete','complete_in_sinapsis'} and row['marking'] and row['results'] and row['marking_status']!='Completed':
            changed=self.action('marking_status',index,client,url,marking_status='Completed')
            self.assertEqual(changed.status_code,200,changed.json);row=changed.json['row']
        data=dict(action=action,csrf_token='test',revision=row['revision']);data.update(fields)
        endpoint=(url.rsplit('/data',1)[0] if url else self.process)+'/rows/'+row['id']
        return (client or self.client).post(endpoint,data=data)

    def public(self):
        response=self.client.post(self.process+'/share',data={'csrf_token':'test','action':'generate','year':'2026'})
        self.assertEqual(response.status_code,200)
        link=response.json['state']['share']['url']
        from urllib.parse import urlsplit
        path=urlsplit(link).path
        client=self.client.application.test_client();page=client.get(path)
        self.assertEqual(page.status_code,200)
        self.assertIn('data-dpp-language',page.get_data(as_text=True))
        self.assertIn('js/digitalisation_process_i18n.js',page.get_data(as_text=True))
        with client.session_transaction() as session:session['csrf_token']='test'
        return client,path+'/data'

    def archive_url(self,row,public_url=None):
        return (public_url.rsplit('/data',1)[0] if public_url else self.process)+'/rows/'+row['id']+'/marking-records.zip'

    def test_marking_zip_contains_only_this_rows_records_and_no_extra_help(self):
        self.prepare();self.ship()
        self.action('upload',kind='marking',documents=[(self.workbook(),'first.xlsx'),(self.workbook(),'second.xlsx')])
        self.action('upload',kind='results',documents=(self.workbook(),'results.xlsx'))
        self.action('upload',index=1,kind='marking',documents=(self.workbook(),'other-module.xlsx'))
        row=self.row();stored=db.session.get(m.DigitalisationProcessRow,row['id'])
        stored.extra_help=json.dumps([dict(id='extra-only',module='RW',candidate_number='001',reviewed=False,url='https://drive.google.com/file/d/extra-only/view')]);db.session.commit()
        documents=[item.document_id for item in m.DigitalisationProcessFile.query.filter_by(row_id=row['id'],kind='marking').order_by(m.DigitalisationProcessFile.id)]
        for item in m.DigitalisationProcessFile.query.filter_by(row_id=row['id'],kind='marking'):item.document.filename='Records.xlsx'
        db.session.commit();row=self.row();events=m.DigitalisationProcessEvent.query.count()
        def copy(document,target):target.write(('excel:'+document.file_id).encode())
        with patch('app.digitalisation_process.download_document_to',side_effect=copy) as download:
            response=self.client.get(self.archive_url(row));self.assertEqual(response.status_code,200);self.assertEqual(response.mimetype,'application/zip')
            self.assertIn('attachment;',response.headers['Content-Disposition']);self.assertIn('Marking',response.headers['Content-Disposition']);self.assertEqual(response.headers['Cache-Control'],'private, no-store')
            with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
                self.assertEqual(archive.namelist(),['Records.xlsx','Records (2).xlsx'])
                self.assertEqual([archive.read(name) for name in archive.namelist()],[('excel:'+ident).encode() for ident in documents])
            response.close();self.assertEqual([call.args[0].file_id for call in download.call_args_list],documents)
        self.assertEqual(self.row()['revision'],row['revision']);self.assertEqual(m.DigitalisationProcessEvent.query.count(),events)

    def test_zip_external_access_requires_active_token_and_a_shipped_visible_bundle(self):
        self.prepare();self.ship();self.action('upload',kind='marking',documents=(self.workbook(),'file.xlsx'))
        row=self.row();public,url=self.public();archive_url=self.archive_url(row,url)
        stored=db.session.get(m.DigitalisationProcessRow,row['id']);stored.status='Completed in Sinapsis';stored.external_open=False;db.session.commit()
        with patch('app.digitalisation_process.download_document_to',side_effect=lambda document,target:target.write(b'excel')) as download:
            response=public.get(archive_url);self.assertEqual(response.status_code,200);response.close()
            self.client.post(self.process+'/share',data=dict(csrf_token='test',action='regenerate',year='2026'))
            self.assertEqual(public.get(archive_url).status_code,404)
            token=db.session.get(m.DigitalisationProcessShare,1).token;new_url=f'/digitalisation-process/shared/{token}/rows/{row["id"]}/marking-records.zip'
            response=public.get(new_url);self.assertEqual(response.status_code,200);response.close()
            self.client.post(self.process+'/share',data=dict(csrf_token='test',action='revoke'))
            self.assertEqual(public.get(new_url).status_code,404)
            self.assertEqual(download.call_count,2)
            bundle=db.session.get(m.DigitalisationBundle,self.bundle_id);bundle.deleted=True;db.session.commit()
            self.assertEqual(self.client.get(self.archive_url(row)).status_code,404)
            bundle.deleted=False;bundle.shipped_at=None;db.session.commit()
            self.assertEqual(self.client.get(self.archive_url(row)).status_code,404);self.assertEqual(download.call_count,2)

    def test_zip_empty_rows_and_unauthorized_requests_never_fetch_drive(self):
        self.prepare();self.ship();row=self.row();endpoint=self.archive_url(row)
        with patch('app.digitalisation_process.download_document_to') as download:
            response=self.client.get(endpoint);self.assertEqual(response.status_code,400);self.assertIn('no Marking records',response.json['error'])
            anonymous=self.client.application.test_client();self.assertEqual(anonymous.get(endpoint).status_code,302)
            with patch('app.routes.require_menu_view',side_effect=lambda menu:__import__('flask').abort(403)):
                self.assertEqual(self.client.get(endpoint).status_code,403)
            self.assertEqual(self.client.get(self.process+'/rows/unknown/marking-records.zip').status_code,404)
            download.assert_not_called()

    def test_zip_failure_is_atomic_and_closes_temporary_file(self):
        import tempfile
        from app.google_drive import DriveStorageError
        self.prepare();self.ship();self.action('upload',kind='marking',documents=[(self.workbook(),'a.xlsx'),(self.workbook(),'b.xlsx')]);row=self.row()
        temporary=tempfile.TemporaryFile(mode='w+b');calls=[]
        def copy(document,target):
            calls.append(document.file_id);target.write(b'some bytes')
            if len(calls)==2:raise DriveStorageError('Drive offline')
        with patch('app.digitalisation_process.tempfile.TemporaryFile',return_value=temporary),patch('app.digitalisation_process.download_document_to',side_effect=copy):
            response=self.client.get(self.archive_url(row));self.assertEqual(response.status_code,503);self.assertEqual(response.mimetype,'application/json');self.assertIn('No ZIP was downloaded',response.json['error'])
        self.assertTrue(temporary.closed);self.assertEqual(self.row()['revision'],row['revision']);self.assertEqual(len(self.row()['marking']),2)

    def test_zip_member_names_are_safe_unique_and_preserve_excel_extensions(self):
        from app.digitalisation_process import archive_filename
        self.assertEqual(archive_filename('../Folder/Record.xlsx','fallback.xlsx'),'_Folder_Record.xlsx')
        self.assertEqual(archive_filename('folder\\Record.xls','fallback.xlsx'),'folder_Record.xls')
        self.assertEqual(archive_filename('á record.xlsx','fallback.xlsx'),'á record.xlsx')
        self.assertEqual(archive_filename('..','fallback.xlsx'),'fallback.xlsx')
        self.assertEqual(archive_filename('CON.xlsx','fallback.xlsx'),'_CON.xlsx')
        name=archive_filename('á'*300+'.xlsx','fallback.xlsx');self.assertTrue(name.endswith('.xlsx'));self.assertLess(len(name.encode()),210)

    def test_drive_copy_streams_chunks_and_rejects_incomplete_or_empty_files(self):
        from app.google_drive import download_document_to,DriveStorageError
        from tests.test_google_drive import FakeResponse
        from types import SimpleNamespace
        document=SimpleNamespace(file_id='authorized-record-id')
        data=b'xlsx'*40000;target=io.BytesIO()
        with patch('app.google_drive.access_token',return_value='test'),patch('app.google_drive.urlopen',return_value=FakeResponse(data,headers={'Content-Length':str(len(data))})) as download:
            download_document_to(document,target)
        self.assertEqual(target.getvalue(),data);request=download.call_args.args[0];self.assertIn('authorized-record-id?alt=media&supportsAllDrives=true',request.full_url)
        for content,headers in [(b'incomplete',{'Content-Length':'1000'}),(b'',{})]:
            with patch('app.google_drive.access_token',return_value='test'),patch('app.google_drive.urlopen',return_value=FakeResponse(content,headers=headers)):
                with self.assertRaises(DriveStorageError):download_document_to(document,io.BytesIO())

    def test_added_requires_seven_points_and_all_columns_for_completion(self):
        self.assertEqual(self.add('rw').status_code,403)
        self.advance('rw')
        self.assertFalse(self.column()['addition']['can_add'])
        self.assertEqual(self.add('rw').status_code,200)
        self.assertTrue(self.column()['addition']['added'])
        self.assertFalse(self.review()['completed'])
        self.advance('ls');self.add('ls')
        self.assertTrue(self.review()['completed'])
        self.assertEqual(self.send('reopen',step=5,password='EditOK').status_code,200)
        self.assertFalse(self.column()['addition']['added'])
        self.assertFalse(self.review()['completed'])
        for step in range(5,8):self.send(step=step)
        self.assertFalse(self.column()['addition']['added'])
        self.add('rw');self.assertTrue(self.review()['completed'])

    def test_no_assignment_and_move_clear_additions_for_both_columns(self):
        self.prepare()
        view=self.client.get(self.bundles,query_string={'year':2026}).json['state']['bundles'][0]
        removed=self.client.post(self.bundles,data=dict(year='2026',action='remove',csrf_token='test',bundle_id=self.bundle_id,session_ids=[str(self.record.id)],revisions=json.dumps({str(self.bundle_id):view['revision']})))
        self.assertEqual(removed.status_code,200,removed.json)
        self.assertFalse(self.column()['addition']['bundle_id'])
        self.assertEqual(self.add('rw').status_code,403)
        self.assertEqual(m.DigitalisationAddition.query.filter_by(exam_session_id=self.record.id).count(),0)
        response=self.client.post(self.bundles,data=dict(year='2026',action='create',csrf_token='test',session_ids=[str(self.record.id)],shipment_date='15/11/2026'))
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(self.column()['addition']['bundle_code'],'D2-26')
        self.assertFalse(self.column()['addition']['added'])
        self.assertFalse(self.column('ls')['addition']['added'])

    def test_shipped_requires_all_sections_and_date_then_locks_assignments(self):
        self.assertEqual(self.ship().status_code,400)
        self.prepare()
        with patch('app.return_package.local_today',return_value=date(2026,11,14)):
            self.assertEqual(self.ship().status_code,400)
        shipped=self.ship();self.assertEqual(shipped.status_code,200,shipped.json)
        self.assertTrue(shipped.json['state']['bundles'][0]['shipped'])
        self.assertFalse(shipped.json['state']['sessions'][0]['can_assign'])
        view=shipped.json['state']['bundles'][0]
        for action in ['date','address','delete','remove']:
            response=self.client.post(self.bundles,data=dict(year='2026',action=action,csrf_token='test',bundle_id=self.bundle_id,session_ids=[str(self.record.id)],shipment_date='20/11/2026',confirmed='1',revisions=json.dumps({str(self.bundle_id):view['revision']})))
            self.assertEqual(response.status_code,400)
        self.assertEqual(self.send('reopen',password='EditOK').status_code,200)
        self.assertFalse(self.column()['addition']['added'])
        rows=self.process_state()['bundles'][0]['rows']
        self.assertEqual(len(rows),2)
        ls=next(row for row in rows if row['module']=='Listening and speaking')
        self.assertEqual(len(ls['submitted']),2)
        self.assertEqual(ls['folder'],self.record.digitalised_exams_url)

    def test_external_link_only_exposes_shipped_data_and_revocation_rotation_work(self):
        public,url=self.public()
        self.assertEqual(self.process_state(public,url)['bundles'],[])
        self.prepare();self.ship()
        state=self.process_state(public,url)
        self.assertEqual(len(state['bundles']),1)
        self.assertNotIn('share',state)
        self.assertNotIn('can_reopen',state['bundles'][0]['rows'][0])
        response=self.client.post(self.process+'/share',data={'csrf_token':'test','action':'regenerate','year':'2026'})
        self.assertEqual(response.status_code,200)
        self.assertEqual(public.get(url).status_code,404)
        token=db.session.get(m.DigitalisationProcessShare,1).token
        next_url='/digitalisation-process/shared/'+token+'/data'
        self.assertEqual(public.get(next_url).status_code,200)
        self.client.post(self.process+'/share',data={'csrf_token':'test','action':'revoke'})
        self.assertEqual(public.get(next_url).status_code,404)

    def test_uploads_completion_locked_rows_and_internal_only_reopening(self):
        from app.digitalisation_process import FOLDERS
        self.prepare();self.ship();public,url=self.public()
        self.assertEqual(self.action('complete_in_sinapsis',client=public,url=url).status_code,400)
        result=self.action('upload',client=public,url=url,kind='marking',documents=[(self.workbook(),'first.xlsx'),(self.workbook(),'second.xlsx')])
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(len(result.json['row']['marking']),2)
        self.assertEqual({item[1] for item in self.uploads},{FOLDERS['marking']})
        self.action('upload',client=public,url=url,kind='results',documents=(self.workbook(),'results.xlsx'))
        completed=self.action('complete_in_sinapsis',client=public,url=url)
        self.assertEqual(completed.status_code,200,completed.json)
        self.assertEqual(completed.json['row']['status'],'Completed in Sinapsis')
        self.assertFalse(completed.json['row']['can_edit'])
        self.assertEqual(self.action('upload',client=public,url=url,kind='marking',documents=(self.workbook(),'extra.xlsx')).status_code,403)
        self.assertEqual(self.action('reopen',client=public,url=url,external_open='1').status_code,403)
        reopened=self.action('reopen',external_open='0');self.assertEqual(reopened.status_code,200,reopened.json)
        self.assertTrue(reopened.json['row']['can_edit'])
        self.assertEqual(self.row(client=public,url=url)['status'],'Pending')
        self.assertFalse(self.row(client=public,url=url)['can_edit'])
        self.assertEqual(self.action('reopen',external_open='1').status_code,200)
        self.assertEqual(self.row(client=public,url=url)['status'],'Pending')
        self.assertTrue(self.row(client=public,url=url)['can_edit'])
        self.action('complete_in_sinapsis');self.assertFalse(self.row(client=public,url=url)['can_edit'])

    def test_replace_delete_trash_validation_stale_revision_and_csrf(self):
        self.prepare();self.ship()
        self.action('upload',kind='marking',documents=(self.workbook(),'old.xlsx'))
        row=self.row();file=row['marking'][0]
        self.assertEqual(self.action('replace',kind='marking',file_id=file['id'],confirmed='1',documents=(io.BytesIO(b'not excel'),'bad.pdf')).status_code,400)
        self.trash.assert_not_called()
        replaced=self.action('replace',kind='marking',file_id=file['id'],confirmed='1',documents=(self.workbook(),'new.xlsx'))
        self.assertEqual(replaced.status_code,200,replaced.json)
        self.trash.assert_called_with('process-file-1')
        file=replaced.json['row']['marking'][0]
        self.assertEqual(self.action('delete',kind='marking',file_id=file['id'],confirmed='1',revision=row['revision']).status_code,409)
        removed=self.action('delete',kind='marking',file_id=file['id'],confirmed='1')
        self.assertEqual(removed.status_code,200,removed.json)
        self.assertEqual(removed.json['row']['marking'],[])
        self.trash.assert_called_with('process-file-2')
        self.assertEqual(self.action('complete_in_sinapsis',csrf_token='wrong').status_code,403)
        self.assertEqual(self.action('delete',index=1,kind='marking',file_id=file['id'],confirmed='1').status_code,400)

    def test_failed_trash_preserves_previous_file_and_history(self):
        self.prepare();self.ship();self.action('upload',kind='marking',documents=(self.workbook(),'file.xlsx'))
        file=self.row()['marking'][0]
        self.trash.side_effect=[RuntimeError('Drive unavailable'),None]
        result=self.action('delete',kind='marking',file_id=file['id'],confirmed='1')
        self.assertEqual(result.status_code,500)
        self.assertEqual(self.row()['marking'][0]['id'],file['id'])
        self.assertEqual(self.trash.call_args_list[-1].args,('process-file-1',False))

    def test_completed_bundles_remain_visible_externally_and_upload_retry_is_idempotent(self):
        self.prepare();self.ship();public,url=self.public()
        key='7ebfc888-0906-46dc-822a-5a69453c7a71'
        first=self.action('upload',client=public,url=url,kind='marking',documents=(self.workbook(),'marking.xlsx'),request_key=key)
        self.assertEqual(first.status_code,200,first.json)
        retry=self.action('upload',client=public,url=url,kind='marking',documents=(self.workbook(),'marking.xlsx'),request_key=key)
        self.assertEqual(retry.status_code,200)
        self.assertEqual(len(retry.json['row']['marking']),1)
        self.assertEqual(len(self.uploads),1)
        self.action('upload',client=public,url=url,kind='results',documents=(self.workbook(),'results.xlsx'))
        self.action('complete_in_sinapsis',client=public,url=url)
        for kind in ['marking','results']:self.action('upload',index=1,client=public,url=url,kind=kind,documents=(self.workbook(),kind+'.xlsx'))
        self.action('complete_in_sinapsis',index=1,client=public,url=url)
        completed=self.process_state(public,url)['bundles'][0]
        self.assertEqual(completed['status'],'Completed')
        self.assertTrue(all(not row['can_edit'] for row in completed['rows']))
        self.assertEqual(self.action('reopen',external_open='0').status_code,200)
        self.assertEqual(self.process_state()['bundles'][0]['status'],'In progress')
        self.assertEqual(self.process_state(public,url)['bundles'][0]['status'],'In progress')

    def test_post_controls_bundle_priority_then_unassigned_attendance_and_arrival(self):
        import re
        self.attendance.verified=False
        rows=[]
        for name,day,arrival in [('Pending recent',26,None),('Complete later',25,date(2026,12,5)),('Complete earlier',24,date(2026,12,1)),('Complete no date',23,None)]:
            record=m.ExamSession(exam_session_name=name,category='Path School',status='Pending',session_date=date(2026,11,day),shifts='Morning',modules='Speaking',format='Onsite')
            db.session.add(record);db.session.flush();rows.append(record)
            db.session.add(m.ExamSessionSinapsisControl(exam_session_id=record.id,status='Not reviewed',return_estimated_arrival_date=arrival))
            if name.startswith('Complete'):db.session.add(m.PostAttendance(exam_session_id=record.id,submission_status='completed',verified=True))
        db.session.commit()
        with patch('app.post_attendance.local_today',return_value=date(2026,11,29)):
            response=self.client.get('/pre-session-control-tower?view=post&session_year=2026')
        self.assertEqual(response.status_code,200)
        ids=[int(value) for value in re.findall(r'<tr data-post-row [^>]*data-session-id="(\d+)"',response.get_data(as_text=True))]
        self.assertEqual(ids,[self.record.id,rows[0].id,rows[2].id,rows[1].id,rows[3].id])

    def test_address_is_required_for_shipped_autosaves_and_locks_after_shipping(self):
        self.prepare()
        def address(value):
            view=self.client.get(self.bundles,query_string={'year':2026}).json['state']['bundles'][0]
            return self.client.post(self.bundles,data=dict(year='2026',action='address',csrf_token='test',bundle_id=self.bundle_id,shipment_address=value,revisions=json.dumps({str(self.bundle_id):view['revision']})))
        cleared=address('   ')
        self.assertEqual(cleared.status_code,200,cleared.json)
        self.assertEqual(cleared.json['state']['bundles'][0]['shipment_address'],'')
        self.assertFalse(cleared.json['state']['bundles'][0]['can_ship'])
        self.assertEqual(self.ship().status_code,400)
        self.assertEqual(address('x'*2001).status_code,400)
        configured=address('  Correction company\nMain street 123, Buenos Aires 1000  ')
        self.assertEqual(configured.status_code,200,configured.json)
        bundle=configured.json['state']['bundles'][0]
        self.assertEqual(bundle['shipment_address'],'Correction company\nMain street 123, Buenos Aires 1000')
        self.assertTrue(bundle['can_ship'])
        self.assertTrue(self.review()['completed'])
        self.assertEqual(self.ship().status_code,200)
        self.assertEqual(address('Other address').status_code,400)
        self.assertEqual(db.session.get(m.DigitalisationBundle,self.bundle_id).shipment_address,bundle['shipment_address'])

    def test_logistics_with_view_only_can_ship_ready_bundle(self):
        self.prepare()
        with patch('app.routes.current_action_department',return_value='LOGISTICS'),patch('app.routes.user_can_edit',return_value=False):
            response=self.ship()
            self.assertEqual(response.status_code,200,response.json)
            self.assertTrue(response.json['state']['bundles'][0]['shipped'])
            self.assertFalse(response.json['state']['can_edit'])

    def complete_supervisor_materials(self):
        from app.supervisor_material_return import ITEMS
        endpoint=f'/pre-session-control-tower/post/sessions/{self.record.id}/return-package'
        current=self.client.get(endpoint).json['state']['supervisor_materials']
        if not current['applicable']:return
        for item in ITEMS:
            response=self.client.post(endpoint,data=dict(action='supervisor_material',item=item,value='received',
                csrf_token='test',materials_revision=current['revision']))
            self.assertEqual(response.status_code,200,response.json)
            current=response.json['state']['supervisor_materials']

    def test_return_package_completed_only_when_all_columns_added_and_reopen_resets(self):
        from app.return_package import presentation
        self.assertEqual(presentation(self.record)['progress'],'In progress')
        self.prepare()
        self.complete_supervisor_materials()
        self.assertEqual(presentation(self.record)['progress'],'Completed')
        self.assertEqual(presentation(self.record)['completed_sections'],4)
        result=self.send('reopen',step=7,password='EditOK')
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(result.json['return_package']['progress'],'In progress')

    def test_review_action_deadline_tracks_bundle_completion_and_reopening(self):
        from app.return_package import presentation
        from datetime import datetime,timezone
        task=presentation(self.record,today=date(2026,11,15))['review_action']
        self.assertTrue(task['active'])
        self.assertFalse(task['overdue'])
        self.assertEqual(task['deadline'],'15/11/2026')
        self.assertTrue(presentation(self.record,today=date(2026,11,16))['review_action']['overdue'])
        bundle=db.session.get(m.DigitalisationBundle,self.bundle_id)
        bundle.shipment_date=date(2026,11,17);db.session.commit()
        self.assertFalse(presentation(self.record,today=date(2026,11,16))['review_action']['overdue'])
        self.prepare()
        for addition in m.DigitalisationAddition.query.all():addition.added_at=datetime(2026,11,17,18,tzinfo=timezone.utc)
        db.session.commit()
        task=presentation(self.record,today=date(2026,11,18))['review_action']
        self.assertFalse(task['active'])
        self.assertEqual(task['deadline_status'],'met')
        self.assertEqual(task['deadline'],'17/11/2026')
        self.send('reopen',step=7,password='EditOK')
        self.assertTrue(presentation(self.record,today=date(2026,11,18))['review_action']['overdue'])
        with patch('app.routes.pre_session_control_tower_today',return_value=date(2026,11,18)),patch('app.routes.current_action_department',return_value='LOGISTICS'):
            response=self.client.get('/my-actions?session_year=2026&actions_section=package_review')
            self.assertEqual(response.status_code,200)
            html=response.get_data(as_text=True)
            self.assertIn('Review, sort and prepare return packages for digitalisation',html)
            self.assertEqual(html.count('data-my-action-section="package_review"'),1)
            self.assertIn('>Overdue</span>',html)
        m.DigitalisationBundleSession.query.delete();db.session.commit()
        self.assertEqual(presentation(self.record)['review_action']['deadline'],'')

    def test_all_three_section_deadlines_remain_visible_after_completion(self):
        from datetime import datetime,timezone,time,timedelta
        from app.return_package import presentation
        self.prepare()
        for item in m.ReturnSubmittedExam.query.filter_by(exam_session_id=self.record.id):item.updated_at=datetime(2026,11,11,18,tzinfo=timezone.utc)
        self.control.return_received_at=datetime.combine(self.control.return_estimated_arrival_date,time(18),tzinfo=timezone.utc)
        db.session.commit()
        self.complete_supervisor_materials()
        state=presentation(self.record)
        self.assertEqual(state['progress'],'Completed')
        self.assertEqual(state['submitted_action']['deadline_status'],'met')
        self.assertEqual(state['receipt_deadline']['deadline_status'],'met')
        response=self.client.get('/pre-session-control-tower?view=post&session_year=2026')
        self.assertEqual(response.status_code,200)
        html=response.get_data(as_text=True)
        for section in ['submitted','receipt','review']:
            self.assertIn('data-rp-'+section+'-deadline>',html)
        self.control.return_received_at=datetime.combine(self.control.return_estimated_arrival_date+timedelta(days=1),time(3),tzinfo=timezone.utc)
        db.session.commit()
        self.assertEqual(presentation(self.record)['receipt_deadline']['deadline_status'],'missed')

    def test_bundling_highlight_requires_all_modules_and_clears_on_reopen(self):
        def member():
            state=self.client.get(self.bundles+'?year=2026').json['state']
            return state['bundles'][0]['sessions'][0]
        self.assertFalse(member()['added_to_bundle'])
        self.advance('rw');self.add('rw')
        self.assertFalse(member()['added_to_bundle'])
        self.advance('ls');self.add('ls')
        self.assertTrue(member()['added_to_bundle'])
        self.send('reopen',step=7,password='EditOK')
        self.assertFalse(member()['added_to_bundle'])
