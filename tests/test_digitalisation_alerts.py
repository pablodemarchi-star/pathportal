import unittest
from datetime import date, datetime
from unittest.mock import patch
from app import db, models as m
from app.digitalisation_bundles import shipment_alert, shipment_alerts
from tests import test_digitalisation_bundles as fixtures


class DigitalisationAlertsTest(unittest.TestCase):
    setUpBase = fixtures.DigitalisationBundlesTest.setUpBase
    setUp = fixtures.DigitalisationBundlesTest.setUp
    tearDown = fixtures.DigitalisationBundlesTest.tearDown
    peer = fixtures.DigitalisationBundlesTest.peer
    state = fixtures.DigitalisationBundlesTest.state
    post = fixtures.DigitalisationBundlesTest.post
    create = fixtures.DigitalisationBundlesTest.create

    def bundle(self, due):
        result = self.create()
        bundle = db.session.get(m.DigitalisationBundle, result['id'])
        bundle.shipment_date = due
        db.session.commit()
        return bundle

    def test_business_days_weekend_holidays_and_midnight_boundaries(self):
        bundle = self.bundle(date(2026,11,30))
        self.assertIsNone(shipment_alert(bundle,date(2026,11,24)))
        for day,color in [(25,'green'),(26,'green'),(27,'yellow'),(28,'yellow'),(29,'yellow'),(30,'red')]:
            self.assertEqual(shipment_alert(bundle,date(2026,11,day))['color'],color)
        self.assertIn('today',shipment_alert(bundle,date(2026,11,30))['message'])
        self.assertTrue(shipment_alert(bundle,date(2026,12,1))['overdue'])
        bundle.shipment_date=date(2026,12,9)
        self.assertIsNone(shipment_alert(bundle,date(2026,12,1)))
        self.assertEqual(shipment_alert(bundle,date(2026,12,2))['color'],'green')
        for day in [4,5,6,7,8]:
            self.assertEqual(shipment_alert(bundle,date(2026,12,day))['color'],'yellow')

    def test_order_date_changes_and_shipped_deleted_removal(self):
        first=self.bundle(date(2026,11,27))
        second_data=self.create([self.peer_record.id])
        second=db.session.get(m.DigitalisationBundle,second_data['id'])
        second.shipment_date=date(2026,11,26);db.session.commit()
        self.assertEqual([item['id'] for item in shipment_alerts(2026,date(2026,11,29))],[second.id,first.id])
        second.shipment_date=date(2026,11,30);db.session.commit()
        self.assertEqual([item['id'] for item in shipment_alerts(2026,date(2026,11,29))],[first.id,second.id])
        first.shipped_at=datetime(2026,11,29);second.deleted=True;db.session.commit()
        self.assertEqual(shipment_alerts(2026,date(2026,11,29)),[])

    def test_alert_api_and_department_actions_include_empty_bundles_once(self):
        bundle=self.bundle(date(2026,11,30))
        with patch('app.return_package.local_today',return_value=date(2026,11,29)):
            response=self.client.get(self.url+'/alerts?year=2026')
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json['alerts'][0]['color'],'yellow')
            self.assertIn('open_digitalisation=',response.json['alerts'][0]['href'])
        from app.routes import department_my_actions, filter_department_my_actions
        with self.app.test_request_context(), patch('app.routes.current_action_department',return_value='LOGISTICS'):
            rows=department_my_actions([],[],None,{},today=date(2026,11,29),year=2026)
            reminders=[row for row in rows if row['section']=='digitalisation_shipment']
            self.assertEqual(len(reminders),1)
            self.assertEqual(len(filter_department_my_actions(reminders,query='D1-26')),1)
            m.DigitalisationBundleSession.query.filter_by(bundle_id=bundle.id).delete();db.session.commit()
            rows=department_my_actions([],[],None,{},today=date(2026,12,1),year=2026)
            self.assertEqual(len(rows),1)
            self.assertTrue(rows[0]['overdue'])
        with self.app.test_request_context(), patch('app.routes.current_action_department',return_value='ADMIN'):
            self.assertFalse(any(row['section']=='digitalisation_shipment' for row in department_my_actions([],[],None,{},today=date(2026,11,29),year=2026)))

    def test_post_controls_and_my_actions_render_and_deep_link(self):
        self.bundle(date(2026,11,30))
        with patch('app.return_package.local_today',return_value=date(2026,11,29)), patch('app.routes.pre_session_control_tower_today',return_value=date(2026,11,29)), patch('app.routes.current_action_department',return_value='LOGISTICS'):
            response=self.client.get('/pre-session-control-tower?view=post&session_year=2026')
            self.assertEqual(response.status_code,200)
            self.assertIn('dsa-alert dsa-yellow',response.get_data(as_text=True))
            response=self.client.get('/my-actions?session_year=2026&actions_section=digitalisation_shipment')
            self.assertEqual(response.status_code,200)
            self.assertIn('data-my-action-section="digitalisation_shipment"',response.get_data(as_text=True))
            self.assertIn('open_digitalisation=',response.get_data(as_text=True))
            m.DigitalisationBundleSession.query.delete();db.session.commit()
            response=self.client.get('/my-actions?session_year=2026&actions_section=digitalisation_shipment')
            self.assertEqual(response.status_code,200)
            self.assertIn('Bundle D1-26',response.get_data(as_text=True))

    def test_management_general_bundling_action_starts_in_post_controls(self):
        from app.routes import department_my_actions
        def pending(day):
            return [row for row in department_my_actions([],[],None,{},today=day,year=2026) if row['section']=='digitalisation_bundling']
        with self.app.test_request_context(), patch('app.routes.current_action_department',return_value='MANAGEMENT'):
            self.assertEqual(pending(date(2026,11,9)),[])
            rows=pending(date(2026,11,10))
            self.assertEqual(len(rows),1)
            self.assertEqual(rows[0]['description'],'Complete digitalisation bundling')
            self.create()
            self.assertEqual(pending(date(2026,11,10)),[])
            self.assertEqual(len(pending(date(2026,12,10))),1)
            self.create([self.peer_record.id])
            self.assertEqual(pending(date(2026,12,10)),[])
            m.DigitalisationBundleSession.query.delete();db.session.commit()
            self.assertEqual(len(pending(date(2026,12,10))),1)
        with patch('app.routes.pre_session_control_tower_today',return_value=date(2026,12,10)), patch('app.routes.current_action_department',return_value='MANAGEMENT'):
            response=self.client.get('/my-actions?session_year=2026&actions_section=digitalisation_bundling')
            self.assertEqual(response.status_code,200)
            html=response.get_data(as_text=True)
            self.assertEqual(html.count('data-my-action-section="digitalisation_bundling"'),1)
            self.assertIn('Complete digitalisation bundling',html)
            self.assertIn('open_digitalisation=all',html)

    def test_post_controls_assignment_tags(self):
        with patch('app.post_attendance.local_today',return_value=date(2026,12,11)):
            html=self.client.get('/pre-session-control-tower?view=post&session_year=2026').get_data(as_text=True)
            self.assertIn(f'data-post-digitalisation="{self.record.id}">Unassigned to Digitalisation bundle</span>',html)
            bundle=self.create()
            html=self.client.get('/pre-session-control-tower?view=post&session_year=2026').get_data(as_text=True)
            self.assertIn(f'data-post-digitalisation="{self.record.id}">D1-26</span>',html)
            self.assertIn(f'data-post-digitalisation="{self.peer_record.id}">Unassigned to Digitalisation bundle</span>',html)
            self.post('remove',bundle_id=bundle['id'],ids=[self.record.id])
            html=self.client.get('/pre-session-control-tower?view=post&session_year=2026').get_data(as_text=True)
            self.assertIn(f'data-post-digitalisation="{self.record.id}">Unassigned to Digitalisation bundle</span>',html)
