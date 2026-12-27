"""Online marking, shared results communication and Management actions."""
import json
from datetime import date
from unittest.mock import patch
from app import db, models as m
from tests import test_post_attendance as attendance_fixtures
from tests import test_results_communication as communication_fixtures


class OnlineResultsTest(attendance_fixtures.PostAttendanceTest):
    user = communication_fixtures.ResultsCommunicationTest.user
    login = communication_fixtures.ResultsCommunicationTest.login
    detail = communication_fixtures.ResultsCommunicationTest.detail
    command = communication_fixtures.ResultsCommunicationTest.command
    ok = communication_fixtures.ResultsCommunicationTest.ok

    def setUp(self):
        super().setUp()
        self.record.format = 'Online'
        self.record.digitalised_exams_url = 'https://drive.google.com/drive/folders/online-exams'
        self.manager = self.user('Management')
        self.admin = self.user('Admin')
        self.other = self.user('Logistics')
        self.superadmin = self.user('Admin', True)
        db.session.commit()
        self.login(self.manager)

    def marking(self, status, record=None, **extra):
        record = record or self.record
        data = dict(csrf_token='test', status=status, revision=self.detail(record)['marking']['revision'])
        data.update(extra)
        return self.client.post(f'/pre-session-control-tower/post/sessions/{record.id}/results/marking', data=data)

    def marked(self, status, record=None, **extra):
        response = self.marking(status, record, **extra)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return response.json['state']

    def tasks(self, department):
        from app.routes import department_my_actions
        with self.app.test_request_context(), patch('app.routes.current_action_department', return_value=department):
            return [row for row in department_my_actions([], [], None, {}, year=2026) if row['section'] == 'results']

    def test_defaults_both_formats_folder_and_post_controls(self):
        from html.parser import HTMLParser
        class ResultsButtons(HTMLParser):
            def __init__(self):super().__init__();self.buttons=[]
            def handle_starttag(self, tag, attrs):
                attrs=dict(attrs)
                if tag=='button' and 'data-results-open' in attrs:self.buttons.append(attrs)
        for format_name in ('Online', 'Online at exam centre'):
            self.record.format = format_name; db.session.commit()
            state = self.detail()
            self.assertTrue(state['online']); self.assertTrue(state['enabled'])
            self.assertEqual(state['marking']['status'], 'Pending')
            self.assertTrue(state['marking']['can_edit'])
            self.assertFalse(state['communication']['enabled'])
            self.assertEqual(state['bundle_url'], '')
            self.assertEqual(state['folder'], self.record.digitalised_exams_url)
            page = self.client.get('/pre-online-session-control-tower?view=post&session_year=2026')
            self.assertEqual(page.status_code, 200, page.get_data(as_text=True))
            self.assertIn(b'<th>Results</th>', page.data)
            self.assertNotIn(b'<th>Return package</th>', page.data)
            self.assertIn(b'data-results-marking-due="1"', page.data)
            self.assertIn(b'Complete marking for all session modules', page.data)
            parsed=ResultsButtons();parsed.feed(page.get_data(as_text=True))
            self.assertEqual(len(parsed.buttons),1);self.assertNotIn('disabled',parsed.buttons[0])
            self.assertIn(b'tower=online', page.data)
        self.assertEqual(m.OnlineResultsMarking.query.count(), 0, 'GETs must not create state')
        self.record.digitalised_exams_url = 'javascript:bad'; db.session.commit()
        self.assertEqual(self.detail()['folder'], '')
        self.marked('Completed')

    def test_management_roles_validation_csrf_concurrency_and_future_date(self):
        for user in (self.admin, self.other):
            self.login(user)
            self.assertFalse(self.detail()['marking']['can_edit'])
            self.assertEqual(self.marking('Completed').status_code, 403)
        self.login(self.manager)
        self.assertEqual(self.marking('Completed', csrf_token='bad').status_code, 400)
        self.assertEqual(self.marking('Invalid').status_code, 409)
        self.assertEqual(self.command('moderate').status_code, 409)
        state = self.marked('In progress')
        self.assertEqual(state['marking']['status'], 'In progress')
        self.assertFalse(state['communication']['enabled'])
        self.assertEqual(self.marking('Completed', revision=0).status_code, 409)
        self.login(self.superadmin)
        self.marked('Completed')
        self.assertEqual(self.marking('Pending').status_code, 409)
        self.marked('Pending', confirmed='1')
        self.login(self.manager)
        permission=m.UserMenuPermission.query.filter_by(user_id=self.manager.id,menu_key='pre_session_control_tower').one()
        permission.can_edit=False;db.session.commit()
        self.assertEqual(self.marking('In progress').status_code,403)
        permission.can_edit=True;db.session.commit()
        self.record.session_date=date(2026,11,19);db.session.commit()
        self.assertFalse(self.detail()['enabled'])
        self.assertEqual(self.marking('Completed').status_code,409)
        self.record.format='Onsite';db.session.commit()
        self.assertEqual(self.client.post(f'/pre-session-control-tower/post/sessions/{self.record.id}/results/marking',
            data=dict(csrf_token='test',status='Completed',revision='0')).status_code,404)

    def test_concat_moderation_notification_regression_and_history(self):
        peer=self.new_session('Online centre',date(2026,11,17),'Online at exam centre')
        peer.concat_session_ids=json.dumps([self.record.id])
        db.session.add(m.ExamSessionJourneyShare(exam_session_id=peer.id,audience='institution',token='online-peer'))
        db.session.commit()
        self.marked('Completed')
        self.assertEqual(self.detail()['status'],'In progress')
        self.assertFalse(self.detail()['communication']['enabled'])
        self.assertEqual(self.command('moderate').status_code,409)
        self.marked('Completed',peer)
        self.assertEqual(self.detail()['status'],'In progress')
        self.assertTrue(self.detail()['communication']['enabled'])
        self.ok('moderate',record=peer)
        self.assertEqual(self.detail()['status'],'In progress')
        self.login(self.admin)
        self.assertEqual(self.command('complete_notifications').status_code,409)
        self.ok('release',record=peer)
        self.assertTrue(self.detail()['communication']['released'])
        self.assertEqual(self.detail()['status'],'In progress')
        flow=self.detail()['communication']
        self.assertEqual(len(flow['institutions']),2)
        for institution in flow['institutions']:
            self.assertIn('Sinapsis',institution['message'])
            self.ok('message_sent',institution=institution['key'],checked='1')
        self.ok('complete_notifications')
        self.assertEqual(self.detail()['status'],'Completed')
        self.assertEqual(self.detail(peer)['status'],'Completed')
        self.assertTrue(self.detail(peer)['communication']['completed'])
        self.ok('reopen_notifications',confirmed='1')
        self.assertEqual(self.detail()['status'],'In progress')
        self.login(self.manager)
        self.assertEqual(self.marking('In progress',peer).status_code,409)
        self.marked('In progress',peer,confirmed='1')
        self.assertFalse(self.detail()['communication']['moderated'])
        self.assertFalse(self.detail()['communication']['released'])
        self.assertFalse(self.detail()['communication']['completed'])
        self.marked('Completed',peer)
        flow=self.detail()['communication']
        self.assertTrue(flow['enabled']);self.assertFalse(flow['moderated'])
        self.assertFalse(any(item['sent'] for item in flow['institutions']))
        self.assertTrue(any(event['action']=='Workflow reset' for event in flow['history']))
        history=self.detail(peer)['marking']['history']
        self.assertTrue(any(event['action']=='Marking reopened' for event in history))
        self.assertTrue(all(event['actor'].startswith('Management') for event in history))
        self.ok('moderate')
        peer.concat_session_ids='[]';db.session.commit()
        self.assertFalse(self.detail()['communication']['moderated'])
        self.assertTrue(self.detail(peer)['communication']['history'])

    def test_management_my_actions_transitions_and_online_deep_links(self):
        tasks=self.tasks('MANAGEMENT')
        self.assertEqual(len(tasks),1)
        self.assertEqual(tasks[0]['results_stage'],'Marking')
        self.assertIn('/pre-online-session-control-tower?',tasks[0]['url'])
        self.assertIn('open_results=',tasks[0]['url'])
        self.marked('In progress');self.assertEqual(len(self.tasks('MANAGEMENT')),1)
        self.marked('Completed')
        tasks=self.tasks('MANAGEMENT')
        self.assertEqual(len(tasks),1);self.assertIn('moderation',tasks[0]['description'])
        self.ok('moderate')
        self.assertEqual(self.tasks('MANAGEMENT'),[])
        self.assertEqual(len(self.tasks('ADMIN')),1)
        from app.results_communication import RELEASE_ACTION, NOTIFICATION_ACTION
        self.assertEqual(self.tasks('ADMIN')[0]['description'],RELEASE_ACTION)
        self.login(self.admin);self.ok('release')
        self.assertEqual(self.tasks('ADMIN')[0]['description'],NOTIFICATION_ACTION)
        self.ok('reopen_release',confirmed='1')
        self.assertEqual(self.tasks('ADMIN')[0]['description'],RELEASE_ACTION)
        self.login(self.manager)
        self.marked('Pending',confirmed='1')
        self.assertEqual(self.tasks('ADMIN'),[])
        self.assertEqual(self.tasks('MANAGEMENT')[0]['results_stage'],'Marking')
        page=self.client.get('/my-actions?session_year=2026&actions_section=results')
        self.assertEqual(page.status_code,200,page.get_data(as_text=True))
        self.assertIn(b'Marking',page.data);self.assertIn(b'open_results=',page.data)
        summary=self.client.get('/pre-session-control-tower/post/results-summary?year=2026&tower=online')
        self.assertEqual(summary.status_code,200)
        self.assertEqual(summary.json['summaries'][0]['marking_status'],'Pending')
        self.assertEqual(self.client.get('/pre-session-control-tower/post/results-summary?year=2026').json['summaries'],[])

    def test_future_concatenated_session_blocks_moderation(self):
        peer=self.new_session('Future online',date(2026,11,19),'Online')
        peer.concat_session_ids=json.dumps([self.record.id]);db.session.commit()
        self.marked('Completed')
        self.assertFalse(self.detail()['communication']['enabled'])
        self.assertEqual(self.command('moderate').status_code,409)


# Reuse fixture helpers without rerunning the Attendance test suite here.
for name in dir(attendance_fixtures.PostAttendanceTest):
    if name.startswith('test_') and name not in vars(OnlineResultsTest):
        setattr(OnlineResultsTest,name,None)
