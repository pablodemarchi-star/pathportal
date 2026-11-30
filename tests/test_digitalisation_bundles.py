import json
import unittest
from datetime import date
from unittest.mock import patch
from app import db, models as m
from tests import test_return_package as fixtures


class DigitalisationBundlesTest(unittest.TestCase):
    setUpBase=fixtures.ReturnPackageTest.setUpBase
    tearDown=fixtures.ReturnPackageTest.tearDown
    peer=fixtures.ReturnPackageTest.peer

    def setUp(self):
        fixtures.ReturnPackageTest.setUp(self)
        self.url='/pre-session-control-tower/post/digitalisation-bundling'
        self.peer_record,self.peer_control=self.peer(date(2026,12,10))
        self.peer_control.return_estimated_arrival_date=date(2026,12,15)
        db.session.commit()

    def state(self,year=2026):
        response=self.client.get(self.url,query_string={'year':year})
        self.assertEqual(response.status_code,200,response.get_data(as_text=True))
        return response.json['state']

    def post(self,action='create',ids=None,year=2026,**fields):
        state=self.state(year);revisions={str(item['id']):item['revision'] for item in state['bundles']}
        for item in state['sessions']:
            if item['bundle_id']:revisions[str(item['bundle_id'])]=item['owner_revision']
        data=dict(year=str(year),csrf_token='test',action=action,revisions=json.dumps(revisions))
        if ids is not None:data['session_ids']=[str(ident) for ident in ids]
        data.update(fields)
        return self.client.post(self.url,data=data)

    def create(self,ids=None,when='15/12/2026'):
        response=self.post(ids=ids or [self.record.id],shipment_date=when)
        self.assertEqual(response.status_code,200,response.json)
        return response.json['state']['bundles'][-1]

    def test_all_onsite_sessions_in_selected_year_and_missing_dates(self):
        self.peer_record.format='Online at exam centre'
        self.control.return_estimated_arrival_date=None
        db.session.commit()
        state=self.state()
        self.assertEqual([item['id'] for item in state['sessions']],[self.record.id])
        self.assertFalse(state['sessions'][0]['can_assign'])
        self.assertEqual(self.post(ids=[self.record.id],shipment_date='20/12/2026').status_code,400)
        self.peer_record.format='Onsite';db.session.commit()
        self.assertIn(self.peer_record.id,{item['id'] for item in self.state()['sessions']})
        self.assertEqual(self.state(2027)['sessions'],[])
        self.assertEqual(self.client.get(self.url,query_string={'year':'bad'}).status_code,400)

    def test_creation_required_dates_and_earliest_arrival(self):
        for value in ['', '14/12/2026','2026-12-15','31/11/2026']:
            self.assertEqual(self.post(ids=[self.record.id,self.peer_record.id],shipment_date=value).status_code,400)
        self.assertEqual(self.post(ids=[],shipment_date='20/12/2026').status_code,400)
        bundle=self.create([self.record.id,self.peer_record.id])
        self.assertEqual(bundle['code'],'D1-26')
        self.assertEqual(bundle['minimum_date'],'15/12/2026')
        self.assertFalse(bundle['needs_review'])
        self.assertEqual(len(bundle['sessions']),2)
        self.assertEqual({item['bundle_code'] for item in self.state()['sessions']},{'D1-26'})

    def test_counter_is_yearly_and_deleted_numbers_are_not_reused(self):
        first=self.create()
        self.assertEqual(self.post('delete',bundle_id=first['id']).status_code,400)
        self.assertEqual(self.post('delete',bundle_id=first['id'],confirmed='1').status_code,200)
        second=self.create()
        self.assertEqual(second['code'],'D2-26')
        self.assertTrue(db.session.get(m.DigitalisationBundle,first['id']).deleted)
        self.peer_record.session_date=date(2027,1,3)
        self.peer_control.return_estimated_arrival_date=date(2027,1,5);db.session.commit()
        next_year=self.post(ids=[self.peer_record.id],year=2027,shipment_date='05/01/2027')
        self.assertEqual(next_year.status_code,200,next_year.json)
        self.assertEqual(next_year.json['state']['bundles'][0]['code'],'D1-27')

    def test_move_remove_delete_and_single_membership(self):
        first=self.create();second=self.create([self.peer_record.id])
        self.assertFalse(next(item for item in self.state()['sessions'] if item['id']==self.record.id)['can_assign'])
        response=self.post('move',ids=[self.record.id],bundle_id=second['id'],shipment_date='16/12/2026')
        self.assertEqual(response.status_code,400,response.json)
        self.assertEqual(self.post(ids=[self.record.id],shipment_date='16/12/2026').status_code,400)
        self.assertEqual(self.post('remove',ids=[self.record.id],bundle_id=first['id']).status_code,200)
        self.assertTrue(next(item for item in self.state()['sessions'] if item['id']==self.record.id)['can_assign'])
        response=self.post('move',ids=[self.record.id],bundle_id=second['id'],shipment_date='16/12/2026')
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(m.DigitalisationBundleSession.query.filter_by(exam_session_id=self.record.id).count(),1)
        self.assertEqual(m.DigitalisationBundleSession.query.filter_by(exam_session_id=self.record.id).one().bundle_id,second['id'])
        self.assertEqual(self.state()['bundles'][0]['sessions'],[])
        response=self.post('remove',ids=[self.record.id],bundle_id=second['id'])
        self.assertEqual(response.status_code,200,response.json)
        self.assertIsNone(db.session.get(m.DigitalisationBundleSession,self.record.id))
        response=self.post('delete',bundle_id=second['id'],confirmed='1')
        self.assertEqual(response.status_code,200,response.json)
        self.assertIsNone(db.session.get(m.DigitalisationBundleSession,self.peer_record.id))
        self.assertGreater(m.DigitalisationBundleEvent.query.count(),3)

    def test_estimated_arrival_changes_flag_bundle_keep_sessions_and_require_later_shipment(self):
        bundle=self.create()
        self.control.return_estimated_arrival_date=date(2026,12,20);db.session.commit()
        changed=self.state()['bundles'][0]
        self.assertTrue(changed['needs_review'])
        self.assertEqual(len(changed['sessions']),1)
        self.assertEqual(self.post('date',bundle_id=bundle['id'],shipment_date='19/12/2026').status_code,400)
        response=self.post('date',bundle_id=bundle['id'],shipment_date='20/12/2026')
        self.assertEqual(response.status_code,200,response.json)
        self.assertFalse(response.json['state']['bundles'][0]['needs_review'])
        self.control.return_estimated_arrival_date=None;db.session.commit()
        self.assertTrue(self.state()['bundles'][0]['needs_review'])
        self.assertEqual(self.post('date',bundle_id=bundle['id'],shipment_date='25/12/2026').status_code,400)
        self.assertEqual(self.post('remove',bundle_id=bundle['id'],ids=[self.record.id]).status_code,200)

    def test_move_validates_destination_latest_arrival_and_can_update_date_atomically(self):
        first=self.create(when='20/11/2026');second=self.create([self.peer_record.id])
        self.assertEqual(self.post('remove',bundle_id=second['id'],ids=[self.peer_record.id]).status_code,200)
        invalid=self.post('move',bundle_id=first['id'],ids=[self.peer_record.id],shipment_date='20/11/2026')
        self.assertEqual(invalid.status_code,400)
        self.assertIsNone(db.session.get(m.DigitalisationBundleSession,self.peer_record.id))
        result=self.post('move',bundle_id=first['id'],ids=[self.peer_record.id],shipment_date='01/01/2027')
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(result.json['state']['bundles'][0]['shipment_date'],'01/01/2027')
        self.assertEqual(len(result.json['state']['bundles'][0]['sessions']),2)

    def test_stale_dates_and_memberships_are_rejected_without_overwrite(self):
        bundle=self.create();revision=bundle['revision']
        self.control.return_estimated_arrival_date=date(2026,12,18);db.session.commit()
        result=self.post('date',bundle_id=bundle['id'],shipment_date='20/12/2026',revisions=json.dumps({str(bundle['id']):revision}))
        self.assertEqual(result.status_code,409)
        self.assertIn('state',result.json)
        self.assertEqual(db.session.get(m.DigitalisationBundle,bundle['id']).shipment_date,date(2026,12,15))
        self.assertEqual(self.post('delete',bundle_id=bundle['id'],confirmed='1',revisions='{}').status_code,409)

    def test_permissions_csrf_formats_and_readonly_view(self):
        with patch('app.routes.user_can_edit',return_value=False):
            self.assertFalse(self.state()['can_edit'])
            self.assertEqual(self.post(ids=[self.record.id],shipment_date='20/12/2026').status_code,403)
        self.assertEqual(self.post(ids=[self.record.id],shipment_date='20/12/2026',csrf_token='bad').status_code,403)
        self.peer_record.format='Online';db.session.commit()
        self.assertEqual(self.post(ids=[self.peer_record.id],shipment_date='20/12/2026').status_code,400)
        self.assertEqual(self.post(ids=[self.record.id],year=2027,shipment_date='20/12/2027').status_code,400)

    def test_post_controls_entrypoint_and_no_impact_on_staff_return_configuration(self):
        previous=(self.control.return_materials_method,self.control.combined_return_session_ids_json,self.control.return_estimated_arrival_date)
        self.create([self.record.id,self.peer_record.id])
        self.assertEqual((self.control.return_materials_method,self.control.combined_return_session_ids_json,self.control.return_estimated_arrival_date),previous)
        response=self.client.get('/pre-session-control-tower?view=post&session_year=2026')
        self.assertEqual(response.status_code,200)
        html=response.get_data(as_text=True)
        self.assertIn('Digitalisation bundling ↗',html)
        self.assertIn('data-digitalisation-dialog',html)
        self.assertLess(html.index('data-digitalisation-dialog'),html.index('/js/digitalisation_bundling.js'))

    def test_create_retry_is_idempotent_and_does_not_consume_another_number(self):
        key='48e99734-5c4e-48b1-af22-5b7b2ae7318f'
        first=self.post(ids=[self.record.id],shipment_date='20/12/2026',request_key=key)
        self.assertEqual(first.status_code,200,first.json)
        retried=self.post(ids=[self.record.id],shipment_date='20/12/2026',request_key=key)
        self.assertEqual(retried.status_code,200,retried.json)
        self.assertEqual(len(retried.json['state']['bundles']),1)
        self.assertEqual(db.session.get(m.DigitalisationYearCounter,2026).last_number,1)
        second=self.create([self.peer_record.id])
        self.assertEqual(second['code'],'D2-26')

    def test_failed_creation_rolls_back_memberships_and_sequence(self):
        first=self.create()
        with patch.object(db.session,'commit',side_effect=RuntimeError('Database unavailable')):
            failed=self.post(ids=[self.peer_record.id],shipment_date='20/12/2026')
        self.assertEqual(failed.status_code,500)
        self.assertEqual(len(self.state()['bundles']),1)
        self.assertEqual(db.session.get(m.DigitalisationBundleSession,self.record.id).bundle_id,first['id'])
        self.assertIsNone(db.session.get(m.DigitalisationBundleSession,self.peer_record.id))
        self.assertEqual(db.session.get(m.DigitalisationYearCounter,2026).last_number,1)
        self.assertEqual(self.create([self.peer_record.id])['code'],'D2-26')

    def test_sessions_whose_format_changes_stay_visible_in_bundle_and_can_be_removed(self):
        bundle=self.create()
        self.record.format='Online';db.session.commit()
        state=self.state()
        self.assertNotIn(self.record.id,{item['id'] for item in state['sessions']})
        self.assertTrue(state['bundles'][0]['needs_review'])
        self.assertEqual(len(state['bundles'][0]['sessions']),1)
        response=self.post('remove',bundle_id=bundle['id'],ids=[self.record.id])
        self.assertEqual(response.status_code,200,response.json)
        self.assertFalse(response.json['state']['bundles'][0]['needs_review'])

    def test_address_edit_preserves_dates_sessions_and_rejects_stale_overwrite(self):
        bundle=self.create([self.record.id,self.peer_record.id])
        old_revision=bundle['revision']
        changed=self.post('address',bundle_id=bundle['id'],shipment_address='  Destination\nStreet 123  ')
        self.assertEqual(changed.status_code,200,changed.json)
        updated=changed.json['state']['bundles'][0]
        self.assertEqual(updated['shipment_address'],'Destination\nStreet 123')
        self.assertEqual(updated['shipment_date'],bundle['shipment_date'])
        self.assertEqual([item['id'] for item in updated['sessions']],[item['id'] for item in bundle['sessions']])
        stale=self.post('address',bundle_id=bundle['id'],shipment_address='Overwritten',revisions=json.dumps({str(bundle['id']):old_revision}))
        self.assertEqual(stale.status_code,409)
        self.assertEqual(db.session.get(m.DigitalisationBundle,bundle['id']).shipment_address,updated['shipment_address'])

    def test_existing_bundle_schema_upgrade_adds_empty_address_without_losing_data(self):
        from sqlalchemy import text
        from app.schema_migrations import migrate_final_checks_workflow
        bundle=self.create()
        db.session.execute(text('ALTER TABLE digitalisation_bundle DROP COLUMN shipment_address'));db.session.commit()
        migrate_final_checks_workflow();migrate_final_checks_workflow();db.session.expire_all()
        saved=db.session.get(m.DigitalisationBundle,bundle['id'])
        self.assertEqual(saved.shipment_address,'')
        self.assertEqual(saved.shipment_date,date(2026,12,15))
        self.assertEqual(m.DigitalisationBundleSession.query.filter_by(bundle_id=saved.id).count(),1)

    def test_logistics_cannot_edit_even_with_menu_edit_permission(self):
        bundle=self.create()
        with patch('app.routes.current_action_department',return_value='LOGISTICS'):
            state=self.state()
            self.assertFalse(state['can_edit'])
            self.assertTrue(state['can_confirm_ship'])
            for action in ['create','move','remove','date','address','delete']:
                response=self.post(action,ids=[self.peer_record.id],bundle_id=bundle['id'],shipment_date='20/12/2026',shipment_address='Changed',confirmed='1')
                self.assertEqual(response.status_code,403,response.json)
            self.assertEqual(db.session.get(m.DigitalisationBundle,bundle['id']).shipment_date,date(2026,12,15))
            self.assertEqual(len(self.state()['bundles']),1)
        with patch('app.routes.current_action_department',return_value='LOGISTICS'),patch('app.routes.user_can_edit',return_value=False):
            self.assertFalse(self.state()['can_edit'])
            self.assertTrue(self.state()['can_confirm_ship'])
            response=self.post('ship',bundle_id=bundle['id'],confirmed='1')
            self.assertEqual(response.status_code,400,response.json)
            self.assertIn('Shipment date',response.json['error'])

    def test_post_controls_sorts_pending_bundles_before_unassigned_and_shipped(self):
        from datetime import datetime
        first=self.create(when='20/12/2026')
        second=self.create([self.peer_record.id],when='21/12/2026')
        def order():
            html=self.client.get('/pre-session-control-tower?view=post&session_year=2026').get_data(as_text=True)
            return html.index('data-post-digitalisation="'+str(self.record.id)+'"'),html.index('data-post-digitalisation="'+str(self.peer_record.id)+'"')
        with patch('app.post_attendance.local_today',return_value=date(2026,12,31)):
            a,b=order();self.assertLess(a,b)
            db.session.get(m.DigitalisationBundle,first['id']).shipped_at=datetime(2026,12,20);db.session.commit()
            a,b=order();self.assertLess(b,a)
            m.DigitalisationBundleSession.query.filter_by(bundle_id=second['id']).delete();db.session.commit()
            a,b=order();self.assertLess(b,a)
