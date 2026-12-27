"""Public celebrations expose only released, bilingual session/institution branding."""
import io
import json
from datetime import date
from html.parser import HTMLParser
from PIL import Image
from app import db, models as m
from tests import test_online_results as fixtures
from tests import test_results_communication as onsite_fixtures


class ResultsCelebrationTest(fixtures.OnlineResultsTest):
    def setUp(self):
        super().setUp()
        db.session.add_all([
            m.ExamSessionJourneyShare(exam_session_id=self.record.id,audience='public',token='candidate-results'),
            m.ExamSessionJourneyShare(exam_session_id=self.record.id,audience='external_public',token='external-results'),
            m.ExamSessionJourneyShare(exam_session_id=self.record.id,audience='external',token='external-private')])
        self.institution=m.ExamFeedbackInstitution(exam_session_id=self.record.id,name='Instituto Horizonte',active=True)
        self.other_institution=m.ExamFeedbackInstitution(exam_session_id=self.record.id,name='Other school',active=True)
        db.session.add_all([self.institution,self.other_institution]);db.session.commit()
        self.url='/exam-results/candidate-results'

    def release(self):
        self.login(self.manager);self.marked('Completed');self.ok('moderate')
        self.login(self.admin);self.ok('release')

    def payload(self,response):
        class Data(HTMLParser):
            def __init__(self):super().__init__();self.active=False;self.value=''
            def handle_starttag(self,tag,attrs):
                if tag=='script' and dict(attrs).get('id')=='celebration-data':self.active=True
            def handle_data(self,value):
                if self.active:self.value+=value
            def handle_endtag(self,tag):
                if tag=='script':self.active=False
        parsed=Data();parsed.feed(response.get_data(as_text=True));return json.loads(parsed.value)

    def test_only_release_unlocks_public_animation_status_and_poster(self):
        self.assertEqual(self.client.get(self.url).status_code,404)
        self.marked('Completed');self.ok('moderate')
        for suffix in ('','/status','/poster.png'):
            response=self.client.get(self.url+suffix)
            self.assertEqual(response.status_code,404)
            self.assertNotIn(self.record.exam_session_name,response.get_data(as_text=True))
        self.login(self.admin);self.ok('release')
        page=self.client.get(self.url+'?lang=es');self.assertEqual(page.status_code,200)
        data=self.payload(page)
        self.assertEqual(data['language'],'es');self.assertEqual(data['session_name'],self.record.exam_session_name)
        self.assertEqual(data['copy']['title'],'¡Felicitaciones!')
        self.assertEqual(data['institution_name'],'')
        self.assertNotIn(self.share.token,page.get_data(as_text=True))
        self.assertNotIn('absence_documentation_folder',page.get_data(as_text=True))
        self.assertEqual(page.headers['Cache-Control'],'private, no-store')
        self.assertEqual(page.headers['Referrer-Policy'],'no-referrer')
        self.assertEqual(self.client.get(self.url+'/status').json,dict(ok=True))
        self.assertTrue(data['poster_url'].endswith('poster.png?lang=es'))

    def test_external_institution_names_are_validated_and_language_is_preserved(self):
        self.release()
        url=f'/exam-results/external-results?institution=f-{self.institution.id}'
        page=self.client.get(url+'&lang=en');self.assertEqual(page.status_code,200)
        data=self.payload(page)
        self.assertEqual(data['institution_name'],'Instituto Horizonte')
        self.assertEqual(data['copy']['title'],'Congratulations!')
        self.assertIn(f'institution=f-{self.institution.id}',data['share_url'])
        self.assertIn('lang=en',data['share_url'])
        self.assertNotIn('Other school',page.get_data(as_text=True))
        self.assertEqual(self.client.get('/exam-results/external-results').status_code,404)
        self.assertEqual(self.client.get('/exam-results/external-results?institution=f-999999').status_code,404)
        self.assertEqual(self.client.get(self.url+f'?institution=f-{self.institution.id}').status_code,404)
        self.assertEqual(self.client.get('/exam-results/'+self.share.token).status_code,404,'Private journey tokens cannot be shared as celebrations')
        self.institution.active=False;db.session.commit()
        self.assertEqual(self.client.get(url).status_code,404)

    def test_reopening_and_revoked_links_remove_access_without_losing_history(self):
        self.release();self.assertEqual(self.client.get(self.url).status_code,200)
        self.ok('reopen_release',confirmed='1')
        for suffix in ('','/poster.png','/status'):self.assertEqual(self.client.get(self.url+suffix).status_code,404)
        self.ok('release');self.assertEqual(self.client.get(self.url).status_code,200)
        share=m.ExamSessionJourneyShare.query.filter_by(token='candidate-results').one()
        share.is_enabled=False;db.session.commit()
        self.assertEqual(self.client.get(self.url).status_code,410)
        share.is_enabled=True;db.session.commit()
        self.login(self.manager);self.marked('In progress',confirmed='1')
        self.assertEqual(self.client.get(self.url).status_code,404)

    def test_journey_button_follows_language_and_external_names(self):
        private=f'/path-session-journey/{self.share.token}/institution'
        page=self.client.get(private+'?lang=es')
        self.assertEqual(page.status_code,200)
        self.assertIn('La felicitación se habilitará',page.get_data(as_text=True))
        self.assertNotIn('/exam-results/candidate-results',page.get_data(as_text=True))
        self.release()
        page=self.client.get(private+'?lang=es')
        self.assertIn('/exam-results/candidate-results?lang=es',page.get_data(as_text=True))
        self.assertIn('Abrir felicitación',page.get_data(as_text=True))
        page=self.client.get('/path-session-journey/external-private/external?lang=en')
        self.assertEqual(page.status_code,200)
        self.assertIn('Instituto Horizonte',page.get_data(as_text=True))
        self.assertIn(f'institution=f-{self.institution.id}',page.get_data(as_text=True))
        self.assertIn('external-results',page.get_data(as_text=True))

    def test_concat_release_is_required_for_every_format(self):
        peer=self.new_session('Online centre',date(2026,11,17),'Online at exam centre')
        peer.concat_session_ids=json.dumps([self.record.id]);db.session.commit()
        self.marked('Completed');self.assertEqual(self.command('moderate').status_code,409)
        self.assertEqual(self.client.get(self.url).status_code,404)
        self.marked('Completed',peer);self.ok('moderate')
        self.login(self.admin);self.ok('release',record=peer)
        self.assertEqual(self.client.get(self.url).status_code,200)
        self.login(self.manager);self.marked('Pending',peer,confirmed='1')
        self.assertEqual(self.client.get(self.url).status_code,404)

    def test_matching_vertical_poster_is_downloadable_without_script(self):
        self.record.exam_session_name='<script>alert(1)</script> A very long exam session name';db.session.commit()
        self.release()
        response=self.client.get(self.url+'/poster.png?lang=es')
        self.assertEqual(response.status_code,200);self.assertEqual(response.mimetype,'image/png')
        self.assertEqual(Image.open(io.BytesIO(response.data)).size,(720,1280))
        page=self.client.get(self.url+'?lang=es')
        self.assertNotIn('<script>alert(1)</script>',page.get_data(as_text=True))
        self.assertEqual(self.payload(page)['session_name'],self.record.exam_session_name)


for name in dir(fixtures.OnlineResultsTest):
    if name.startswith('test_') and name not in vars(ResultsCelebrationTest):
        setattr(ResultsCelebrationTest,name,None)


class OnsiteResultsCelebrationTest(onsite_fixtures.ResultsCommunicationTest):
    def test_onsite_uses_release_and_invalidates_on_marking_regression(self):
        db.session.add(m.ExamSessionJourneyShare(exam_session_id=self.record.id,audience='public',token='onsite-results'))
        db.session.commit()
        url='/exam-results/onsite-results'
        self.assertEqual(self.client.get(url).status_code,404)
        self.ok('moderate');self.assertEqual(self.client.get(url).status_code,404)
        self.login(self.admin);self.ok('release')
        self.assertEqual(self.client.get(url+'?lang=en').status_code,200)
        self.rows[0].marking_status='In progress';db.session.commit()
        self.assertEqual(self.client.get(url).status_code,404)


for name in dir(onsite_fixtures.ResultsCommunicationTest):
    if name.startswith('test_') and name not in vars(OnsiteResultsCelebrationTest):
        setattr(OnsiteResultsCelebrationTest,name,None)
