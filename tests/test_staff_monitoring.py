"""Individual attribution, automatic assessment, moderation isolation and branded PDF export."""
import json
import unittest
from datetime import date, datetime, timezone
from io import BytesIO
from unittest.mock import patch
from sqlalchemy import event
from app import db, models as m
from app.staff_monitoring import load_evidence, RATINGS
from tests import test_staff_session_report as fixtures
from tests import test_session_reports as reports


class StaffMonitoringTest(unittest.TestCase):
    setUpBase = fixtures.StaffSessionReportTest.setUp
    tearDown = fixtures.StaffSessionReportTest.tearDown
    admin_client = reports.SessionReportsTest.admin_client

    def setUp(self):
        self.setUpBase()
        clock = patch('app.staff_monitoring.datetime')
        self.clock = clock.start(); self.addCleanup(clock.stop)
        self.clock.now.return_value = datetime(2026, 12, 18, 17, tzinfo=timezone.utc)
        self.examiner = m.AcademicStaff(full_name='Elena Review', status='Active', roles='Examiner,RSG!', city='Mendoza')
        db.session.add(self.examiner); db.session.flush()
        db.session.add(m.ExamSessionExaminerAssignment(exam_session_id=self.record.id, team_member_id=self.examiner.id, participation_status='Confirmed'))
        self.report = m.StaffExamSessionReport(exam_session_id=self.record.id, submission_id=self.submission.id,
            schedule_outcome='There were no delays', author_name='Private evaluator', staff_assessments='[]')
        db.session.add(self.report); db.session.commit()
        self.admin, self.user = self.admin_client()
        self.url = f'/quality-control/staff-monitoring/{self.examiner.id}?period=2026'
        self.index = '/quality-control?tab=staff_monitoring&session_year=2026'

    def assessment(self, **values):
        criteria = dict(arrival='Early enough', attitude='Truly proactive', responsibilities='Fully understood',
                        staff_id='Worn', dress_code='Appropriate', language='English', overall='Remarkable')
        criteria.update(values)
        self.report.staff_assessments = json.dumps([dict(person_ref=str(self.examiner.id), name=self.examiner.full_name,
            role='Examiner', criteria=criteria, notes='RAW PRIVATE COMMENT: fue un desastre',
            comments={'responsibilities': 'RAW EXPLANATION FOR MODERATOR'})])
        db.session.commit()

    def data(self, member=None, period=2026):
        return load_evidence(period, member or self.examiner.id)[0]

    def form(self, data=None, **changes):
        data = data or self.data()
        report = data['generated']
        result = dict(csrf_token='test', revision=str(data['review'].revision if data['review'] else 0),
            source_signature=data['source_signature'], base='automatic', rating=report['rating'],
            overview=report['overview'], strengths='\n'.join(report['strengths']), priorities='\n'.join(report['priorities']),
            scope_note=report['scope_note'], internal_notes='PRIVATE MODERATION NOTE')
        for dimension in report['dimensions']:
            result['rating_' + dimension['key']] = dimension['rating']
            result['conclusion_' + dimension['key']] = dimension['conclusion']
        for index, item in enumerate(report['development_plan']):
            for key in ('focus','action','success'):
                result[f'plan_{key}_{index}'] = item[key]
        brief=report['pdf_brief']
        result.update(pdf_overview=brief['overview'],pdf_senior_context=brief.get('senior_context',''),pdf_strengths='\n'.join(brief['strengths']),pdf_priorities='\n'.join(brief['priorities']))
        for index,item in enumerate(brief['development_plan']):
            for key in ('focus','action','success'):result[f'pdf_plan_{key}_{index}']=item[key]
        if 'overview' in changes and 'pdf_overview' not in changes:
            result['pdf_overview']=changes['overview']
        result.update(changes)
        return result

    def session_assignment(self, name, year, format='Online', role='Examiner', status='Confirmed'):
        record=m.ExamSession(exam_session_name=name, category='Path School', status='Pending',
                             session_date=date(year, 11, 10), format=format)
        db.session.add(record); db.session.flush()
        model=m.ExamSessionExaminerAssignment if role=='Examiner' else m.ExamSessionSupervisorAssignment
        values=dict(exam_session_id=record.id, team_member_id=self.examiner.id, participation_status=status)
        if role=='Remote supervisor':values['is_remote']=True
        db.session.add(model(**values)); db.session.commit()
        return record

    def discrepancy(self, staff=None, status='In process', deleted=False):
        review=m.ReturnPackageReview(exam_session_id=self.record.id, module_group='ls')
        db.session.add(review); db.session.flush()
        item=m.ReturnPackageDiscrepancy(id='test-discrepancy', review_id=review.id, step_no=7,
            description='RAW DISCREPANCY: sealing failed', sinapsis_changes='No', staff_json=json.dumps(staff or [f'member:{self.examiner.id}']),
            notes='PRIVATE DISCREPANCY NOTE', status=status, deleted=deleted)
        db.session.add(item); db.session.commit()
        return item

    def test_active_roles_only_and_zero_session_members_are_visible(self):
        for name, status, roles in [('Inactive Person','Inactive','Examiner'),('Intern Person','Active','Intern'),
                                    ('New RSG','Active','RSG'),('New Supervisor','Active','Supervisor')]:
            db.session.add(m.AcademicStaff(full_name=name,status=status,roles=roles))
        db.session.commit()
        html=self.admin.get(self.index).text
        for name in ['Elena Review','New RSG','New Supervisor','Report Supervisor']:self.assertIn(name,html)
        for name in ['Inactive Person','Intern Person']:self.assertNotIn(name,html)
        self.assertIn('No confirmed past sessions',html)
        self.assertIn('Staff monitoring',self.admin.get('/quality-control?session_year=2026').text)

    def test_annual_history_counts_role_format_and_excludes_future_declined(self):
        self.session_assignment('Previous year',2025)
        self.session_assignment('Centre supervisor',2026,'Online at exam centre','Supervisor')
        self.session_assignment('Remote onsite',2026,'Onsite','Remote supervisor')
        self.session_assignment('Future',2027)
        self.session_assignment('Declined',2026,status='Declined')
        annual=self.data()['generated']
        self.assertEqual(annual['coverage']['total_sessions'],3)
        self.assertEqual({(r['role'],r['format'],r['count']) for r in annual['participation']},
                         {('Examiner','Onsite',1),('Supervisor','Online at exam centre',1),('Remote supervisor','Onsite',1)})
        self.assertEqual(self.data(period=0)['generated']['coverage']['total_sessions'],4)
        self.assertEqual(self.admin.get(self.index+'&period=all').status_code,200)

    def test_assessments_are_individual_and_no_report_is_not_a_bad_score(self):
        self.assessment(responsibilities='Made mistakes',overall='Unsatisfactory')
        self.assertEqual(self.data()['generated']['rating'],'significant')
        supervisor=self.data(self.person.id)['generated']
        self.assertEqual(supervisor['rating'],'insufficient')
        self.assertEqual(supervisor['coverage']['assessed_sessions'],0)
        self.assertNotIn('RAW PRIVATE',json.dumps(self.data()['generated']))
        self.assertIn('RAW PRIVATE',self.admin.get(self.url+'&mode=evidence').text)
        self.assertNotIn('RAW PRIVATE',self.admin.get(self.url).text)

    def test_no_discrepancies_does_not_imply_strong_and_positive_evidence_stays_visible(self):
        self.assertEqual(self.data()['generated']['rating'],'insufficient')
        self.assessment(responsibilities='Needed guidance',overall='Satisfactory')
        report=self.data()['generated']
        self.assertEqual(report['rating'],'improvement')
        self.assertTrue(report['strengths'])
        self.assertTrue(report['priorities'])
        self.assertTrue(report['development_plan'])

    def test_only_named_onsite_discrepancies_count_and_resolving_keeps_learning(self):
        item=self.discrepancy(staff=[f'member:{self.person.id}'])
        self.assertEqual(self.data()['generated']['coverage']['discrepancies'],0)
        item.staff_json=json.dumps([f'member:{self.examiner.id}']);db.session.commit()
        first=self.data()['generated']
        self.assertEqual(first['rating'],'improvement')
        self.assertEqual(first['coverage']['discrepancies'],1)
        self.assertNotIn('RAW DISCREPANCY',json.dumps(first))
        item.status='Resolved';db.session.commit()
        self.assertEqual(self.data()['generated']['rating'],'improvement')
        item.deleted=True;db.session.commit()
        self.assertEqual(self.data()['generated']['rating'],'insufficient')

    def test_general_institution_feedback_is_context_never_individual_blame(self):
        reports.SessionReportsTest.feedback(self)
        self.assertEqual(self.data()['generated']['rating'],'insufficient')
        evidence=self.data()['evidence']
        context=next(e for e in evidence if e['kind']=='institution_context')
        self.assertEqual(context['scores']['Overall experience with Path'],7)
        html=self.admin.get(self.url+'&mode=evidence').text
        self.assertIn('Not used to rate this person automatically',html)
        self.assertIn('Improve timing',html)
        self.assertNotIn('Improve timing',self.admin.get(self.url).text)

    def test_moderation_can_attribute_context_without_exporting_raw_comments(self):
        reports.SessionReportsTest.feedback(self)
        data=self.data();source=next(e for e in data['evidence'] if e['kind']=='institution_context')
        form=self.form(data,overview='Clearer candidate guidance should be a priority.',rating='improvement')
        form['finding_'+source['key']]='Candidate guidance needs to be more consistent during examination delivery.'
        form['dimension_'+source['key']]='institution'
        response=self.admin.post(self.url,data=form)
        self.assertEqual(response.status_code,302,response.text)
        saved=json.loads(m.StaffMonitoringReview.query.one().content_json)
        self.assertEqual(len(saved['findings']),1)
        self.assertNotIn('Improve timing',json.dumps(saved))
        html=self.admin.get(response.location).text
        self.assertIn('Candidate guidance needs',html)
        self.assertIn('Moderation history',html)

    def test_source_updates_preserve_moderated_words_flag_stale_and_block_pdf(self):
        self.assessment()
        response=self.admin.post(self.url,data=self.form(overview='MODERATED WORDING'))
        self.assertEqual(response.status_code,302,response.text)
        self.assessment(overall='Satisfactory')
        current=self.data()
        self.assertTrue(current['stale'])
        self.assertIn('MODERATED WORDING',current['review'].content_json)
        self.assertEqual(self.admin.get(self.url.split('?')[0]+'/pdf?period=2026').status_code,409)
        html=self.admin.get(self.url+'&mode=refresh').text
        self.assertIn('MODERATED WORDING',html)
        self.assertIn('New source evidence requires review',html)
        self.assertEqual(self.admin.post(self.url,data=self.form(current)).status_code,302)
        self.assertFalse(self.data()['stale'])
        self.assertEqual(m.StaffMonitoringHistory.query.count(),2)

    def test_optimistic_lock_stale_sources_csrf_and_validation(self):
        self.assessment()
        old=self.form()
        self.assertEqual(self.admin.post(self.url,data={**old,'csrf_token':''}).status_code,400)
        self.assertEqual(self.admin.post(self.url,data={**old,'rating':'made-up'}).status_code,400)
        self.assertEqual(self.admin.post(self.url,data=old).status_code,302)
        self.assertEqual(self.admin.post(self.url,data=old).status_code,409)
        stale=self.form()
        self.assessment(attitude='Not helpful')
        self.assertEqual(self.admin.post(self.url,data=stale).status_code,409)
        self.assertEqual(m.StaffMonitoringHistory.query.count(),1)

    def test_read_and_edit_permissions_anonymous_and_inactive_member(self):
        anon=self.app.test_client()
        self.assertEqual(anon.get(self.index).status_code,302)
        self.user.is_superadmin=False;db.session.commit()
        self.assertEqual(self.admin.get(self.index).status_code,403)
        permission=m.UserMenuPermission(user_id=self.user.id,menu_key='quality_control',can_view=True,can_edit=False)
        db.session.add(permission);db.session.commit()
        self.assertEqual(self.admin.get(self.url).status_code,200)
        self.assertEqual(self.admin.get(self.url+'&mode=edit').status_code,403)
        self.assertEqual(self.admin.post(self.url,data=self.form()).status_code,403)
        self.examiner.status='Inactive';db.session.commit()
        self.assertEqual(self.admin.get(self.url).status_code,404)

    def test_pdf_requires_moderation_and_contains_full_public_report_only(self):
        from pypdf import PdfReader
        self.assessment(responsibilities='Made mistakes',overall='Unsatisfactory')
        self.discrepancy()
        pdf_url=self.url.split('?')[0]+'/pdf?period=2026'
        self.assertEqual(self.admin.get(pdf_url).status_code,409)
        form=self.form(overview='MODERATED ENGLISH OVERVIEW')
        self.assertEqual(self.admin.post(self.url,data=form).status_code,302)
        response=self.admin.get(pdf_url)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.mimetype,'application/pdf')
        self.assertEqual(response.headers['Cache-Control'],'private, no-store')
        reader=PdfReader(BytesIO(response.data));text='\n'.join(p.extract_text() for p in reader.pages)
        self.assertGreaterEqual(len(reader.pages),2)
        for wanted in ['MODERATED ENGLISH OVERVIEW','Elena Review','Significant improvement required','Success measure','Exam materials','Your development priorities','Participation register','Individual assessments','Linked discrepancies',self.record.exam_session_name,self.record.session_date.isoformat()]:
            self.assertIn(wanted,text)
        for private in ['RAW PRIVATE','RAW DISCREPANCY','RAW EXPLANATION','PRIVATE MODERATION','PRIVATE DISCREPANCY','Private evaluator']:
            self.assertNotIn(private,text)

    def test_live_status_tracks_sources_and_review_without_exposing_comments(self):
        self.assessment()
        status_url=self.url.split('?')[0]+'/status?period=2026'
        first=self.admin.get(status_url)
        self.assertEqual(first.status_code,200)
        self.assertEqual(set(first.json),{'source_signature','revision'})
        self.assertEqual(first.headers['Cache-Control'],'private, no-store')
        self.assertEqual(first.json['revision'],0)
        self.admin.post(self.url,data=self.form())
        self.assertEqual(self.admin.get(status_url).json['revision'],1)
        self.assessment(attitude='Too doubtful')
        self.assertNotEqual(self.admin.get(status_url).json['source_signature'],first.json['source_signature'])

    def test_repeated_weaknesses_are_not_averaged_away_and_strong_requires_repeated_evidence(self):
        self.assessment(overall='Remarkable')
        self.assertEqual(self.data()['generated']['rating'],'meets')
        other=self.session_assignment('Second assessment',2026)
        submission=m.StaffExamSessionSubmission(exam_session_id=other.id, assignment_type='supervisor',
            assignment_id=self.assignment.id, share_id=self.share.id)
        db.session.add(submission);db.session.flush()
        second=m.StaffExamSessionReport(exam_session_id=other.id, submission_id=submission.id,
            schedule_outcome='There were no delays',staff_assessments=self.report.staff_assessments)
        db.session.add(second);db.session.commit()
        self.assertEqual(self.data()['generated']['rating'],'strong')
        self.assessment(attitude='Too doubtful',overall='Satisfactory')
        second.staff_assessments=self.report.staff_assessments;db.session.commit()
        report=self.data()['generated']
        self.assertEqual(report['rating'],'significant')
        dimension=next(d for d in report['dimensions'] if d['key']=='attitude')
        self.assertIn('Recurrence indicates a pattern',dimension['conclusion'])
        self.assertTrue(report['strengths'])

    def test_pdf_uses_saved_public_snapshot_and_annual_and_history_versions_stay_separate(self):
        self.assessment()
        self.assertEqual(self.admin.post(self.url,data=self.form(overview='ANNUAL VERSION')).status_code,302)
        self.assertEqual(self.admin.post(self.url.replace('2026','all'),data=self.form(self.data(period=0),overview='HISTORY VERSION')).status_code,302)
        self.assertEqual(m.StaffMonitoringReview.query.count(),2)
        self.assertIn('ANNUAL VERSION',self.admin.get(self.url).text)
        self.assertIn('HISTORY VERSION',self.admin.get(self.url.replace('2026','all')).text)
        self.assertEqual(self.admin.get(self.index+'&period=invalid').status_code,400)

    def test_pdf_is_generalised_and_rejects_identifying_moderated_copy(self):
        self.assessment(responsibilities='Made mistakes',overall='Unsatisfactory')
        for text in [f'Improve your work at {self.record.exam_session_name}.',
                     f'Review your work on {self.record.session_date.isoformat()}.',
                     'Private evaluator raised concerns about your work.',
                     'RAW PRIVATE COMMENT: fue un desastre', 'Your supervisor reported a problem.', 'Problems occurred in two sessions.']:
            response=self.admin.post(self.url,data=self.form(pdf_overview=text))
            self.assertEqual(response.status_code,400,response.text)
            self.assertIn('Generalise the PDF feedback',response.text)
        self.assertEqual(m.StaffMonitoringReview.query.count(),0)
        self.assertEqual(self.admin.post(self.url,data=self.form()).status_code,302)

    def test_pdf_profile_has_photo_roles_and_city_without_contact_information(self):
        from PIL import Image
        from pypdf import PdfReader
        image=BytesIO();Image.new('RGB',(256,256),'#679baf').save(image,format='PNG')
        self.assessment()
        self.examiner.profile_picture='https://photos.example/staff.jpg'
        self.examiner.phone='PRIVATE-PHONE';self.examiner.email='private-person@example.test'
        self.examiner.govt_id='PRIVATE-DOCUMENT';db.session.commit()
        self.assertEqual(self.admin.post(self.url,data=self.form()).status_code,302)
        with patch('app.staff_monitoring_photo.profile_photo',return_value=image.getvalue()) as photo:
            response=self.admin.get(self.url.split('?')[0]+'/pdf?period=2026')
        self.assertEqual(response.status_code,200,response.text if response.status_code!=200 else '')
        photo.assert_called_once_with(self.examiner.profile_picture)
        document=PdfReader(BytesIO(response.data));self.assertGreaterEqual(len(document.pages),2)
        text='\n'.join(page.extract_text() for page in document.pages)
        for value in ['Elena Review','Mendoza','Examiner','RSG!',self.record.exam_session_name]:self.assertIn(value,text)
        for value in ['PRIVATE-PHONE','private-person@example.test','PRIVATE-DOCUMENT']:self.assertNotIn(value,text)
        self.assertGreaterEqual(len(document.pages[0].images),2)

    def test_long_brief_keeps_readable_type_and_complete_register(self):
        from app.staff_monitoring_pdf import build_pdf
        from pypdf import PdfReader
        from app.staff_monitoring import DIMENSIONS
        report=self.data()['generated']
        report['dimensions']=[dict(key=key,label=label,rating='significant') for key,label in DIMENSIONS.items()]
        report['pdf_brief']=dict(overview=('Careful preparation and consistent professional execution are required. '*9)[:550],
            strengths=[('Maintain consistent and effective preparation for professional examination delivery. '*3)[:180]]*4,
            priorities=[('Apply the established examination guidelines accurately and consistently in your preparation and delivery. '*3)[:210]]*5,
            development_plan=[dict(focus=('Strengthen preparation and procedural accuracy. '*2)[:70],
                action=('Practise the examination procedures and confirm your responsibilities before each assignment. '*3)[:210],
                success=('Demonstrate consistent application of the expected standard in future examination assignments. '*2)[:150])]*3)
        report['participation']=[dict(role=role,format=fmt,count=10) for role in ['Examiner','Supervisor','Remote supervisor'] for fmt in ['Onsite','Online','Online at exam centre']]
        result=build_pdf('Alexandra '+('Long family name '*8),report,profile={'roles':['Examiner','RSG!','Supervisor'],'city':'Mendoza'})
        document=PdfReader(BytesIO(result))
        self.assertGreaterEqual(len(document.pages),2)
        self.assertIn(self.record.exam_session_name,' '.join(page.extract_text() for page in document.pages))

    def test_senior_context_recognises_reference_role_without_changing_the_rating(self):
        self.assessment(responsibilities='Needed guidance',overall='Satisfactory')
        before=self.data()
        self.examiner.seniority=True;db.session.commit()
        after=self.data()
        self.assertNotEqual(before['source_signature'],after['source_signature'])
        self.assertEqual(before['generated']['rating'],after['generated']['rating'])
        self.assertTrue(after['generated']['senior_staff'])
        context=after['generated']['pdf_brief']['senior_context']
        for phrase in ['key reference','more exacting look','continued development']:
            self.assertIn(phrase,context)
        self.assertEqual(self.admin.post(self.url,data=self.form(after)).status_code,302)
        from pypdf import PdfReader
        response=self.admin.get(self.url.split('?')[0]+'/pdf?period=2026')
        self.assertEqual(response.status_code,200)
        text=' '.join(page.extract_text() for page in PdfReader(BytesIO(response.data)).pages)
        self.assertIn('Senior staff member',text)
        self.assertIn('positive influence on colleagues',text)
        editor=self.admin.get(self.url+'&mode=edit').text
        self.assertIn('name="pdf_senior_context"',editor)
        self.assertIn('more exacting look',editor)
        self.assertNotIn('TWO PAGES MAXIMUM',editor)
        self.assertIn('Linked discrepancies',text)
        self.assertIn(self.record.exam_session_name,text)

    def test_standard_staff_do_not_receive_the_senior_context(self):
        self.assessment()
        self.assertFalse(self.data()['generated']['senior_staff'])
        self.assertEqual(self.admin.post(self.url,data=self.form(pdf_senior_context='Forged senior role')).status_code,302)
        from pypdf import PdfReader
        response=self.admin.get(self.url.split('?')[0]+'/pdf?period=2026')
        text=' '.join(page.extract_text() for page in PdfReader(BytesIO(response.data)).pages)
        self.assertNotIn('Senior staff member',text)
        self.assertNotIn('Forged senior role',text)

    def test_long_register_is_complete_in_the_same_pdf_with_correct_page_totals(self):
        records=[m.ExamSession(exam_session_name=f'Registered session {i:03}',category='Path School',status='Pending',
            session_date=date(2026,11,10),format='Onsite') for i in range(35)]
        db.session.add_all(records);db.session.flush()
        db.session.add_all([m.ExamSessionExaminerAssignment(exam_session_id=r.id,team_member_id=self.examiner.id,
            participation_status='Confirmed') for r in records]);db.session.commit()
        self.assessment(responsibilities='Made mistakes',overall='Unsatisfactory')
        self.discrepancy()
        self.assertEqual(self.admin.post(self.url,data=self.form()).status_code,302)
        from pypdf import PdfReader
        response=self.admin.get(self.url.split('?')[0]+'/pdf?period=2026')
        self.assertEqual(response.status_code,200)
        document=PdfReader(BytesIO(response.data));self.assertGreater(len(document.pages),2)
        text=' '.join(page.extract_text() for page in document.pages)
        for record in records:self.assertIn(record.exam_session_name,text)
        self.assertNotIn('RAW DISCREPANCY',text)
        self.assertNotIn('RAW PRIVATE',text)
        for number,page in enumerate(document.pages,1):
            self.assertIn(f'{number} / {len(document.pages)}',page.extract_text())

    def test_many_members_use_fixed_query_batches(self):
        for i in range(20):db.session.add(m.AcademicStaff(full_name=f'Batch {i}',status='Active',roles='Examiner'))
        db.session.commit()
        queries=[]
        def record(*args):queries.append(args[2])
        event.listen(db.engine,'before_cursor_execute',record)
        try:rows=load_evidence(2026)
        finally:event.remove(db.engine,'before_cursor_execute',record)
        self.assertEqual(len(rows),22)
        self.assertLess(len(queries),15)


if __name__=='__main__':unittest.main()
