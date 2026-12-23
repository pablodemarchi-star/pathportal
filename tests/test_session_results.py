import json
import unittest
from app import db, models as m
from app.results_tracking import next_action, pending_groups
from tests import test_digitalisation_process as fixtures


class SessionResultsTest(unittest.TestCase):
    setUpBase=fixtures.DigitalisationProcessTest.setUpBase
    setUp=fixtures.DigitalisationProcessTest.setUp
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
    add=fixtures.DigitalisationProcessTest.add
    prepare=fixtures.DigitalisationProcessTest.prepare
    ship=fixtures.DigitalisationProcessTest.ship

    def endpoint(self):
        return f'/pre-session-control-tower/post/sessions/{self.record.id}/results'

    def test_empty_states_folder_and_bundle_links_and_read_only_permissions(self):
        response=self.client.get(self.endpoint())
        self.assertEqual(response.status_code,200)
        state=response.json['state']
        self.assertEqual(state['rows'],[])
        self.assertIn('open_digitalisation_bundle=',state['bundle_url'])
        self.assertEqual(state['folder'],self.record.digitalised_exams_url)
        self.assertEqual(state['status'],'Pending')
        from datetime import date
        bundle=db.session.get(m.DigitalisationBundle,self.bundle_id)
        bundle.shipment_date=date(2026,1,1);db.session.commit()
        target=self.client.get(self.process+f'/data?year=2026&bundle_id={self.bundle_id}').json['state']
        self.assertTrue(any(item['id']==self.bundle_id for item in target['upcoming_bundles']))
        self.assertEqual(self.client.post(self.endpoint()).status_code,405)
        self.assertEqual(self.app.test_client().get(self.endpoint()).status_code,302)
        user=m.User(full_name='Results reader',email='results-reader@example.test',department='Admin',password_hash='test')
        db.session.add(user);db.session.flush()
        permission=m.UserMenuPermission(user_id=user.id,menu_key='pre_session_control_tower',can_view=False,can_edit=False)
        db.session.add(permission);db.session.commit()
        reader=self.app.test_client()
        with reader.session_transaction() as state:state.update(user=user.full_name,user_id=user.id,user_email=user.email,user_department='Admin')
        self.assertEqual(reader.get(self.endpoint()).status_code,403)
        permission.can_view=True;db.session.commit()
        self.assertEqual(reader.get(self.endpoint()).status_code,200)
        m.DigitalisationBundleSession.query.filter_by(exam_session_id=self.record.id).delete()
        self.record.digitalised_exams_url='javascript:bad';db.session.commit()
        state=self.client.get(self.endpoint()).json['state']
        self.assertEqual(state['bundle_url'],'');self.assertEqual(state['folder'],'')

    def test_six_messages_and_company_groups_match_the_agreed_workflow(self):
        states=[('Pending','Pending','NEXT ACTION','digitisation'),('In progress','Pending','ACTION IN PROGRESS','digitisation'),
            ('Partially completed','Pending','NEXT ACTION',''),('Completed','Pending','NEXT ACTION','results_file'),
            ('Completed','Completed','NEXT ACTION','sinapsis_upload'),('Completed','Completed in Sinapsis','PROCESS COMPLETED','')]
        rows=[]
        for index,(marking,results,title,kind) in enumerate(states):
            action=next_action(marking,results)
            self.assertEqual(action['title'],title);self.assertEqual(action['kind'],kind)
            rows.append(dict(id=str(index),name='Session',module='Reading and Writing',marking_status=marking,status=results))
        self.assertIn('and marking the closed-ended tasks.',next_action('Pending','Pending')['lead'])
        self.assertEqual(next_action('Partially completed','Pending')['owner'],'MANAGEMENT')
        groups=pending_groups(rows)
        self.assertEqual([group['key'] for group in groups],['digitisation','results_file','sinapsis_upload'])
        self.assertEqual([len(group['items']) for group in groups],[2,1,1])

    def test_results_are_sourced_from_process_and_management_tasks_are_grouped(self):
        self.prepare();self.assertEqual(self.ship().status_code,200)
        rows=m.DigitalisationProcessRow.query.filter_by(bundle_id=self.bundle_id).all()
        self.assertGreaterEqual(len(rows),2)
        for row in rows:row.marking_status='Partially completed'
        db.session.commit()
        result=self.client.get(self.endpoint())
        self.assertEqual(result.headers['Cache-Control'],'private, no-store')
        state=result.json['state']
        self.assertEqual(state['total'],len(rows));self.assertEqual(len(state['management_modules']),len(rows))
        for row in state['rows']:
            self.assertEqual(row['action']['owner'],'MANAGEMENT')
            self.assertNotIn('can_edit',row);self.assertNotIn('can_reopen',row)
        page=self.client.get('/pre-session-control-tower?view=post&session_year=2026')
        self.assertEqual(page.status_code,200)
        self.assertIn(b'<th>Results</th>',page.data);self.assertIn(b'data-results-marking-due="1"',page.data)
        self.assertIn(b'MANAGEMENT',page.data);self.assertIn(b'Proceed with open-ended task marking:',page.data)
        from app.routes import department_my_actions
        from unittest.mock import patch
        with self.app.test_request_context(),patch('app.routes.current_action_department',return_value='MANAGEMENT'):
            actions=[row for row in department_my_actions([],[],None,{},year=2026) if row['section']=='digitalisation_process']
        self.assertEqual(len(actions),1)
        for module in state['management_modules']:self.assertIn(module,actions[0]['description'])
        manager=m.User(full_name='Results Manager',email='results-manager@example.test',department='Management',password_hash='test',is_superadmin=True)
        db.session.add(manager);db.session.commit()
        with self.client.session_transaction() as identity:
            identity.update(user=manager.full_name,user_id=manager.id,user_email=manager.email,user_department='Management')
        menu=self.client.get('/my-actions?session_year=2026&actions_section=digitalisation_process')
        self.assertEqual(menu.status_code,200)
        self.assertEqual(menu.get_data(as_text=True).count('data-my-action-section="digitalisation_process"'),1)
        self.assertIn(b'open_digitalisation_process=',menu.data)
        for row in rows:row.marking_status='Completed';row.status='Completed in Sinapsis'
        db.session.commit()
        state=self.client.get(self.endpoint()).json['state']
        self.assertEqual(state['status'],'Completed');self.assertEqual(state['completed'],len(rows));self.assertEqual(state['management_modules'],[])
        for row in state['rows']:self.assertEqual(row['action']['title'],'PROCESS COMPLETED')
        online=self.client.get('/pre-online-session-control-tower?view=post&session_year=2026')
        self.assertNotIn(b'data-session-results',online.data)

    def test_process_groups_refresh_from_row_status_and_do_not_create_results_records(self):
        self.prepare();self.ship()
        before=m.DigitalisationProcessRow.query.count()
        data=self.client.get(self.process+'/data?year=2026').json['state']['bundles'][0]
        self.assertEqual(data['pending_actions'][0]['key'],'digitisation')
        for row in data['rows']:self.assertEqual(row['results_action']['kind'],'digitisation')
        for _ in range(2):self.client.get(self.endpoint())
        self.assertEqual(m.DigitalisationProcessRow.query.count(),before)


    def test_results_gate_tracks_both_status_columns_and_never_becomes_unblocked(self):
        self.prepare();self.ship()
        rows=m.DigitalisationProcessRow.query.filter_by(bundle_id=self.bundle_id).all()
        def states():
            detail=self.client.get(self.endpoint()).json['state']
            batch=self.client.get('/pre-session-control-tower/post/results-summary?year=2026')
            self.assertEqual(batch.status_code,200)
            self.assertEqual(batch.headers['Cache-Control'],'private, no-store')
            summary=next(item for item in batch.json['summaries'] if item['id']==self.record.id)
            self.assertEqual(detail['gate'],summary['gate'])
            self.assertEqual(detail['enabled'],summary['enabled'])
            return detail
        self.assertEqual(states()['gate'],'BLOCKED')
        for marking,results in [('In progress','Pending'),('Partially completed','Pending'),
                                ('Completed','Pending'),('Completed','Completed'),('Completed','Completed in Sinapsis')]:
            rows[0].marking_status=marking;rows[0].status=results;db.session.commit()
            state=states();self.assertEqual(state['gate'],'SEMI-UNBLOCKED');self.assertTrue(state['enabled'])
        for row in rows:row.marking_status='Completed';row.status='Completed in Sinapsis'
        db.session.commit()
        state=states();self.assertEqual(state['status'],'Completed');self.assertEqual(state['gate'],'SEMI-UNBLOCKED')
        for row in rows:row.marking_status='Pending';row.status='Pending'
        db.session.commit()
        self.assertFalse(states()['enabled'])
        page=self.client.get('/pre-session-control-tower?view=post&session_year=2026')
        from html.parser import HTMLParser
        class ResultsButtons(HTMLParser):
            def __init__(self):super().__init__();self.buttons=[]
            def handle_starttag(self,tag,attrs):
                data=dict(attrs)
                if tag=='button' and 'data-results-open' in data:self.buttons.append(data)
        parsed=ResultsButtons();parsed.feed(page.get_data(as_text=True))
        self.assertTrue(any('disabled' in button for button in parsed.buttons))
        rows[0].marking_status='Completed';db.session.commit()
        m.DigitalisationBundleSession.query.filter_by(exam_session_id=self.record.id).delete();db.session.commit()
        self.assertEqual(states()['gate'],'BLOCKED','A missing assignment cannot unlock Results from stale process rows')
