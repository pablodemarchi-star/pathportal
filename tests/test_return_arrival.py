import json
import unittest
from datetime import date, timedelta, datetime, timezone
from app import db, models as m
from app.final_checks import return_configuration_complete, final_checks_state
from app.return_arrival import reconcile
from tests import test_staff_portal_logistics as fixtures

class ReturnArrivalTest(unittest.TestCase):
    setUpBase = fixtures.StaffPortalLogisticsTest.setUp
    tearDown = fixtures.StaffPortalLogisticsTest.tearDown

    def setUp(self):
        self.setUpBase()
        self.record.session_date = date(2026,11,10)
        self.assignment = m.ExamSessionSupervisorAssignment(exam_session_id=self.record.id,team_member_id=self.person.id,
            participation_status='Confirmed',is_shipment_recipient=True)
        db.session.add(self.assignment);db.session.commit()
        self.control = m.ExamSessionSinapsisControl.query.filter_by(exam_session_id=self.record.id).one()
        self.control.return_materials_method='location_drop_off'
        self.control.return_drop_off_address_url='https://example.com/return'
        db.session.commit()

    def save(self,value,record=None,csrf='test'):
        return self.client.post(f'/pre-session-control-tower/sessions/{(record or self.record).id}/return-estimated-arrival',
            data={'csrf_token':csrf,'estimated_arrival_date':value})

    def peer(self, when, control=True):
        peer=m.ExamSession(exam_session_name='Combined date peer',category='Path School',status='Pending',session_date=when,
            shifts='Morning',modules='Speaking',format='Onsite')
        db.session.add(peer);db.session.flush()
        other=None
        if control:
            other=m.ExamSessionSinapsisControl(exam_session_id=peer.id,status='Not reviewed',return_materials_method='location_drop_off',return_drop_off_address_url='https://example.com/peer')
            db.session.add(other)
        self.control.return_materials_method='combined_location_drop_off'
        self.control.combined_return_drop_off_address_url='https://example.com/combined'
        self.control.combined_return_session_ids_json=json.dumps([peer.id])
        db.session.commit()
        return peer,other

    def test_missing_date_reopens_previously_completed_return_and_preserves_configuration(self):
        self.control.return_completed_at=datetime.now(timezone.utc)
        db.session.commit()
        self.assertIsNone(self.control.return_completed_at)
        self.assertFalse(return_configuration_complete(self.record,self.control))
        state=final_checks_state(self.record,today=date(2026,11,1))
        self.assertEqual(state['progress'],'in_progress')
        self.assertFalse(state['return_complete'])
        response=self.save('10/11/2026')
        self.assertEqual(response.status_code,200,response.json)
        self.assertTrue(response.json['arrival']['complete'])
        self.assertTrue(return_configuration_complete(self.record,self.control))
        self.assertEqual(self.control.return_drop_off_address_url,'https://example.com/return')
        self.assertIsNotNone(self.control.return_completed_at)

    def test_strict_dates_bounds_and_invalid_dates_do_not_overwrite_saved_value(self):
        self.assertEqual(self.save('31/12/2026').status_code,200)
        for value in ['09/11/2026','01/01/2027','10/11/2025','31/11/2026','29/02/2026','2026-11-11','1/12/2026','', '10/11/2026extra']:
            with self.subTest(value=value):
                self.assertEqual(self.save(value).status_code,400)
                self.assertEqual(self.control.return_estimated_arrival_date,date(2026,12,31))
        self.assertEqual(self.save('10/11/2026',csrf='bad').status_code,403)

    def test_combined_dates_replicate_even_to_different_recipient_and_validate_latest_session(self):
        peer,other=self.peer(date(2026,12,1))
        self.assertEqual(self.save('30/11/2026').status_code,400)
        result=self.save('01/12/2026')
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(set(result.json['arrival']['session_ids']),{self.record.id,peer.id})
        self.assertEqual(other.return_estimated_arrival_date,date(2026,12,1))
        self.assertEqual(other.return_materials_method,'location_drop_off')
        self.assertEqual(other.return_drop_off_address_url,'https://example.com/peer')
        self.assertEqual(other.combined_return_session_ids,[])

    def test_cross_year_combination_has_no_valid_date(self):
        self.peer(date(2027,1,1))
        result=self.save('31/12/2026')
        self.assertEqual(result.status_code,400)
        self.assertIn('same year',result.json['error'])
        self.assertIsNone(self.control.return_estimated_arrival_date)

    def test_creates_peer_date_record_and_transitive_groups_share_one_date(self):
        peer,_=self.peer(date(2026,11,12),control=False)
        third=m.ExamSession(exam_session_name='Third',category='Path School',status='Pending',session_date=date(2026,11,20),shifts='Morning',modules='Speaking',format='Onsite')
        db.session.add(third);db.session.flush()
        extra=m.ExamSessionSinapsisControl(exam_session_id=third.id,status='Not reviewed',return_materials_method='combined_dispatch',combined_return_session_ids_json=json.dumps([peer.id]))
        db.session.add(extra);db.session.commit()
        self.assertEqual(self.save('19/11/2026').status_code,400)
        result=self.save('20/11/2026')
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(set(result.json['arrival']['session_ids']),{self.record.id,peer.id,third.id})
        self.assertEqual(m.ExamSessionSinapsisControl.query.filter_by(exam_session_id=peer.id).one().return_estimated_arrival_date,date(2026,11,20))
        self.assertEqual(extra.return_estimated_arrival_date,date(2026,11,20))

    def test_changing_combination_inherits_valid_date_and_clears_incompatible_date(self):
        self.save('15/11/2026')
        peer,other=self.peer(date(2026,11,14))
        reconcile(self.record,self.control);db.session.commit()
        self.assertEqual(other.return_estimated_arrival_date,date(2026,11,15))
        peer.session_date=date(2026,11,18)
        reconcile(self.record,self.control);db.session.commit()
        self.assertIsNone(self.control.return_estimated_arrival_date)
        self.assertIsNone(other.return_estimated_arrival_date)

    def test_online_formats_are_excluded_and_recipient_confirmation_is_required(self):
        for format_name in ['Online','Online at exam centre']:
            self.record.format=format_name;db.session.commit()
            self.assertEqual(self.save('10/11/2026').status_code,400)
        self.record.format='Onsite';self.assignment.participation_status='Pending';db.session.commit()
        self.assertEqual(self.save('10/11/2026').status_code,403)

    def test_schema_upgrade_reopens_only_onsite_and_does_not_invent_dates(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from sqlalchemy import create_engine, inspect, text
        from sqlalchemy.orm import Session
        from app.schema_migrations import migrate_final_checks_workflow
        engine=create_engine('sqlite:///:memory:')
        with Session(engine) as unit:
            unit.execute(text('CREATE TABLE exam_session (id INTEGER PRIMARY KEY, format TEXT, session_date DATE)'))
            unit.execute(text('CREATE TABLE exam_session_sinapsis_control (id INTEGER PRIMARY KEY, exam_session_id INTEGER, return_completed_at DATETIME, return_shipping_label_id TEXT, return_recipient_confirmed_on DATE)'))
            unit.execute(text("INSERT INTO exam_session VALUES (1,'Onsite','2026-11-10'),(2,'Online','2026-11-10'),(3,'Online at exam centre','2026-11-10')"))
            unit.execute(text("INSERT INTO exam_session_sinapsis_control (id,exam_session_id,return_completed_at) VALUES (1,1,'2026-11-01'),(2,2,'2026-11-01'),(3,3,'2026-11-01')"))
            unit.commit()
            with patch('app.schema_migrations.db',SimpleNamespace(engine=engine,session=unit)):
                migrate_final_checks_workflow()
                self.assertIn('return_estimated_arrival_date',{col['name'] for col in inspect(engine).get_columns('exam_session_sinapsis_control')})
                rows=unit.execute(text('SELECT exam_session_id,return_completed_at,return_estimated_arrival_date FROM exam_session_sinapsis_control ORDER BY id')).all()
                self.assertIsNone(rows[0].return_completed_at)
                self.assertTrue(rows[1].return_completed_at)
                self.assertTrue(rows[2].return_completed_at)
                self.assertTrue(all(row.return_estimated_arrival_date is None for row in rows))
                migrate_final_checks_workflow()
        engine.dispose()

    def test_modal_renders_compact_required_date_next_to_instructions(self):
        html=self.client.get(f'/pre-session-control-tower?session_year=2026&view=sessions&session_modal={self.record.id}&open_schedule_modal={self.record.id}&sinapsis_only=1').get_data(as_text=True)
        self.assertIn('Estimated arrival date:',html)
        self.assertIn('placeholder="dd/mm/yyyy" maxlength="10" required',html)
        self.assertIn('class="return-instructions-tools"',html)
        self.assertLess(html.index('data-return-instructions-open'),html.index('Estimated arrival date:'))
