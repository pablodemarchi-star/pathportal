"""Global Confirmed-only counts, stable destination years and read-only access."""
import json
import unittest
from datetime import date, datetime, timezone
from sqlalchemy import event
from app import db, models as m
from app import post_attendance as attendance
from app.attendance_rescheduling_summary import consolidated_counts
from tests import test_post_attendance as fixtures


class ReschedulingSummaryTest(unittest.TestCase):
    setUpBase = fixtures.PostAttendanceTest.setUp
    tearDown = fixtures.PostAttendanceTest.tearDown
    new_session = fixtures.PostAttendanceTest.new_session
    fake_upload = fixtures.PostAttendanceTest.fake_upload
    url = '/pre-session-control-tower/post/attendance/rescheduling-summary'

    def setUp(self):
        self.setUpBase()
        self.summary_url = type(self).url
        self.target = self.new_session('Rescheduled online',date(2026,12,26),'Online')
        db.session.commit()

    def seed(self, number, origin=None, exam='B2 Competency', modules=None, status='Confirmed', target=None, approved=None, requested=''):
        origin = origin or self.record
        institution = attendance.main_institution(origin,True)
        row=m.AbsenceCandidate(exam_session_id=origin.id,institution_id=institution.id,
            number=number,number_key=number.strip().casefold(),name='PRIVATE CANDIDATE NAME',exam=exam,
            absent_modules=json.dumps(modules if modules is not None else ['Listening and speaking']),
            review_status=status,approved=status=='Confirmed' if approved is None else approved,
            rescheduled_for=str(self.target.id) if target is None else target,requested_rescheduled_for=requested)
        db.session.add(row);db.session.commit();return row

    def group(self, key=None):
        groups=consolidated_counts()['groups']
        return next(group for group in groups if group['key']==key) if key else groups[0]

    def test_all_formats_and_origin_years_are_consolidated_and_only_status_confirmed_counts(self):
        online=self.new_session('Online origin',date(2026,11,15),'Online')
        centre=self.new_session('Centre origin',date(2025,11,15),'Online at exam centre');db.session.commit()
        self.seed('001')
        self.seed('002',origin=online)
        self.seed('003',origin=centre,approved=False)
        self.seed('004',status='Pending',approved=True)
        self.seed('005',origin=online,status='Declined',approved=True)
        result=self.client.get(self.summary_url+'?session_year=2027&format=Onsite')
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.json['scope'],'all_origin_sessions')
        group=result.json['groups'][0]
        self.assertEqual(group['total'],3)
        self.assertEqual(group['format'],'Online')
        self.assertEqual(group['date'],'2026-12-26')
        self.assertEqual(group['levels'][0]['module_counts']['Listening and speaking'],3)
        self.assertNotIn('PRIVATE CANDIDATE NAME',result.text)

    def test_repeat_candidate_numbers_merge_sources_and_union_modules_without_double_counting(self):
        other=self.new_session('Second origin',date(2026,11,14));db.session.commit()
        self.seed(' AB001 ',modules=['Listening and speaking','Listening and speaking'])
        self.seed('ab001',origin=other,modules=['Reading and writing','Listening and speaking'])
        group=self.group()
        self.assertEqual(group['total'],1)
        self.assertEqual(group['levels'][0]['total'],1)
        self.assertEqual(group['module_totals'],{'Listening and speaking':1,'Reading and writing':1})

    def test_unique_totals_are_not_sums_of_level_or_module_cells(self):
        other=self.new_session('Second origin',date(2026,11,14));db.session.commit()
        self.seed('001',exam='A2 Preliminary',modules=['Reading and writing'])
        self.seed('001',origin=other,exam='B2 Competency',modules=['Reading and writing','Listening and speaking'])
        group=self.group()
        self.assertEqual(group['total'],1)
        self.assertEqual(sum(level['total'] for level in group['levels']),2)
        self.assertEqual(group['module_totals']['Reading and writing'],1)

    def test_next_year_periods_are_based_on_each_origin_year_not_the_current_year(self):
        old=self.new_session('Previous year source',date(2025,11,10));db.session.commit()
        self.seed('001',target='next_july_online')
        self.seed('002',origin=old,target='next_july_online')
        self.seed('003',target='next_novdec_online')
        self.seed('004',target='next_novdec_onsite')
        groups=consolidated_counts()['groups']
        self.assertEqual(len(groups),4)
        self.assertEqual([group['name'] for group in groups],['July 2026','July 2027','November/December 2027','November/December 2027'])
        self.assertEqual({group['format'] for group in groups},{'Online','Onsite'})
        self.assertTrue(all(group['date_pending'] and group['total']==1 for group in groups))

    def test_sinapsis_pending_and_completed_candidates_are_both_counted(self):
        pending=self.seed('001')
        sent=self.seed('002')
        sent.sinapsis_updated_at=datetime(2026,11,18,tzinfo=timezone.utc)
        sent.sinapsis_updated_by='PRIVATE ADMIN';db.session.commit()
        self.assertIsNone(pending.sinapsis_updated_at)
        self.assertEqual(self.group()['total'],2)

    def test_destination_fallbacks_and_missing_details_are_visible_not_silently_dropped(self):
        self.seed('001',target='',requested='next_novdec_onsite',exam='',modules=[])
        unknown=self.seed('002',target='999999')
        unselected=self.seed('003',target='')
        unknown.absent_modules='invalid json';db.session.commit()
        groups=consolidated_counts()['groups']
        self.assertEqual(sum(group['total'] for group in groups),3)
        self.assertEqual(self.group('period:2027:next_novdec_onsite')['levels'][0]['level'],'Level not recorded')
        self.assertEqual(self.group('unavailable:999999')['modules'],['Modules not recorded'])
        self.assertEqual(self.group('unselected')['total'],1)

    def test_actual_and_tentative_destinations_remain_distinct_and_past_destinations_are_retained(self):
        past=self.new_session('Rescheduled past',date(2025,12,20),'Online at exam centre');db.session.commit()
        self.seed('001',target=str(past.id))
        self.seed('002',target='next_july_online')
        self.assertEqual(len(consolidated_counts()['groups']),2)
        group=self.group(f'session:{past.id}')
        self.assertEqual(group['format'],'Online at exam centre')
        self.assertEqual(group['date'],'2025-12-20')

    def test_counts_refresh_after_review_destination_or_module_changes(self):
        item=self.seed('PRIVATE-NUMBER-001')
        self.assertEqual(self.group()['total'],1)
        item.review_status='Declined';db.session.commit()
        self.assertEqual(consolidated_counts()['groups'],[])
        item.review_status='Confirmed';item.rescheduled_for='next_july_online'
        item.absent_modules='["Speaking"]';db.session.commit()
        response=self.client.get(self.summary_url)
        self.assertEqual(response.json['groups'][0]['name'],'July 2027')
        self.assertEqual(response.json['groups'][0]['module_totals'],{'Speaking':1})
        self.assertNotIn('PRIVATE-NUMBER-001',response.text)

    def test_endpoint_is_get_only_and_does_not_create_controls_events_or_change_candidates(self):
        self.seed('001')
        before=(m.PostAttendance.query.count(),m.AttendanceEvent.query.count(),m.AbsenceCandidate.query.count())
        writes=[]
        def record(conn,cursor,statement,*args):
            if statement.lstrip().upper().startswith(('INSERT','UPDATE','DELETE')):writes.append(statement)
        event.listen(db.engine,'before_cursor_execute',record)
        try:response=self.client.get(self.summary_url)
        finally:event.remove(db.engine,'before_cursor_execute',record)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.headers['Cache-Control'],'private, no-store')
        self.assertEqual(writes,[])
        self.assertEqual(before,(m.PostAttendance.query.count(),m.AttendanceEvent.query.count(),m.AbsenceCandidate.query.count()))
        self.assertEqual(self.client.post(self.summary_url).status_code,405)

    def test_permission_view_only_and_anonymous(self):
        self.assertEqual(self.app.test_client().get(self.summary_url).status_code,302)
        user=m.User(full_name='Summary Reader',email='reader-summary@example.test',is_active=True,is_superadmin=False,department='Admin',password_hash='test')
        db.session.add(user);db.session.commit()
        reader=self.app.test_client()
        with reader.session_transaction() as state:state.update(user=user.full_name,user_id=user.id,user_email=user.email,user_department=user.department)
        permission=m.UserMenuPermission(user_id=user.id,menu_key='pre_session_control_tower',can_view=False,can_edit=False)
        db.session.add(permission);db.session.commit()
        self.assertEqual(reader.get(self.summary_url).status_code,403)
        self.assertEqual(reader.get(self.pdf_url()).status_code,403)
        permission.can_view=True;db.session.commit()
        response=reader.get(self.summary_url)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json['groups'],[])
        candidate=self.seed('view-only-pdf');self.mark_sinapsis(candidate)
        self.assertEqual(reader.get(self.pdf_url()).status_code,200)

    def test_icon_and_dialog_are_available_for_every_format_and_for_empty_lists(self):
        for format_name in ['Onsite','Online','Online at exam centre']:
            self.record.format=format_name;db.session.commit()
            route='/pre-session-control-tower' if format_name=='Onsite' else '/pre-online-session-control-tower'
            response=self.client.get(route+'?view=post&session_year=2026')
            self.assertEqual(response.status_code,200)
            self.assertIn('data-rescheduling-summary-open',response.text)
            self.assertIn('data-rescheduling-summary-body',response.text)
            self.assertIn('All origin sessions, years and formats',response.text)
            self.assertIn('js/attendance_rescheduling_summary.js',response.text)

    def test_fixed_query_batches(self):
        for i in range(12):self.seed(f'{i:03}')
        queries=[]
        def record(conn,cursor,statement,*args):queries.append(statement)
        event.listen(db.engine,'before_cursor_execute',record)
        try:result=consolidated_counts()
        finally:event.remove(db.engine,'before_cursor_execute',record)
        self.assertEqual(result['groups'][0]['total'],12)
        self.assertEqual(len(queries),2)

    def mark_sinapsis(self, row, considerations='Quiet room and a short break between modules.'):
        row.rescheduling_considerations=considerations
        row.sinapsis_updated_at=datetime(2026,11,19,12,tzinfo=timezone.utc)
        row.sinapsis_fingerprint=attendance.rescheduling_fingerprint(row)
        db.session.commit()

    def pdf_url(self,key=None):
        from urllib.parse import urlencode
        return '/pre-session-control-tower/post/attendance/rescheduling-considerations.pdf?'+urlencode({'destination':key or f'session:{self.target.id}'})

    def test_pdf_blocks_until_every_source_confirmation_is_current_and_becomes_stale_on_changes(self):
        first=self.seed('001')
        other=self.new_session('Another source',date(2025,11,17),'Online');db.session.commit()
        second=self.seed('002',origin=other)
        self.mark_sinapsis(first)
        self.assertEqual(self.group()['pending_sinapsis'],1)
        self.assertFalse(self.group()['pdf_available'])
        response=self.client.get(self.pdf_url())
        self.assertEqual(response.status_code,409)
        self.assertIn('All candidates must be rescheduled in Sinapsis',response.json['error'])
        self.mark_sinapsis(second)
        self.assertTrue(self.group()['pdf_available'])
        self.assertEqual(self.client.get(self.pdf_url()).status_code,200)
        second.rescheduling_considerations='Changed since confirmation';db.session.commit()
        self.assertFalse(self.group()['pdf_available'])
        self.assertEqual(self.client.get(self.pdf_url()).status_code,409)

    def test_pdf_portrait_content_columns_and_duplicate_sources_merge_without_losing_notes(self):
        from io import BytesIO
        from pypdf import PdfReader
        first=self.seed('AB001',modules=['Listening and speaking'])
        first.name='María López';first.institution_name='Colegio del Sur'
        self.mark_sinapsis(first,'Quiet room <required> & extra time.')
        origin=self.new_session('Other origin',date(2025,11,17),'Online');db.session.commit()
        duplicate=self.seed('ab001',origin=origin,modules=['Reading and writing'])
        duplicate.name=first.name;duplicate.institution_name=first.institution_name
        self.mark_sinapsis(duplicate,'Seat near the front.')
        excluded=self.seed('099',status='Declined')
        response=self.client.get(self.pdf_url())
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.mimetype,'application/pdf')
        self.assertEqual(response.headers['Cache-Control'],'private, no-store')
        self.assertIn('attachment;',response.headers['Content-Disposition'])
        reader=PdfReader(BytesIO(response.data));self.assertEqual(len(reader.pages),1)
        self.assertLess(float(reader.pages[0].mediabox.width),float(reader.pages[0].mediabox.height))
        text=' '.join(' '.join(page.extract_text() for page in reader.pages).split())
        for value in [self.target.exam_session_name,'Candidate','number','full name','Institution','Absent modules','Considerations',
                      'María López','Colegio del Sur','Listening and','Reading and','Quiet room <required> & extra','Seat near the front.']:
            self.assertIn(value,text)
        self.assertEqual(text.count('AB001'),1)
        self.assertNotIn('099',text)

    def test_period_pdf_groups_by_origin_year_and_download_endpoint_requires_view_access(self):
        first=self.seed('001',target='next_july_online');self.mark_sinapsis(first)
        old=self.new_session('Prior year',date(2025,11,17),'Online');db.session.commit()
        self.seed('002',origin=old,target='next_july_online')
        from io import BytesIO
        from pypdf import PdfReader
        response=self.client.get(self.pdf_url('period:2027:next_july_online'))
        self.assertEqual(response.status_code,200)
        text=PdfReader(BytesIO(response.data)).pages[0].extract_text()
        self.assertIn('July 2027',text);self.assertIn('Date to be confirmed',text)
        self.assertEqual(self.client.get(self.pdf_url('period:2026:next_july_online')).status_code,409)
        self.assertEqual(self.app.test_client().get(self.pdf_url()).status_code,302)
        self.assertEqual(self.client.get(self.pdf_url('unknown:bad')).status_code,404)
        self.assertEqual(self.client.post(self.pdf_url()).status_code,405)

    def test_pdf_long_considerations_split_safely_and_repeat_column_headers(self):
        from app.attendance_rescheduling_pdf import build_pdf
        from io import BytesIO
        from pypdf import PdfReader
        info=dict(name='A long examination session title for rescheduled candidates',date='2026-12-26',format='Online')
        rows=[dict(number='001',names=['Candidate One'],institutions=['School'],modules={'Speaking'},
                   considerations=['Useful guidance. '*600+'END OF CONSIDERATIONS']),
              dict(number='002',names=['Candidate Two'],institutions=['School'],modules={'Speaking'},considerations=[])]
        result=build_pdf(info,rows)
        reader=PdfReader(BytesIO(result));self.assertGreater(len(reader.pages),1)
        texts=[page.extract_text() for page in reader.pages]
        self.assertEqual(len(reader.get_fields()),2, 'Only one checkbox per candidate, including split rows')
        self.assertIn('END OF CONSIDERATIONS',' '.join(' '.join(texts).split()))
        self.assertIn('No additional considerations','\n'.join(texts))
        for page,text in zip(reader.pages,texts):
            self.assertIn('Considerations',text)
            self.assertLess(float(page.mediabox.width),float(page.mediabox.height))


    def test_pdf_checkboxes_are_independent_local_fields_and_can_be_saved(self):
        from io import BytesIO
        import fitz
        from pypdf import PdfReader
        from app.attendance_rescheduling_pdf import build_pdf
        info=dict(name='Review checklist',date='2026-12-26',format='Online')
        rows=[dict(number=str(index),names=[f'Candidate {index}'],institutions=['School'],modules={'Speaking'},
                   considerations=['Consider this adjustment.']) for index in range(1,55)]
        data=build_pdf(info,rows)
        reader=PdfReader(BytesIO(data));fields=reader.get_fields()
        self.assertEqual(len(fields),54)
        self.assertNotIn('/OpenAction',reader.trailer['/Root'])
        self.assertNotIn('/AA',reader.trailer['/Root'])
        for field in fields.values():
            self.assertEqual(field['/FT'],'/Btn')
            self.assertEqual(field['/V'],'/Off')
            self.assertFalse(int(field.get('/Ff',0)) & 2, 'Checkboxes are optional')
            self.assertNotIn('/AA',field)
        widgets=[]
        for page in reader.pages:
            for ref in page.get('/Annots',[]):
                widget=ref.get_object();widgets.append(widget)
                self.assertNotIn('/A',widget);self.assertNotIn('/AA',widget)
                rect=widget['/Rect'];self.assertEqual(float(rect[2])-float(rect[0]),10)
        self.assertEqual(len(widgets),54)
        document=fitz.open(stream=data,filetype='pdf')
        page=document[0]
        first=next(page.widgets());first.field_value='Yes';first.update()
        saved=PdfReader(BytesIO(document.tobytes())).get_fields()
        self.assertEqual(saved['considerations_reviewed_1']['/V'],'/Yes')
        self.assertEqual(saved['considerations_reviewed_2']['/V'],'/Off')


if __name__=='__main__':unittest.main()
