"""Shared moderation/notification, actual role checks and transactional invalidation."""
import json
from datetime import date
from unittest.mock import patch
from app import db, models as m
from tests.test_session_results import SessionResultsTest


class ResultsCommunicationTest(SessionResultsTest):
    # Inherit fixture helpers, not the base test cases.
    def setUp(self):
        super().setUp()
        self.prepare();self.ship()
        self.rows=m.DigitalisationProcessRow.query.filter_by(bundle_id=self.bundle_id).all()
        for row in self.rows:row.marking_status='Completed';row.status='Completed in Sinapsis'
        self.manager=self.user('Management')
        self.admin=self.user('Admin')
        self.other=self.user('Logistics')
        self.superadmin=self.user('Admin',True)
        self.share=m.ExamSessionJourneyShare(exam_session_id=self.record.id,audience='institution',token='results-main')
        db.session.add(self.share);db.session.commit()
        self.login(self.manager)

    def user(self,department,superadmin=False):
        name=department+(' super' if superadmin else '')
        user=m.User(full_name=name,email=name.replace(' ','-')+'@example.test',department=department,password_hash='test',is_superadmin=superadmin)
        db.session.add(user);db.session.flush()
        db.session.add(m.UserMenuPermission(user_id=user.id,menu_key='pre_session_control_tower',can_view=True,can_edit=True))
        return user

    def login(self,user):
        with self.client.session_transaction() as identity:
            identity.update(user=user.full_name,user_id=user.id,user_email=user.email,user_department=user.department,csrf_token='test')

    def detail(self,record=None):
        response=self.client.get(f'/pre-session-control-tower/post/sessions/{(record or self.record).id}/results')
        self.assertEqual(response.status_code,200,response.get_data(as_text=True))
        return response.json['state']

    def command(self,action,record=None,**extra):
        record=record or self.record
        flow=self.detail(record)['communication']
        data=dict(action=action,csrf_token='test',revision=str(flow['revision']),signature=flow['signature']);data.update(extra)
        return self.client.post(f'/pre-session-control-tower/post/sessions/{record.id}/results/communication',data=data)

    def ok(self,action,**extra):
        response=self.command(action,**extra)
        self.assertEqual(response.status_code,200,response.get_data(as_text=True))
        return response.json['state']['communication']

    def add_peer(self):
        peer=m.ExamSession(exam_session_name='Second exam',category='Path School',status='Pending',session_date=date(2026,11,16),format='Onsite',concat_session_ids=json.dumps([self.record.id]))
        db.session.add(peer);db.session.flush()
        db.session.add(m.DigitalisationBundleSession(exam_session_id=peer.id,bundle_id=self.bundle_id))
        snapshot=dict(json.loads(self.rows[0].snapshot));snapshot['name']=peer.exam_session_name
        row=m.DigitalisationProcessRow(id='peer-row',bundle_id=self.bundle_id,exam_session_id=peer.id,module_group='rw',snapshot=json.dumps(snapshot),marking_status='Completed',status='Pending')
        db.session.add_all([row,m.ExamSessionJourneyShare(exam_session_id=peer.id,audience='institution',token='results-peer'),
            m.AttendanceInstitution(exam_session_id=peer.id,name='  '+self.institution.name.upper()+' ',is_main=False)])
        db.session.commit()
        return peer,row

    def test_roles_csrf_and_sequential_completion(self):
        state=self.detail();flow=state['communication']
        self.assertEqual(state['gate'],'UNBLOCKED');self.assertTrue(state['enabled'])
        self.assertTrue(flow['permissions']['moderate']);self.assertFalse(flow['permissions']['notify'])
        self.assertEqual(self.command('complete_notifications').status_code,403)
        self.assertEqual(self.command('moderate',csrf_token='bad').status_code,400)
        self.login(self.admin)
        self.assertEqual(self.command('moderate').status_code,403)
        self.assertEqual(self.command('message_sent',institution=flow['institutions'][0]['key'],checked='1').status_code,409)
        self.login(self.other);self.assertEqual(self.command('moderate').status_code,403)
        self.login(self.manager);flow=self.ok('moderate')
        self.assertTrue(flow['moderated']);self.assertEqual(flow['department'],'ADMIN')
        self.assertEqual(self.command('release').status_code,403)
        self.login(self.admin)
        self.assertEqual(self.command('complete_notifications').status_code,409)
        self.assertEqual(self.command('message_sent',institution=flow['institutions'][0]['key'],checked='1').status_code,409)
        flow=self.ok('release');self.assertTrue(flow['released'])
        key=flow['institutions'][0]['key']
        flow=self.ok('message_sent',institution=key,checked='1');self.assertEqual(flow['status'],'In progress')
        self.assertEqual(flow['institutions'][0]['sent_record']['actor'],'Admin <Admin@example.test>')
        flow=self.ok('complete_notifications');self.assertEqual(flow['status'],'Completed');self.assertEqual(flow['department'],'')
        self.assertEqual(self.command('message_sent',institution=key,checked='0').status_code,409)
        self.assertEqual(self.command('reopen_notifications').status_code,409)
        flow=self.ok('reopen_notifications',confirmed='1');self.assertEqual(flow['status'],'Not started')
        self.assertTrue(flow['released'])
        self.assertTrue(flow['moderated']);self.assertFalse(any(i['sent'] for i in flow['institutions']))
        self.login(self.manager);flow=self.ok('reopen_moderation',confirmed='1');self.assertFalse(flow['moderated'])
        self.assertTrue(any(e['action']=='Moderation completed' and e['actor'].startswith('Management') for e in flow['history']))
        self.assertTrue(any(e['action']=='Workflow reset' for e in flow['history']))

    def test_concat_gate_shared_deduplication_messages_and_reset(self):
        peer,row=self.add_peer()
        state=self.detail();self.assertEqual(state['gate'],'SEMI-UNBLOCKED');self.assertFalse(state['communication']['enabled'])
        self.assertEqual(self.command('moderate').status_code,409)
        row.status='Completed in Sinapsis';db.session.commit()
        state=self.detail();self.assertEqual(state['gate'],'UNBLOCKED')
        flow=self.ok('moderate',record=peer)
        self.assertTrue(self.detail()['communication']['moderated'])
        institutions=flow['institutions'];self.assertEqual(len(institutions),2)
        main=next(i for i in institutions if i['key']==self.institution.name.casefold())
        self.assertEqual(len(main['sessions']),2)
        self.assertIn('las sesiones',main['message']);self.assertIn('Second exam',main['message'])
        self.assertIn('results-main',main['message']);self.assertIn('results-peer',main['message'])
        other=next(i for i in institutions if i['key']!=main['key'])
        self.assertEqual(len(other['sessions']),1);self.assertNotIn('results-main',other['message'])
        self.login(self.admin)
        self.ok('release',record=peer)
        self.assertTrue(self.detail()['communication']['released'])
        self.ok('message_sent',institution=main['key'],checked='1')
        self.assertFalse(self.detail()['communication']['can_complete'])
        self.assertEqual(self.command('complete_notifications').status_code,409)
        self.ok('message_sent',institution=other['key'],checked='1')
        flow=self.ok('complete_notifications');self.assertTrue(self.detail(peer)['communication']['completed'])
        # The prerequisite reset must survive regression and recompletion without an intervening GET.
        row.status='Pending';db.session.commit()
        row.status='Completed in Sinapsis';db.session.commit()
        flow=self.detail()['communication'];self.assertFalse(flow['moderated']);self.assertFalse(flow['completed']);self.assertFalse(flow['released'])
        self.assertFalse(any(i['sent'] for i in flow['institutions']))
        self.assertTrue(any(e['action']=='Workflow reset' for e in flow['history']))
        self.login(self.manager);self.ok('moderate')
        # Editing redundant links without changing the group must preserve its completed work.
        self.record.concat_session_ids=json.dumps([peer.id]);db.session.commit()
        self.assertTrue(self.detail()['communication']['moderated'])
        self.record.concat_session_ids='[]';db.session.commit()
        self.assertTrue(self.detail()['communication']['moderated'])
        from app.routes import confirm_concat_shared_folder_changes
        with self.app.test_request_context(method='POST',data={'check_concat_folder_changes':'1'}):
            warning=confirm_concat_shared_folder_changes({'concat_session_ids':[],'contact_points':[]},peer)
            self.assertTrue(warning.json['requires_confirmation'])
            self.assertIn('reset results moderation',warning.json['message'])
        peer.concat_session_ids='[]';db.session.commit()
        flow=self.detail(peer)['communication'];self.assertFalse(flow['moderated'])
        self.assertTrue(flow['history'],'Group changes retain the previous audit history')
        # Rejoining a previously completed group cannot resurrect its old marks.
        peer.concat_session_ids=json.dumps([self.record.id]);db.session.commit()
        self.assertFalse(self.detail()['communication']['moderated'])

    def test_superadmin_and_stale_revision_and_view_only(self):
        self.login(self.superadmin);old=self.detail()['communication']
        self.ok('moderate')
        self.assertEqual(self.command('reopen_moderation',confirmed='1',revision=str(old['revision'])).status_code,409)
        key=self.detail()['communication']['institutions'][0]['key']
        self.ok('release')
        self.ok('message_sent',institution=key,checked='1');self.ok('complete_notifications')
        self.ok('reopen_moderation',confirmed='1')
        self.login(self.admin)
        permission=m.UserMenuPermission.query.filter_by(user_id=self.admin.id,menu_key='pre_session_control_tower').one()
        permission.can_edit=False;db.session.commit()
        self.assertEqual(self.command('message_sent',institution=key,checked='1').status_code,403)
        self.admin.is_active=False;db.session.commit()
        self.assertFalse(self.detail()['communication']['permissions']['notify'])

    def test_release_gate_permissions_stale_writes_reopening_and_audit(self):
        self.login(self.admin)
        self.assertEqual(self.command('release').status_code,409)
        self.login(self.manager);self.ok('moderate')
        self.assertEqual(self.command('release').status_code,403)
        self.login(self.other)
        self.assertEqual(self.command('release').status_code,403)
        self.login(self.admin)
        permission=m.UserMenuPermission.query.filter_by(user_id=self.admin.id,menu_key='pre_session_control_tower').one()
        permission.can_edit=False;db.session.commit()
        self.assertEqual(self.command('release').status_code,403)
        permission.can_edit=True;db.session.commit()
        self.assertEqual(self.command('release',csrf_token='bad').status_code,400)
        before=self.detail()['communication']
        self.assertFalse(before['released'])
        self.assertEqual(self.command('complete_notifications').status_code,409)
        flow=self.ok('release');self.assertTrue(flow['released'])
        self.assertEqual(self.detail()['status'],'In progress')
        self.assertEqual(self.command('release').status_code,409)
        self.assertEqual(self.command('reopen_release',confirmed='1',revision=before['revision']).status_code,409)
        key=flow['institutions'][0]['key']
        self.ok('message_sent',institution=key,checked='1');self.ok('complete_notifications')
        self.assertEqual(self.command('reopen_release').status_code,409)
        flow=self.ok('reopen_release',confirmed='1')
        self.assertTrue(flow['moderated']);self.assertFalse(flow['released']);self.assertFalse(flow['completed'])
        self.assertFalse(any(item['sent'] for item in flow['institutions']))
        self.assertEqual(self.detail()['status'],'In progress')
        self.assertEqual(self.command('message_sent',institution=key,checked='1').status_code,409)
        self.assertTrue(any(event['action']=='Results release reopened' for event in flow['history']))
        self.assertTrue(any(event['action']=='Results release completed' and event['actor'].startswith('Admin') for event in flow['history']))
        self.login(self.superadmin);self.ok('release')
        self.ok('reopen_moderation',confirmed='1')
        self.assertFalse(self.detail()['communication']['released'])

    def test_actions_table_my_actions_and_missing_links(self):
        from app.routes import department_my_actions
        def tasks(department):
            with self.app.test_request_context(),patch('app.routes.current_action_department',return_value=department):
                return [r for r in department_my_actions([],[],None,{},year=2026) if r['section']=='results']
        self.assertEqual(len(tasks('MANAGEMENT')),1);self.assertEqual(tasks('ADMIN'),[])
        peer,row=self.add_peer();row.status='Completed in Sinapsis';db.session.commit()
        self.assertEqual(len(tasks('MANAGEMENT')),1,'One task per concatenated group')
        self.ok('moderate')
        self.assertEqual(tasks('MANAGEMENT'),[]);self.assertEqual(len(tasks('ADMIN')),1)
        from app.results_communication import RELEASE_ACTION
        self.assertEqual(tasks('ADMIN')[0]['description'],RELEASE_ACTION)
        self.login(self.admin);self.ok('release')
        self.assertEqual(tasks('ADMIN')[0]['description'],'Notify the institution that the exam results for this session are now available.')
        self.login(self.admin)
        menu=self.client.get('/my-actions?session_year=2026&actions_section=results')
        self.assertEqual(menu.status_code,200);self.assertIn(b'open_results=',menu.data)
        self.assertEqual(menu.get_data(as_text=True).count('data-my-action-section="results"'),1)
        page=self.client.get('/pre-session-control-tower?view=post&session_year=2026')
        self.assertIn(b'data-results-communication-department="ADMIN"',page.data)
        self.assertIn(b'Notify the institution that the exam results for this session are now available.',page.data)
        for share in m.ExamSessionJourneyShare.query.all():share.is_enabled=False
        db.session.commit()
        flow=self.detail()['communication'];self.assertTrue(all(not i['message'] for i in flow['institutions']))
        self.assertEqual(self.command('message_sent',institution=flow['institutions'][0]['key'],checked='1').status_code,409)


# Helpers are inherited, but base tests require the unprepared base fixture.
for name in list(vars(SessionResultsTest)):
    if name.startswith('test_') and name not in vars(ResultsCommunicationTest):
        setattr(ResultsCommunicationTest,name,None)
