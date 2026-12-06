import unittest
from unittest.mock import patch
from flask import Response
from app import db, models as m
from tests import test_announcements as fixtures


class AnnouncementPlaybackTest(unittest.TestCase):
    setUpBase=fixtures.AnnouncementsTest.setUpBase
    tearDownBase=fixtures.AnnouncementsTest.tearDownBase
    api=fixtures.AnnouncementsTest.api
    http=fixtures.AnnouncementsTest.http
    tearDown=fixtures.AnnouncementsTest.tearDown
    assign=fixtures.AnnouncementsTest.assign
    post=fixtures.AnnouncementsTest.post
    enable=fixtures.AnnouncementsTest.enable
    save=fixtures.AnnouncementsTest.save

    def setUp(self):
        fixtures.AnnouncementsTest.setUp(self)
        self.enable();self.save();self.post('ready')
        self.audio=m.ExamSessionAnnouncement.query.one()
        self.management=self.url.replace('/announcements','/announcement-device')
        self.base=f'/my-exam-sessions/{self.share.token}/sessions/{self.record.id}/announcement-playback'
        self.device='a'*64
        self.other=m.AcademicStaff(full_name='Other Examiner',status='Active',roles='Examiner')
        db.session.add(self.other);db.session.commit()
        self.other_assignment,self.other_share=self.assign('examiner',person=self.other,token='playback-other')
        self.other_base=self.base.replace(self.share.token,self.other_share.token)
        self.assertEqual(self.client.post(self.management,data=dict(csrf_token='test',revision='0',owner_ref=str(self.person.id))).status_code,200)

    def command(self,action,other=False,**fields):
        return self.client.post(self.other_base if other else self.base,data=dict(csrf_token='test',device=self.device,action=action,**fields))

    def state(self):return self.client.get(self.base+'?device='+self.device).json

    def permit(self):return self.command('permissions',id=self.audio.id,revision=self.state()['permissions_revision'],staff=[str(self.other.id)])

    def test_confirmed_owner_controls_visibility_and_only_one_device_can_claim(self):
        self.assertEqual(self.client.get(self.other_base).status_code,404)
        self.assertEqual(self.command('claim').status_code,200)
        self.assertTrue(self.state()['own_device'])
        response=self.client.post(self.base,data=dict(csrf_token='test',action='claim',device='b'*64))
        self.assertEqual(response.status_code,409)
        self.assertEqual(self.permit().status_code,200)
        remote=self.client.get(self.other_base).json
        self.assertFalse(remote['responsible']);self.assertEqual(remote['announcements'][0]['audio_url'],'')
        for action in ['pause','resume','stop','claim','release','heartbeat','permissions','started','ended','failed']:
            self.assertEqual(self.command(action,other=True).status_code,403)
        self.other_assignment.participation_status='Pending';db.session.commit()
        self.assertEqual(self.client.get(self.other_base).status_code,404)

    def test_playing_blocks_new_requests_and_paused_audio_can_be_replaced(self):
        self.command('claim');self.permit()
        key='command-000000000001'
        self.assertEqual(self.command('play',other=True,id=self.audio.id,command=key).status_code,200)
        self.assertEqual(self.state()['status'],'loading')
        self.assertEqual(self.command('play',other=True,id=self.audio.id,command=key).status_code,200)
        self.assertEqual(self.command('play',other=True,id=self.audio.id,command='command-000000000002').status_code,409)
        self.assertEqual(self.command('started',command=key).status_code,200)
        blocked=self.command('play',other=True,id=self.audio.id,command='command-000000000099')
        self.assertEqual(blocked.status_code,409)
        self.assertEqual(blocked.json['error'],'Please wait until it finishes or is stopped.')
        self.assertEqual(blocked.json['playback_status'],'playing')
        self.assertEqual(self.command('pause',command=key).status_code,200)
        self.assertEqual(self.state()['status'],'paused')
        self.assertEqual(self.command('play',other=True,id=self.audio.id,command='command-000000000003').status_code,200)
        self.assertEqual(self.command('resume',command=key).status_code,409)
        key='command-000000000003'
        self.assertEqual(self.command('started',command=key).status_code,200)
        self.assertEqual(self.command('ended',command='stale-command-id').status_code,409)
        self.assertEqual(self.command('ended',command=key).status_code,200)
        self.assertEqual(self.state()['status'],'idle')
        self.assertEqual(self.command('play',other=True,id=self.audio.id,command='command-000000000004').status_code,200)

    def test_audio_is_streamed_only_to_active_owner_device_and_authorized_track(self):
        self.command('claim');self.permit()
        url=f'/my-exam-sessions/{self.share.token}/sessions/{self.record.id}/announcements/{self.audio.id}/audio'
        self.assertEqual(self.client.get(url+'?device='+self.device).status_code,403)
        self.command('play',id=self.audio.id,command='command-000000000001')
        self.assertEqual(self.client.get(url).status_code,400)
        self.assertEqual(self.client.get(url+'?device='+'b'*64).status_code,409)
        self.assertEqual(self.client.get(url.replace(self.share.token,self.other_share.token)+'?device='+self.device).status_code,403)
        with patch('app.announcements.stream_document',return_value=Response(b'audio',mimetype='audio/mpeg')):
            self.assertEqual(self.client.get(url+'?device='+self.device).status_code,200)
        self.command('stop',command='command-000000000001')
        self.assertEqual(self.client.get(url+'?device='+self.device).status_code,403)

    def test_disconnect_expiry_and_reassignment_invalidate_old_device(self):
        self.command('claim');self.permit()
        with patch('app.announcement_playback.now',return_value=9999999999):
            self.assertFalse(self.state()['online'])
            self.assertEqual(self.command('play',other=True,id=self.audio.id,command='command-000000000001').status_code,409)
            self.assertEqual(self.command('heartbeat').status_code,409)
        revision=self.client.get(self.management).json['revision']
        response=self.client.post(self.management,data=dict(csrf_token='test',revision=revision,owner_ref=str(self.other.id)))
        self.assertEqual(response.status_code,200)
        self.assertEqual(self.command('heartbeat').status_code,404)
        remote=self.client.get(self.other_base).json
        self.assertTrue(remote['responsible']);self.assertFalse(remote['online']);self.assertEqual(remote['permissions'],{})
        self.assertEqual(self.command('claim',other=True).status_code,409)
        with patch('app.announcement_playback.now',return_value=9999999999):
            self.assertEqual(self.command('claim',other=True).status_code,200)

    def test_permissions_revoke_access_and_invalid_revision_or_csrf_cannot_write(self):
        self.command('claim');self.permit()
        self.assertEqual(self.command('permissions',id=self.audio.id,revision='0',staff=[str(self.other.id)]).status_code,409)
        self.assertEqual(self.client.post(self.base,data=dict(action='stop',device=self.device)).status_code,403)
        self.assertEqual(self.command('permissions',id=self.audio.id,revision=self.state()['permissions_revision'],staff=[]).status_code,200)
        self.assertEqual(self.command('play',other=True,id=self.audio.id,command='command-000000000001').status_code,404)
        public=self.app.test_client()
        self.assertEqual(public.post(self.management,data={}).status_code,302)

    def test_only_management_can_assign_responsible_person(self):
        with patch('app.routes.current_user_audit_department',return_value='LOGISTICS'):
            self.assertFalse(self.client.get(self.management).json['can_edit'])
            response=self.client.post(self.management,data=dict(csrf_token='test',revision=self.state()['revision'],owner_ref=str(self.other.id)))
            self.assertEqual(response.status_code,403)

    def test_heartbeats_do_not_conflict_with_staff_permissions(self):
        self.command('claim')
        revision=self.state()['permissions_revision']
        self.assertEqual(self.command('heartbeat').status_code,200)
        response=self.command('permissions',id=self.audio.id,revision=revision,staff=[str(self.other.id)])
        self.assertEqual(response.status_code,200)
        self.assertEqual(self.client.get(self.other_base).status_code,200)

    def test_device_lease_tolerates_a_brief_mobile_network_delay(self):
        with patch('app.announcement_playback.now',return_value=1000):
            self.assertEqual(self.command('claim').status_code,200)
        with patch('app.announcement_playback.now',return_value=1015):
            self.assertTrue(self.state()['online'])
            self.assertEqual(self.command('heartbeat').status_code,200)
        with patch('app.announcement_playback.now',return_value=1046):
            self.assertFalse(self.state()['online'])

    def test_device_report_releases_finished_audio_without_completion_notification(self):
        self.command('claim')
        key='command-000000000001'
        self.command('play',id=self.audio.id,command=key)
        self.command('started',command=key)
        self.assertEqual(self.state()['status'],'playing')
        response=self.command('heartbeat',command=key,device_state='idle')
        self.assertEqual(response.status_code,200)
        self.assertEqual(self.state()['status'],'idle')
        self.assertEqual(self.command('play',id=self.audio.id,command='command-000000000002').status_code,200)

    def test_device_report_preserves_unseen_requests_and_intentionally_paused_audio(self):
        self.command('claim')
        key='command-000000000001'
        self.command('play',id=self.audio.id,command=key)
        self.command('heartbeat',command='older-command',device_state='idle')
        self.assertEqual(self.state()['status'],'loading')
        self.command('heartbeat',command=key,device_state='loading')
        self.assertEqual(self.state()['status'],'loading')
        self.command('started',command=key);self.command('pause',command=key)
        self.command('heartbeat',command=key,device_state='idle')
        self.assertEqual(self.state()['status'],'paused')
        self.assertEqual(self.command('play',id=self.audio.id,command='command-000000000002').status_code,200)
