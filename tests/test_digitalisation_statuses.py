import json
import unittest
from app import db,models as m
from tests import test_digitalisation_process as fixtures

class DigitalisationStatusesTest(unittest.TestCase):
    for helper in ['setUpBase','tearDown','complete_records','state','peer','review','column','item','send','advance','upload','add','prepare','ship','process_state','row','workbook','public']:
        locals()[helper]=getattr(fixtures.DigitalisationProcessTest,helper)
    setUp=fixtures.DigitalisationProcessTest.setUp

    def action(self,action,index=0,client=None,url=None,**fields):
        row=self.row(index,client,url)
        endpoint=(url.rsplit('/data',1)[0] if url else self.process)+'/rows/'+row['id']
        return (client or self.client).post(endpoint,data=dict(action=action,csrf_token='test',revision=row['revision'],**fields))

    def upload_record(self,kind):
        return self.action('upload',kind=kind,documents=(self.workbook(),kind+'.xlsx'))

    def criteria(self,field,value,password=""):
        view=self.client.get(self.bundles+'?year=2026').json['state']['bundles'][0]
        return self.client.post(self.bundles,data=dict(year='2026',action='criteria',csrf_token='test',bundle_id=self.bundle_id,field=field,value=value,password=password,revisions=json.dumps({str(self.bundle_id):view['revision']})))

    def test_marking_results_prerequisites_locks_resets_and_missing_last_file(self):
        self.prepare();self.assertEqual(self.ship().status_code,200)
        self.assertEqual(self.row()['marking_status'],'Pending')
        self.assertEqual(self.action('marking_status',marking_status='In progress').status_code,200)
        for value in ['Partially completed','Completed']:
            self.assertEqual(self.action('marking_status',marking_status=value).status_code,400)
        self.assertEqual(self.action('complete_in_sinapsis').status_code,400)
        self.assertEqual(self.upload_record('marking').status_code,200)
        self.assertEqual(self.action('marking_status',marking_status='Partially completed').status_code,200)
        self.assertEqual(self.upload_record('results').status_code,200)
        self.assertEqual(self.action('complete_in_sinapsis').status_code,400)
        self.assertEqual(self.action('marking_status',marking_status='Completed').status_code,200)
        self.assertEqual(self.action('complete_in_sinapsis').status_code,200)
        self.assertFalse(self.row()['can_edit'])
        self.assertEqual(self.action('marking_status',marking_status='Pending').status_code,403)
        self.action('reopen',external_open='1')
        self.assertEqual(self.action('marking_status',marking_status='In progress').status_code,200)
        self.assertEqual(self.row()['status'],'Pending')
        self.action('marking_status',marking_status='Completed');self.action('complete_in_sinapsis');self.action('reopen',external_open='1')
        file=self.row()['marking'][0]
        self.assertEqual(self.action('delete',kind='marking',file_id=file['id'],confirmed='1').status_code,200)
        self.assertEqual(self.row()['marking_status'],'In progress')
        self.assertEqual(self.row()['status'],'Pending')
        self.assertFalse(self.row()['can_complete'])

    def test_marking_file_verification_is_shared_reversible_and_independent(self):
        self.prepare();self.ship();self.upload_record('marking');self.upload_record('results')
        self.action('marking_status',marking_status='Partially completed')
        before=self.row();file=before['marking'][0]
        self.assertFalse(file['verified'])
        public,url=self.public()
        result=self.action('marking_file_verify',client=public,url=url,file_id=file['id'],verified='1')
        self.assertEqual(result.status_code,200,result.json)
        after=self.row()
        self.assertTrue(after['marking'][0]['verified'])
        for field in ['status','marking_status','can_complete','extra_help_pending']:
            self.assertEqual(before[field],after[field])
        self.assertEqual(self.action('marking_file_verify',file_id=after['results'][0]['id'],verified='1').status_code,400)
        self.assertEqual(self.action('marking_file_verify',file_id=file['id'],verified='invalid').status_code,400)
        other=self.row(1)
        self.assertEqual(self.action('marking_file_verify',index=1,file_id=file['id'],verified='1').status_code,400)
        self.assertEqual(self.action('marking_file_verify',file_id=file['id'],verified='0').status_code,200)
        self.assertFalse(self.row(0,public,url)['marking'][0]['verified'])
        self.action('marking_file_verify',file_id=file['id'],verified='1')
        self.assertEqual(self.action('replace',kind='marking',file_id=file['id'],confirmed='1',documents=(self.workbook(),'replacement.xlsx')).status_code,200)
        self.assertFalse(self.row()['marking'][0]['verified'])

    def test_partial_marking_actions_are_grouped_per_session_and_management_only(self):
        from app.routes import department_my_actions
        from unittest.mock import patch
        self.prepare();self.ship()
        records=m.DigitalisationProcessRow.query.filter_by(bundle_id=self.bundle_id).all()
        self.assertGreaterEqual(len(records),2)
        for row in records:row.marking_status='Partially completed'
        db.session.commit()
        def actions(department):
            with self.client.application.test_request_context(), patch('app.routes.current_action_department',return_value=department):
                return department_my_actions([],[],None,{},year=2026)
        rows=[row for row in actions('MANAGEMENT') if row['section']=='digitalisation_process']
        self.assertEqual(len(rows),1)
        self.assertEqual(len({row['id'] for row in rows}),1)
        for row in rows:
            self.assertTrue(row['description'].startswith('Proceed with open-ended task marking: '))
            self.assertIn('open_digitalisation_process=',row['url'])
        self.assertFalse(any(row['section']=='digitalisation_process' for row in actions('ADMIN')))
        records[0].marking_status='Completed';db.session.commit()
        self.assertEqual(len([row for row in actions('MANAGEMENT') if row['section']=='digitalisation_process']),1)
        for row in records:row.marking_status='Completed'
        db.session.commit()
        self.assertFalse(any(row['section']=='digitalisation_process' for row in actions('MANAGEMENT')))

    def test_criteria_required_for_shipping_and_fillable_after_shipping(self):
        self.prepare();bundle=db.session.get(m.DigitalisationBundle,self.bundle_id)
        bundle.exam_set_number='';bundle.marking_criteria_l='';bundle.marking_criteria_rw='';db.session.commit()
        self.assertEqual(self.ship().status_code,400)
        self.assertEqual(self.criteria('exam_set_number','W1026').status_code,200)
        self.assertEqual(self.criteria('marking_criteria_l','javascript:alert(1)').status_code,400)
        self.assertEqual(self.criteria('marking_criteria_l','https://drive.google.com/drive/folders/L').status_code,200)
        self.assertEqual(self.ship().status_code,400)
        self.assertEqual(self.criteria('marking_criteria_rw','https://drive.google.com/drive/folders/RW').status_code,200)
        self.assertEqual(self.ship().status_code,200)
        self.assertEqual(self.criteria('exam_set_number','W1126').status_code,403)
        self.assertEqual(self.criteria('exam_set_number','W1126',password='wrong').status_code,403)
        self.assertEqual(self.criteria('exam_set_number','W1126',password='EditOK').status_code,200)
        data=self.process_state()['bundles'][0]
        self.assertEqual(data['exam_set_number'],'W1126')
        self.assertTrue(data['marking_criteria_l'].endswith('/L'))
        self.assertIn('marker_access',self.process_state())

    def test_external_status_changes_and_document_add_replace_reset_results(self):
        self.prepare();self.ship();public,url=self.public()
        self.upload_record('marking');self.upload_record('results')
        self.assertEqual(self.action('marking_status',client=public,url=url,marking_status='Completed').status_code,200)
        self.assertEqual(self.action('complete_in_sinapsis',client=public,url=url).status_code,200)
        self.action('reopen',external_open='1')
        self.assertEqual(self.upload_record('results').status_code,200)
        self.assertEqual(self.row()['status'],'Pending')
        self.action('complete_in_sinapsis');self.action('reopen',external_open='1')
        file=self.row()['marking'][0]
        self.assertEqual(self.action('replace',kind='marking',file_id=file['id'],confirmed='1',documents=(self.workbook(),'replacement.xlsx')).status_code,200)
        self.assertEqual(self.row()['status'],'Pending')

    def test_pen_links_required_and_shared_with_external_portal(self):
        self.prepare()
        view=self.client.get(self.bundles+'?year=2026').json['state']['bundles'][0]
        self.assertFalse(view['has_pen'])
        self.record.pen_enabled=True;db.session.commit()
        view=self.client.get(self.bundles+'?year=2026').json['state']['bundles'][0]
        self.assertTrue(view['has_pen'])
        self.assertFalse(view['can_ship'])
        self.assertEqual(self.ship().status_code,400)
        self.assertEqual(self.criteria('pen_marking_criteria_l','javascript:alert(1)').status_code,400)
        self.assertEqual(self.criteria('pen_marking_criteria_l','https://drive.google.com/drive/folders/PEN-L').status_code,400)
        self.assertEqual(self.ship().status_code,400)
        self.assertEqual(self.criteria('pen_marking_criteria_rw','https://drive.google.com/drive/folders/PEN-RW').status_code,200)
        self.assertEqual(self.ship().status_code,200)
        public,url=self.public()
        for data in [self.process_state(),self.process_state(public,url)]:
            bundle=data['bundles'][0]
            self.assertTrue(bundle['has_pen'])
            self.assertEqual(bundle['exam_set_number'],'W1026')
            self.assertNotIn('pen_marking_criteria_l',bundle)
            self.assertTrue(bundle['pen_marking_criteria_rw'].endswith('/PEN-RW'))

    def test_extra_help_validation_review_reset_delete_and_completed_locks(self):
        self.prepare();self.ship()
        self.upload_record('marking');self.upload_record('results')
        self.action('marking_status',marking_status='Completed')
        for candidate,link in [('', 'https://drive.google.com/exam'),('12345',''),('12345','javascript:alert(1)')]:
            self.assertEqual(self.action('extra_help_add',candidate_number=candidate,exam_url=link).status_code,400)
        self.assertEqual(self.action('extra_help_add',candidate_number='0012345',exam_url='https://drive.google.com/exam').status_code,200)
        row=self.row();entry=row['extra_help'][0]
        self.assertEqual(entry['candidate_number'],'0012345');self.assertEqual(entry['module'],'RW')
        self.assertFalse(entry['reviewed']);self.assertTrue(row['extra_help_pending'])
        self.assertEqual(row['marking_status'],'In progress');self.assertEqual(row['status'],'Pending')
        self.assertEqual(self.action('marking_status',marking_status='Completed').status_code,400)
        self.assertEqual(self.action('extra_help_add',candidate_number='54321',exam_url='https://drive.google.com/exam2').status_code,200)
        self.assertEqual(self.action('extra_help_review',extra_help_id=entry['id'],reviewed='1').status_code,200)
        self.assertEqual(self.action('marking_status',marking_status='Completed').status_code,400)
        other=self.row()['extra_help'][1]
        self.assertEqual(self.action('extra_help_delete',extra_help_id=other['id']).status_code,400)
        self.assertEqual(self.action('extra_help_delete',extra_help_id=other['id'],confirmed='1').status_code,200)
        self.assertEqual(self.action('marking_status',marking_status='Completed').status_code,200)
        self.assertEqual(self.action('extra_help_review',extra_help_id=entry['id'],reviewed='0').status_code,400)
        self.assertEqual(self.action('extra_help_review',extra_help_id=entry['id'],reviewed='0',confirmed='1').status_code,200)
        self.assertEqual(self.row()['marking_status'],'In progress')
        self.action('extra_help_review',extra_help_id=entry['id'],reviewed='1')
        self.action('marking_status',marking_status='Completed');self.action('complete_in_sinapsis')
        for action,fields in [('extra_help_add',dict(candidate_number='7',exam_url='https://drive.google.com/exam')),('extra_help_review',dict(extra_help_id=entry['id'],reviewed='0',confirmed='1')),('extra_help_delete',dict(extra_help_id=entry['id'],confirmed='1'))]:
            self.assertEqual(self.action(action,**fields).status_code,403)
        self.assertEqual(len(self.row()['extra_help']),1)

    def test_extra_help_external_persistence_row_ownership_and_concurrency(self):
        self.prepare();self.ship();public,url=self.public()
        self.assertEqual(self.action('extra_help_add',client=public,url=url,candidate_number='12345',exam_url='https://drive.google.com/exam').status_code,200)
        entry=self.row()['extra_help'][0]
        self.assertEqual(self.row(0,public,url)['extra_help'][0],entry)
        self.assertEqual(self.action('extra_help_delete',index=1,extra_help_id=entry['id'],confirmed='1').status_code,400)
        stale=self.row()
        self.assertEqual(self.action('extra_help_review',client=public,url=url,extra_help_id=entry['id'],reviewed='1').status_code,200)
        response=self.client.post(self.process+'/rows/'+stale['id'],data=dict(csrf_token='test',revision=stale['revision'],action='extra_help_delete',extra_help_id=entry['id'],confirmed='1'))
        self.assertEqual(response.status_code,409)
        self.assertTrue(self.row()['extra_help'][0]['reviewed'])

    def test_extra_help_module_names_for_combined_and_speaking_only(self):
        self.prepare();self.ship()
        self.assertEqual(self.row(0)['extra_help_module'],'RW')
        self.assertEqual(self.row(1)['extra_help_module'],'LS')
        row=db.session.get(m.DigitalisationProcessRow,self.row(1)['id'])
        snapshot=json.loads(row.snapshot);snapshot['extra_help_module']='S';snapshot['submitted']=[item for item in snapshot['submitted'] if item['module']=='Speaking'];row.snapshot=json.dumps(snapshot);db.session.commit()
        self.assertEqual(self.action('extra_help_add',index=1,candidate_number='12345',exam_url='https://drive.google.com/exam').status_code,200)
        self.assertEqual(self.row(1)['extra_help'][0]['module'],'S')
        snapshot.pop('extra_help_module');row.snapshot=json.dumps(snapshot);db.session.commit()
        self.assertEqual(self.row(1)['extra_help_module'],'S')

    def test_bundle_overview_includes_today_and_future_in_both_views(self):
        from datetime import date
        public,url=self.public()
        for module,count in [('Reading and writing',25),('Listening and speaking',18),('Speaking',7)]:
            db.session.add(m.ExamSessionMonthlyRegistration(exam_session_id=self.record.id,month=11,module=module,registration_number=count))
        db.session.add(m.ExamSessionMonthlyRegistration(exam_session_id=self.record.id,month=10,module='Reading and writing',registration_number=99))
        db.session.add_all([m.DigitalisationBundle(year=2026,number=2,shipment_date=date(2026,11,16)),m.DigitalisationBundle(year=2026,number=3,shipment_date=date(2026,11,14)),m.DigitalisationBundle(year=2026,number=4,shipment_date=date(2026,11,20),deleted=True)])
        db.session.commit()
        for data in [self.process_state(),self.process_state(public,url)]:
            self.assertEqual([bundle['code'] for bundle in data['upcoming_bundles']],['D1-26','D2-26'])
            self.assertEqual(data['bundles'],[])
            bundle=data['upcoming_bundles'][0]
            self.assertNotIn('rows',bundle)
            self.assertEqual(bundle['overview']['totals'],{'Reading and writing':25,'Listening and speaking':18,'Speaking':7})
        self.prepare();self.assertEqual(self.ship().status_code,200)
        data=self.process_state(public,url)
        self.assertEqual([bundle['code'] for bundle in data['upcoming_bundles']],['D2-26'])
        self.assertEqual(data['bundles'][0]['overview']['sessions'][0]['counts']['Reading and writing'],m.ReturnSubmittedExam.query.filter_by(exam_session_id=self.record.id,module='Reading and writing').one().candidates)

    def test_bundle_overview_aggregates_without_inventing_missing_counts(self):
        from app.digitalisation_process import bundle_overview
        from datetime import date
        records=[m.ExamSession(id=1,exam_session_name='First',session_date=date(2026,12,5),modules='Reading and writing,Listening and speaking,Speaking'),m.ExamSession(id=2,exam_session_name='Second',session_date=date(2026,12,7),modules='Reading and writing,Listening and speaking')]
        counts={1:{'Reading and writing':25,'Listening and speaking':18,'Speaking':7},2:{'Reading and writing':30,'Listening and speaking':20}}
        overview=bundle_overview(records,counts)
        self.assertEqual(overview['totals'],{'Reading and writing':55,'Listening and speaking':38,'Speaking':7})
        del counts[2]['Reading and writing']
        self.assertIsNone(bundle_overview(records,counts)['totals']['Reading and writing'])

    def test_future_overview_uses_submitted_only_after_whole_session_is_added(self):
        public,url=self.public()
        for module in self.record.modules_list():
            db.session.add(m.ExamSessionMonthlyRegistration(exam_session_id=self.record.id,month=11,module=module,registration_number=99))
        db.session.commit()
        self.advance('rw');self.assertEqual(self.add('rw').status_code,200)
        for data in [self.process_state(),self.process_state(public,url)]:
            overview=data['upcoming_bundles'][0]['overview']
            self.assertFalse(overview['confirmed']);self.assertFalse(overview['sessions'][0]['confirmed'])
            self.assertEqual(overview['totals']['Reading and writing'],99)
        self.advance('ls');self.assertEqual(self.add('ls').status_code,200)
        for data in [self.process_state(),self.process_state(public,url)]:
            overview=data['upcoming_bundles'][0]['overview']
            self.assertTrue(overview['confirmed']);self.assertTrue(overview['sessions'][0]['confirmed'])
            self.assertEqual(overview['totals']['Reading and writing'],m.ReturnSubmittedExam.query.filter_by(exam_session_id=self.record.id,module='Reading and writing').one().candidates)
            self.assertEqual(data['bundles'],[])
        self.assertEqual(self.send('reopen',key='ls',step=5,password='EditOK').status_code,200)
        overview=self.process_state()['upcoming_bundles'][0]['overview']
        self.assertFalse(overview['confirmed']);self.assertEqual(overview['totals']['Reading and writing'],99)

    def test_mixed_overview_combines_confirmed_and_estimated_counts(self):
        from app.digitalisation_process import bundle_overview
        from datetime import date
        records=[m.ExamSession(id=1,exam_session_name='First',session_date=date(2026,12,5),modules='Reading and writing,Listening and speaking,Speaking'),m.ExamSession(id=2,exam_session_name='Second',session_date=date(2026,12,7),modules='Reading and writing,Listening and speaking')]
        estimates={1:{'Reading and writing':25,'Listening and speaking':18,'Speaking':7},2:{'Reading and writing':30,'Listening and speaking':20}}
        submitted={1:{'Reading and writing':20,'Listening and speaking':14,'Speaking':5}}
        overview=bundle_overview(records,estimates,{1},submitted)
        self.assertEqual(overview['totals'],{'Reading and writing':50,'Listening and speaking':34,'Speaking':5})
        self.assertFalse(overview['confirmed'])
        self.assertEqual([item['confirmed'] for item in overview['sessions']],[True,False])

    def test_shipped_submitted_corrections_require_password_and_retain_required_data(self):
        from app.submitted_exams import presentation
        self.prepare();self.ship()
        endpoint=f'/pre-session-control-tower/post/sessions/{self.record.id}/submitted-exams'
        def change(action='count',password='',count='12',**fields):
            card=next(card for card in presentation(self.record)['cards'] if card['module']=='Reading and writing')
            return self.client.post(endpoint,data=dict(csrf_token='test',module=card['module'],revision=card['revision'],action=action,password=password,count=count,**fields))
        self.assertTrue(presentation(self.record)['shipped'])
        before=m.ReturnSubmittedExam.query.filter_by(exam_session_id=self.record.id,module='Reading and writing').one().candidates
        for action in ['authorise','count','upload','delete']:
            self.assertEqual(change(action).status_code,403)
            self.assertEqual(change(action,password='wrong').status_code,403)
        self.assertEqual(m.ReturnSubmittedExam.query.filter_by(exam_session_id=self.record.id,module='Reading and writing').one().candidates,before)
        self.assertEqual(change('authorise',password='EditOK').status_code,200)
        self.assertEqual(change(password='EditOK',count='').status_code,400)
        self.assertEqual(change('delete',password='EditOK').status_code,400)
        self.assertEqual(change(password='EditOK').status_code,200)
        public,url=self.public()
        for data in [self.process_state(),self.process_state(public,url)]:
            self.assertEqual(data['bundles'][0]['overview']['totals']['Reading and writing'],12)
        self.assertTrue(m.DigitalisationBundleEvent.query.filter_by(bundle_id=self.bundle_id,action='submitted_correction').first())
        self.assertEqual(change('upload',password='EditOK',document=(self.workbook(),'Corrected.xlsx')).status_code,200)
        snapshot=json.loads(db.session.get(m.DigitalisationProcessRow,self.row()['id']).snapshot)
        self.assertTrue(any('process-file-' in file['url'] for file in snapshot['submitted'] if file['module']=='Reading and writing'))

    def test_results_completed_is_editable_and_sinapsis_completion_locks_all_rows(self):
        self.prepare();self.ship();public,url=self.public()
        for action in ['complete','complete_in_sinapsis']:
            self.assertEqual(self.action(action,client=public,url=url).status_code,400)
        self.upload_record('marking');self.action('marking_status',marking_status='Completed')
        for action in ['complete','complete_in_sinapsis']:
            self.assertEqual(self.action(action).status_code,400)
        self.upload_record('results')
        completed=self.action('complete',client=public,url=url)
        self.assertEqual(completed.status_code,200)
        self.assertEqual(completed.json['row']['status'],'Completed')
        self.assertTrue(completed.json['row']['can_edit'])
        self.assertFalse(completed.json['row'].get('can_reopen',False))
        self.assertEqual(self.process_state(public,url)['bundles'][0]['status'],'In progress')
        self.assertEqual(self.action('marking_status',marking_status='In progress').status_code,200)
        self.assertEqual(self.row()['status'],'Pending')
        self.assertEqual(self.action('complete_in_sinapsis').status_code,400)
        self.action('marking_status',marking_status='Completed')
        self.assertEqual(self.action('complete').status_code,200)
        self.assertEqual(self.upload_record('results').status_code,200)
        self.assertEqual(self.row()['status'],'Pending')
        self.assertEqual(self.action('complete_in_sinapsis',client=public,url=url).status_code,200)
        self.assertFalse(self.row()['can_edit'])
        self.assertEqual(self.action('results_pending',client=public,url=url).status_code,403)
        for kind in ['marking','results']:
            self.assertEqual(self.action('upload',index=1,kind=kind,documents=(self.workbook(),kind+'.xlsx')).status_code,200)
        self.action('marking_status',index=1,marking_status='Completed')
        self.assertEqual(self.action('complete',index=1).status_code,200)
        self.assertEqual(self.process_state()['bundles'][0]['status'],'In progress')
        # Either final status can be selected directly; the first row skipped Completed.
        self.assertEqual(self.action('complete_in_sinapsis',index=1).status_code,200)
        for data in [self.process_state(),self.process_state(public,url)]:
            self.assertEqual(data['bundles'][0]['status'],'Completed')
        self.assertEqual(self.action('reopen',external_open='0').status_code,200)
        for data in [self.process_state(),self.process_state(public,url)]:
            self.assertEqual(data['bundles'][0]['status'],'In progress')
        self.assertFalse(self.row(client=public,url=url)['can_edit'])

    def test_bundle_returns_to_pending_when_current_evidence_is_cleared(self):
        self.prepare();self.ship();public,url=self.public()
        for data in [self.process_state(),self.process_state(public,url)]:
            self.assertEqual(data['bundles'][0]['status'],'Pending')
        self.assertEqual(self.action('complete_in_sinapsis').status_code,400)
        self.assertEqual(self.process_state()['bundles'][0]['status'],'Pending')
        self.assertEqual(self.upload_record('marking').status_code,200)
        file=self.row()['marking'][0]
        self.assertEqual(self.action('delete',kind='marking',file_id=file['id'],confirmed='1').status_code,200)
        row=self.row()
        self.assertEqual(row['status'],'Pending');self.assertEqual(row['marking_status'],'Pending')
        self.assertEqual(row['marking'],[]);self.assertFalse(row['started'])
        for data in [self.process_state(),self.process_state(public,url)]:
            self.assertEqual(data['bundles'][0]['status'],'Pending')

    def test_bundle_current_states_files_and_extra_help_control_progress(self):
        self.prepare();self.ship();public,url=self.public()
        def check(expected):
            for data in [self.process_state(),self.process_state(public,url)]:
                self.assertEqual(data['bundles'][0]['status'],expected)
        check('Pending')
        self.action('marking_status',marking_status='In progress');check('In progress')
        self.action('marking_status',marking_status='Pending');check('Pending')
        self.action('extra_help_add',candidate_number='12345',exam_url='https://drive.google.com/exam')
        check('In progress');entry=self.row()['extra_help'][0]
        self.action('extra_help_review',extra_help_id=entry['id'],reviewed='1');check('In progress')
        self.action('extra_help_review',extra_help_id=entry['id'],reviewed='0',confirmed='1');check('In progress')
        self.action('extra_help_delete',extra_help_id=entry['id'],confirmed='1');check('Pending')
        self.upload_record('results');check('In progress')
        file=self.row()['results'][0]
        self.action('delete',kind='results',file_id=file['id'],confirmed='1');check('Pending')
        self.action('marking_status',index=1,marking_status='In progress');check('In progress')
        self.action('marking_status',marking_status='In progress')
        self.action('marking_status',marking_status='Pending');check('In progress')
        self.action('marking_status',index=1,marking_status='Pending');check('Pending')
        self.assertGreater(m.DigitalisationProcessEvent.query.count(),0)

    def test_existing_database_migration_preserves_completed_rows(self):
        from sqlalchemy import text
        from app.schema_migrations import migrate_final_checks_workflow
        self.prepare();self.ship();self.upload_record('marking')
        db.session.execute(text('ALTER TABLE digitalisation_process_file DROP COLUMN verified'))
        db.session.execute(text("UPDATE digitalisation_process_row SET status='Completed'"))
        db.session.commit()
        db.session.execute(text('ALTER TABLE digitalisation_process_row DROP COLUMN marking_status'))
        db.session.execute(text('ALTER TABLE digitalisation_process_row DROP COLUMN extra_help'))
        for field in ['exam_set_number','marking_criteria_l','marking_criteria_rw','pen_marking_criteria_l','pen_marking_criteria_rw']:
            db.session.execute(text('ALTER TABLE digitalisation_bundle DROP COLUMN '+field))
        db.session.commit()
        migrate_final_checks_workflow();db.session.expire_all()
        self.assertFalse(m.DigitalisationProcessFile.query.one().verified)
        self.assertTrue(all(row.marking_status=='Completed' and row.extra_help=='[]' for row in m.DigitalisationProcessRow.query.all()))
        self.assertEqual(db.session.get(m.DigitalisationBundle,self.bundle_id).exam_set_number,'')
        self.assertEqual(db.session.get(m.DigitalisationBundle,self.bundle_id).pen_marking_criteria_l,'')
        self.assertEqual(db.session.get(m.DigitalisationBundle,self.bundle_id).pen_marking_criteria_rw,'')
