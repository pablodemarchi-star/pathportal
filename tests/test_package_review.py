import json
import unittest
from datetime import date, datetime, timezone
from unittest.mock import patch
from app import db, models as m
from tests import test_return_package as fixtures


class PackageReviewTest(unittest.TestCase):
    setUpBase=fixtures.ReturnPackageTest.setUpBase
    tearDown=fixtures.ReturnPackageTest.tearDown
    complete_records=fixtures.ReturnPackageTest.complete_records
    state=fixtures.ReturnPackageTest.state
    peer=fixtures.ReturnPackageTest.peer

    def setUp(self):
        fixtures.ReturnPackageTest.setUp(self)
        self.record.modules='Reading and writing,Listening and speaking,Speaking'
        self.control.return_estimated_arrival_date=date(2026,11,14)
        self.control.return_received_date=date(2026,11,14)
        self.control.return_received_at=datetime.now(timezone.utc)
        self.control.return_received_location='Depot'
        self.attendance=m.PostAttendance(exam_session_id=self.record.id,submission_status='completed',verified=True)
        self.institution=m.AttendanceInstitution(exam_session_id=self.record.id,name=self.record.exam_session_name,is_main=True)
        db.session.add_all([self.attendance,self.institution]);db.session.commit()
        self.complete_records()
        self.review_url=f'/pre-session-control-tower/post/sessions/{self.record.id}/package-review'

    def review(self):return self.state()['package_review']

    def column(self,key='rw'):return next(item for item in self.review()['controls'] if item['key']==key)

    def item(self,key='rw',step=1):return next(point for point in self.column(key)['points'] if point['number']==step)

    def send(self,action='checked',key='rw',step=1,**fields):
        data=dict(csrf_token='test',action=action,group=key,step=str(step),revision=self.item(key,step)['revision'])
        data.update(fields)
        return self.client.post(self.review_url,data=data)

    def discrepancy(self,key='rw',step=1,**fields):
        values=dict(description='Missing returned paper',sinapsis_changes='Required',status='In process')
        values.update(fields);return self.send('discrepancy',key,step,**values)

    def advance(self,key='rw',through=7):
        for number in range(1,through+1):
            response=self.send(key=key,step=number)
            self.assertEqual(response.status_code,200,response.json)

    def add_file(self,module,institution=None):
        institution=institution or self.institution
        file=m.AttendanceDocument(file_id=f'absent-{institution.id}-{module}',folder_id='test',filename=f'{institution.name} - {module}.xlsx',mime_type='application/vnd.ms-excel')
        row=m.AttendanceModule(institution_id=institution.id,module=module,document=file)
        db.session.add(row);db.session.commit();return row

    def test_modules_links_totals_and_no_absents(self):
        review=self.review()
        self.assertTrue(review['enabled'])
        self.assertEqual([item['key'] for item in review['controls']],['rw','ls'])
        self.assertTrue(all(item['no_absents'] and item['points'][0]['can_edit'] for item in review['controls']))
        self.assertEqual(self.column('rw')['total'],1)
        self.assertEqual(self.column('ls')['total'],2)
        self.assertEqual([point['section'] for point in self.column()['points']],['A','A','B','B','B','C','C'])
        external=m.AttendanceInstitution(exam_session_id=self.record.id,name='External Institution',is_main=False)
        db.session.add(external);db.session.commit()
        self.add_file('Listening and speaking');self.add_file('Speaking',external)
        ls=self.column('ls')
        self.assertEqual({file['module'] for file in ls['files']},{'Listening and speaking','Speaking'})
        self.assertEqual({file['institution'] for file in ls['files']},{self.record.exam_session_name,'External Institution'})
        self.assertFalse(ls['no_absents'])
        self.record.modules='Speaking';db.session.commit()
        self.assertEqual([item['key'] for item in self.review()['controls']],['ls'])
        self.assertEqual(self.column('ls')['total'],1)

    def test_gates_order_independent_columns_and_no_completed_state(self):
        self.control.return_received_location=None;db.session.commit()
        self.assertFalse(self.review()['enabled']);self.assertEqual(self.send().status_code,403)
        self.control.return_received_location='Depot';self.attendance.verified=False;db.session.commit()
        self.assertFalse(self.item()['can_edit']);self.assertFalse(self.column()['no_absents']);self.assertEqual(self.send().status_code,403)
        self.attendance.verified=True;db.session.commit()
        self.assertEqual(self.send(step=2).status_code,403)
        self.assertEqual(self.discrepancy(step=3).status_code,403)
        self.advance('rw')
        self.assertEqual(self.column()['checked'],7)
        self.assertEqual(self.column('ls')['checked'],0)
        self.advance('ls')
        self.assertFalse(self.review()['completed'])
        self.assertTrue(self.review()['started'])
        self.assertEqual(self.state()['gate'],'UNBLOCKED')

    def test_discrepancies_block_progress_resolve_to_checked_and_then_require_reopen(self):
        self.assertEqual(self.discrepancy().status_code,200)
        first=self.item()['discrepancies'][0]['id']
        self.assertEqual(self.item()['status'],'With discrepancy')
        self.assertEqual(self.send(step=2).status_code,403)
        self.assertEqual(self.send().status_code,400)
        self.assertEqual(self.discrepancy(description='Additional paper',sinapsis_changes='Not required').status_code,200)
        second=self.item()['discrepancies'][1]['id']
        self.assertEqual(self.discrepancy(id=first,status='Resolved').status_code,400)
        self.assertEqual(self.discrepancy(id=first,status='Resolved',sinapsis_changes='Changed').status_code,200)
        self.assertEqual(self.item()['status'],'With discrepancy')
        self.assertEqual(self.discrepancy(id=second,status='Resolved',sinapsis_changes='Not required').status_code,200)
        self.assertEqual(self.item()['status'],'Checked')
        self.assertTrue(self.item(step=2)['can_edit'])
        self.assertEqual(self.discrepancy(id=first).status_code,403)
        self.assertEqual(self.send('delete',id=first,confirmed='1').status_code,403)
        self.assertEqual(self.send('reopen',password='EditOK').status_code,200)
        self.assertEqual(self.discrepancy(id=first).status_code,200)
        self.assertEqual(self.item()['status'],'With discrepancy')

    def test_reopen_requires_password_cascades_only_own_column_and_preserves_history(self):
        self.advance('rw');self.advance('ls')
        self.assertEqual(self.send('reopen',step=3,password='wrong').status_code,403)
        self.assertEqual(self.column()['checked'],7)
        before=self.item(step=3)['revision']
        result=self.send('reopen',step=3,password='EditOK')
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual([point['status'] for point in self.column()['points']],['Checked','Checked']+['Pending']*5)
        self.assertEqual(self.column('ls')['checked'],7)
        self.assertTrue(self.item(step=3)['can_edit'])
        self.assertFalse(self.item(step=4)['can_edit'])
        self.assertIn('Point 3 reopened',self.item(step=7)['reset_reason'])
        self.assertNotEqual(self.item(step=3)['revision'],before)
        self.assertTrue(self.item(step=3)['history'])
        self.assertFalse(any('EditOK' in event.payload for event in m.ReturnPackageReviewEvent.query.all()))
        self.assertEqual(self.send(step=7).status_code,403)
        self.assertEqual(self.send(step=3).status_code,200)
        self.assertFalse(self.item(step=3)['reset'])

    def test_file_changes_reset_from_one_but_justifications_and_verification_do_not(self):
        self.advance('rw');self.advance('ls')
        stale=self.item()['revision']
        candidate=m.AbsenceCandidate(exam_session_id=self.record.id,institution_id=self.institution.id,number='123',number_key='123',name='Candidate',absent_modules=json.dumps(['Reading and writing']))
        db.session.add(candidate);db.session.commit()
        candidate.name='Changed name';candidate.absent_modules=json.dumps(['Speaking']);db.session.commit()
        db.session.delete(candidate);db.session.commit()
        self.attendance.verified=False;db.session.commit();self.attendance.verified=True;db.session.commit()
        self.assertEqual(self.column()['checked'],7)
        self.assertEqual(self.item()['revision'],stale)
        self.add_file('Reading and writing')
        self.assertEqual(self.column()['checked'],0)
        self.assertEqual(self.column('ls')['checked'],7)
        self.assertTrue(all(point['reset'] for point in self.column()['points']))
        self.assertIn('absence files',self.item(step=7)['reset_reason'])
        self.assertEqual(self.send(revision=stale).status_code,409)

    def test_changed_submitted_totals_reset_from_five_and_same_sum_does_not(self):
        self.advance('rw');self.advance('ls')
        rows={item.module:item for item in m.ReturnSubmittedExam.query.filter_by(exam_session_id=self.record.id)}
        rows['Reading and writing'].candidates=3;db.session.commit()
        self.assertEqual(self.column()['total'],3)
        self.assertEqual([point['status'] for point in self.column()['points']],['Checked']*4+['Pending']*3)
        self.assertEqual(self.column('ls')['checked'],7)
        self.assertIn('total number',self.item(step=5)['reset_reason'])
        # Uploading a replacement file with the same total does not reset checks.
        document=m.AttendanceDocument(file_id='replacement-submitted',folder_id='test',filename='Replacement.xlsx',mime_type='application/vnd.ms-excel')
        db.session.add(document);rows['Speaking'].document=document;db.session.commit()
        self.assertEqual(self.column('ls')['checked'],7)
        rows['Speaking'].candidates=3;rows['Listening and speaking'].candidates=2;db.session.commit()
        for step in range(5,8):self.assertEqual(self.send(key='ls',step=step).status_code,200)
        rows['Speaking'].candidates=2;rows['Listening and speaking'].candidates=3;db.session.commit()
        self.assertEqual(self.column('ls')['total'],5)
        self.assertEqual(self.column('ls')['checked'],7)
        self.assertEqual(self.column()['checked'],4)

    def test_required_fields_staff_scope_csrf_readonly_and_stale_revision(self):
        for fields in [dict(description=''),dict(sinapsis_changes=''),dict(status='Other'),dict(staff=['member:999999'])]:self.assertEqual(self.discrepancy(**fields).status_code,400)
        db.session.add_all([m.ExamSessionExaminerAssignment(exam_session_id=self.record.id,team_member_id=self.person.id),m.ExamSessionInternAssignment(exam_session_id=self.record.id,team_member_id=self.person.id)])
        potential=m.PotentialEntry(full_name='Intern Candidate',status='Pending');db.session.add(potential);db.session.flush()
        db.session.add(m.ExamSessionInternAssignment(exam_session_id=self.record.id,potential_entry_id=potential.id));db.session.commit()
        picker={item['id']:item for item in self.review()['staff']}
        self.assertEqual(set(picker[f'member:{self.person.id}']['roles']),{'Supervisor','Examiner','Intern'})
        self.assertEqual(self.discrepancy(staff=[f'member:{self.person.id}',f'potential:{potential.id}']).status_code,200)
        ident=self.item()['discrepancies'][0]['id'];stale=self.item()['revision']
        self.discrepancy(id=ident,notes='Updated')
        self.assertEqual(self.send('delete',id=ident,confirmed='1',revision=stale).status_code,409)
        with patch('app.routes.user_can_edit',return_value=False):self.assertEqual(self.send().status_code,403)
        self.assertEqual(self.send(csrf_token='bad').status_code,403)

    def test_deleted_discrepancies_preserve_history_and_ids_cannot_cross_points(self):
        self.discrepancy();ident=self.item()['discrepancies'][0]['id']
        self.assertEqual(self.send('delete',id=ident).status_code,400)
        self.assertEqual(self.send('delete',key='ls',id=ident,confirmed='1').status_code,400)
        self.assertEqual(self.send('delete',id=ident,confirmed='1').status_code,200)
        self.assertTrue(db.session.get(m.ReturnPackageDiscrepancy,ident).deleted)
        self.assertFalse(self.item()['discrepancies'])
        self.assertEqual(self.item()['status'],'Pending')
        self.assertTrue(any(event['note']=='Discrepancy deleted.' for event in self.item()['history']))

    def test_source_reset_keeps_resolved_discrepancies_but_requires_manual_checked(self):
        self.discrepancy(status='Resolved',sinapsis_changes='Not required')
        ident=self.item()['discrepancies'][0]['id']
        for step in range(2,8):self.assertEqual(self.send(step=step).status_code,200)
        self.add_file('Reading and writing')
        self.assertEqual(self.item()['discrepancies'][0]['id'],ident)
        self.assertEqual(self.discrepancy(id=ident,status='Resolved',sinapsis_changes='Changed').status_code,200)
        self.assertEqual(self.item()['status'],'Pending')
        self.assertEqual(self.send().status_code,200)
        self.assertTrue(self.item(step=2)['can_edit'])
        self.assertFalse(self.item(step=3)['can_edit'])

    def test_schema_upgrade_adds_point_scope_without_losing_discrepancies(self):
        from sqlalchemy import text, inspect
        from app.schema_migrations import migrate_final_checks_workflow
        self.discrepancy()
        ident=self.item()['discrepancies'][0]['id']
        for table in ['return_package_discrepancy','return_package_review_event']:
            db.session.execute(text(f'ALTER TABLE {table} DROP COLUMN step_no'))
        db.session.commit()
        migrate_final_checks_workflow();migrate_final_checks_workflow();db.session.expire_all()
        self.assertEqual(db.session.get(m.ReturnPackageDiscrepancy,ident).step_no,1)
        self.assertEqual(self.item()['discrepancies'][0]['id'],ident)
        self.assertTrue(self.item()['history'])
        self.assertIn('step_no',{column['name'] for column in inspect(db.engine).get_columns('return_package_review_event')})

    def test_submitted_autosave_returns_updated_total_and_cascade_for_immediate_display(self):
        self.advance('rw')
        card=next(item for item in self.state()['submitted_exams']['cards'] if item['module']=='Reading and writing')
        response=self.client.post(f'/pre-session-control-tower/post/sessions/{self.record.id}/submitted-exams',
            data=dict(csrf_token='test',action='count',module='Reading and writing',count='4',revision=card['revision']))
        self.assertEqual(response.status_code,200,response.json)
        column=next(item for item in response.json['return_package']['package_review']['controls'] if item['key']=='rw')
        self.assertEqual(column['total'],4)
        self.assertEqual(column['checked'],4)
        self.assertTrue(column['points'][4]['can_edit'])
        self.assertFalse(column['points'][5]['can_edit'])
        self.assertEqual(response.json['return_package']['gate'],'UNBLOCKED')

    def test_discrepancy_ids_cannot_be_used_in_other_points(self):
        self.discrepancy(sinapsis_changes='Not required',status='Resolved')
        ident=self.item()['discrepancies'][0]['id']
        self.assertEqual(self.send('delete',step=2,id=ident,confirmed='1').status_code,400)
        self.assertEqual(self.discrepancy(step=2,id=ident).status_code,400)
        self.assertEqual(self.item()['discrepancies'][0]['id'],ident)

    def test_replacing_or_deleting_absence_file_resets_all_points_in_only_that_column(self):
        row=self.add_file('Reading and writing')
        self.advance('rw');self.advance('ls')
        replacement=m.AttendanceDocument(file_id='absent-replacement',folder_id='test',filename='New absence list.xlsx',mime_type='application/vnd.ms-excel')
        db.session.add(replacement);row.document=replacement;db.session.commit()
        self.assertEqual(self.column()['checked'],0)
        self.assertEqual(self.column('ls')['checked'],7)
        self.advance('rw')
        db.session.delete(row);db.session.commit()
        self.assertEqual(self.column()['checked'],0)
        self.assertEqual(self.column('ls')['checked'],7)
        self.assertTrue(self.column()['no_absents'])

    def test_admin_discrepancy_deadline_uses_earliest_pending_and_business_days(self):
        from app.package_review import discrepancy_action
        self.assertFalse(discrepancy_action(self.record,date(2026,12,10))['active'])
        self.assertEqual(self.discrepancy().status_code,200)
        first=m.ReturnPackageDiscrepancy.query.one()
        first.created_at=datetime(2026,12,4,18,tzinfo=timezone.utc);db.session.commit()
        self.assertEqual(self.discrepancy(key='ls').status_code,200)
        second=m.ReturnPackageDiscrepancy.query.filter(m.ReturnPackageDiscrepancy.id!=first.id).one()
        second.created_at=datetime(2026,12,9,18,tzinfo=timezone.utc);db.session.commit()
        task=discrepancy_action(self.record,date(2026,12,9))
        self.assertEqual(task['deadline'],'09/12/2026')
        self.assertFalse(task['overdue'])
        self.assertTrue(discrepancy_action(self.record,date(2026,12,10))['overdue'])
        with patch('app.routes.pre_session_control_tower_today',return_value=date(2026,12,10)),patch('app.routes.current_action_department',return_value='ADMIN'):
            response=self.client.get('/my-actions?session_year=2026&actions_section=package_discrepancy')
            self.assertEqual(response.status_code,200)
            html=response.get_data(as_text=True)
            self.assertEqual(html.count('data-my-action-section="package_discrepancy"'),1)
            self.assertIn('Resolve discrepancy with Logistics/Management',html)
            self.assertIn('>Overdue</span>',html)
        self.assertEqual(self.discrepancy(id=first.id,status='Resolved',sinapsis_changes='Changed').status_code,200)
        task=discrepancy_action(self.record,date(2026,12,10))
        self.assertEqual(task['deadline'],'10/12/2026')
        self.assertFalse(task['overdue'])
        self.assertEqual(self.discrepancy(key='ls',id=second.id,status='Resolved',sinapsis_changes='Changed').status_code,200)
        self.assertFalse(discrepancy_action(self.record,date(2026,12,11))['active'])
