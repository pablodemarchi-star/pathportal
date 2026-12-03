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

    def criteria(self,field,value):
        view=self.client.get(self.bundles+'?year=2026').json['state']['bundles'][0]
        return self.client.post(self.bundles,data=dict(year='2026',action='criteria',csrf_token='test',bundle_id=self.bundle_id,field=field,value=value,revisions=json.dumps({str(self.bundle_id):view['revision']})))

    def test_marking_results_prerequisites_locks_resets_and_missing_last_file(self):
        self.prepare();self.assertEqual(self.ship().status_code,200)
        self.assertEqual(self.row()['marking_status'],'Pending')
        self.assertEqual(self.action('marking_status',marking_status='In progress').status_code,200)
        for value in ['Partially completed','Completed']:
            self.assertEqual(self.action('marking_status',marking_status=value).status_code,400)
        self.assertEqual(self.action('complete').status_code,400)
        self.assertEqual(self.upload_record('marking').status_code,200)
        self.assertEqual(self.action('marking_status',marking_status='Partially completed').status_code,200)
        self.assertEqual(self.upload_record('results').status_code,200)
        self.assertEqual(self.action('complete').status_code,400)
        self.assertEqual(self.action('marking_status',marking_status='Completed').status_code,200)
        self.assertEqual(self.action('complete').status_code,200)
        self.assertFalse(self.row()['can_edit'])
        self.assertEqual(self.action('marking_status',marking_status='Pending').status_code,403)
        self.action('reopen',external_open='1')
        self.assertEqual(self.action('marking_status',marking_status='In progress').status_code,200)
        self.assertEqual(self.row()['status'],'Pending')
        self.action('marking_status',marking_status='Completed');self.action('complete');self.action('reopen',external_open='1')
        file=self.row()['marking'][0]
        self.assertEqual(self.action('delete',kind='marking',file_id=file['id'],confirmed='1').status_code,200)
        self.assertEqual(self.row()['marking_status'],'In progress')
        self.assertEqual(self.row()['status'],'Pending')
        self.assertFalse(self.row()['can_complete'])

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
        self.assertEqual(self.criteria('exam_set_number','W1126').status_code,200)
        data=self.process_state()['bundles'][0]
        self.assertEqual(data['exam_set_number'],'W1126')
        self.assertTrue(data['marking_criteria_l'].endswith('/L'))
        self.assertIn('marker_access',self.process_state())

    def test_external_status_changes_and_document_add_replace_reset_results(self):
        self.prepare();self.ship();public,url=self.public()
        self.upload_record('marking');self.upload_record('results')
        self.assertEqual(self.action('marking_status',client=public,url=url,marking_status='Completed').status_code,200)
        self.assertEqual(self.action('complete',client=public,url=url).status_code,200)
        self.action('reopen',external_open='1')
        self.assertEqual(self.upload_record('results').status_code,200)
        self.assertEqual(self.row()['status'],'Pending')
        self.action('complete');self.action('reopen',external_open='1')
        file=self.row()['marking'][0]
        self.assertEqual(self.action('replace',kind='marking',file_id=file['id'],confirmed='1',documents=(self.workbook(),'replacement.xlsx')).status_code,200)
        self.assertEqual(self.row()['status'],'Pending')

    def test_existing_database_migration_preserves_completed_rows(self):
        from sqlalchemy import text
        from app.schema_migrations import migrate_final_checks_workflow
        self.prepare();self.ship()
        db.session.execute(text("UPDATE digitalisation_process_row SET status='Completed'"))
        db.session.commit()
        db.session.execute(text('ALTER TABLE digitalisation_process_row DROP COLUMN marking_status'))
        for field in ['exam_set_number','marking_criteria_l','marking_criteria_rw']:
            db.session.execute(text('ALTER TABLE digitalisation_bundle DROP COLUMN '+field))
        db.session.commit()
        migrate_final_checks_workflow();db.session.expire_all()
        self.assertTrue(all(row.marking_status=='Completed' for row in m.DigitalisationProcessRow.query.all()))
        self.assertEqual(db.session.get(m.DigitalisationBundle,self.bundle_id).exam_set_number,'')
