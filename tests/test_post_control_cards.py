import unittest
from tests import test_post_attendance as fixtures
from app import db


class PostControlCardsTest(unittest.TestCase):
    setUp=fixtures.PostAttendanceTest.setUp
    tearDown=fixtures.PostAttendanceTest.tearDown
    new_session=fixtures.PostAttendanceTest.new_session
    fake_upload=fixtures.PostAttendanceTest.fake_upload

    def test_common_cards_support_both_towers_and_keep_existing_modal_selectors(self):
        page=self.client.get('/pre-session-control-tower?view=post&session_year=2026')
        self.assertEqual(page.status_code,200)
        for value in ['pc-table','js/post_control_cards.js','css/post_control_cards.css','data-attendance-open',
                      'data-return-package-open','data-results-open','data-completed-sections','data-total-sections',
                      'data-rescheduling-summary-open']:
            self.assertIn(value,page.get_data(as_text=True))
        self.record.format='Online';db.session.commit()
        online=self.client.get('/pre-online-session-control-tower?view=post&session_year=2026')
        self.assertEqual(online.status_code,200)
        self.assertIn(b'js/post_control_cards.js',online.data)
        self.assertIn(b'css/post_control_cards.css',online.data)
        self.assertIn(b'pc-table',online.data)
        self.assertIn(b'data-results-open',online.data)
        self.assertNotIn(b'data-return-package-open',online.data)
        self.assertIn(b'data-attendance-open',online.data)
