"""Complete yearly fee exports, currency isolation and spreadsheet value fidelity."""
import os
import unittest
from datetime import date
from io import BytesIO
from sqlalchemy import event
from openpyxl import load_workbook
os.environ['DATABASE_URL']='sqlite:///:memory:'
from app import create_app, db, models as m
from app.routes import build_staff_payment_rows


class StaffFeeExportTest(unittest.TestCase):
    def setUp(self):
        self.app=create_app();self.app.config['TESTING']=True
        self.context=self.app.app_context();self.context.push();db.drop_all();db.create_all()
        db.session.add_all([m.ExamSessionYear(year=2026,is_archived=False),m.ExamSessionYear(year=2025,is_archived=True),m.ExamSessionYear(year=2027,is_archived=False)])
        self.record=m.ExamSession(exam_session_name='Fee session',category='Path School',status='Confirmed',
            session_date=date(2026,11,10),format='Onsite',modules='Speaking')
        db.session.add(self.record);db.session.commit()
        self.client=self.app.test_client()
        with self.client.session_transaction() as state:state.update(user='admin',user_department='Admin',csrf_token='test')
        self.url='/staff-payments/export.xlsx?session_year=2026'

    def tearDown(self):
        db.session.remove();db.drop_all();self.context.pop()

    def member(self,name='Staff Member',account='0000000000001234567890',fee='1.234,51',currency='ARS',record=None,status='Confirmed',extra=None):
        member=m.AcademicStaff(full_name=name,status='Active',roles='Supervisor',account_id=account)
        db.session.add(member);db.session.flush()
        assignment=m.ExamSessionSupervisorAssignment(exam_session_id=(record or self.record).id,team_member_id=member.id,
            participation_status=status,role_fee=fee,role_fee_currency=currency,manual_fee_override=True)
        if extra:
            assignment.commuting,assignment.commuting_currency=extra
        db.session.add(assignment);db.session.commit()
        return member

    def workbook(self,url=None,client=None):
        response=(client or self.client).get(url or self.url)
        self.assertEqual(response.status_code,200,response.get_data(as_text=True) if response.status_code!=200 else '')
        self.assertEqual(response.mimetype,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        return load_workbook(BytesIO(response.data)),response

    def test_all_pages_and_payment_statuses_are_exported_using_the_view_totals(self):
        members=[self.member(name=f'Staff {index:02}',fee=f'{index+100},51') for index in range(9)]
        db.session.add(m.StaffPayment(member_id=members[-1].id,year=2026,invoice_verified=True,payment_completed=True));db.session.commit()
        self.member(name='Not confirmed',status='Declined')
        rows=build_staff_payment_rows(2026)
        self.assertEqual(len(rows),9)
        self.assertTrue(any(row['payment_completed'] for row in rows))
        workbook,response=self.workbook(self.url+'&page=2&page_size=5')
        expected=[('Staff member','Account ID','Total sum')]+[(row['member'].full_name,row['account_id'],int(row['total_label'])) for row in rows]
        self.assertEqual(list(workbook['ARS'].values),expected)
        self.assertEqual(workbook['ARS'].max_column,3)
        self.assertIn('fee-payments-2026.xlsx',response.headers['Content-Disposition'])
        self.assertEqual(response.headers['Cache-Control'],'private, no-store')

    def test_currencies_are_separate_sheets_and_amounts_are_unformatted_integers(self):
        self.member(extra=('20,50','USD'))
        self.member(name='Euro Staff',fee='45,51',currency='EUR')
        workbook,_=self.workbook()
        self.assertEqual(workbook.sheetnames,['ARS','EUR','USD'])
        for sheet in workbook:
            self.assertEqual(tuple(cell.value for cell in sheet[1]),('Staff member','Account ID','Total sum'))
            self.assertEqual(sheet.max_column,3)
            self.assertEqual(sheet['C2'].data_type,'n')
            self.assertEqual(sheet['C2'].number_format,'0')
            self.assertIsInstance(sheet['C2'].value,int)
        self.assertEqual(workbook['ARS']['C2'].value,1235)
        self.assertEqual(workbook['EUR']['C2'].value,46)
        self.assertEqual(workbook['USD']['C2'].value,20)

    def test_long_zero_prefixed_account_ids_and_missing_accounts_are_preserved(self):
        self.member(name='Account present')
        self.member(name='Missing account',account='')
        workbook,_=self.workbook();sheet=workbook['ARS']
        self.assertEqual(sheet['B2'].value,'0000000000001234567890')
        self.assertEqual(sheet['B2'].data_type,'s')
        self.assertEqual(sheet['B2'].number_format,'@')
        self.assertEqual(sheet['A3'].value,'Missing account')
        self.assertIsNone(sheet['B3'].value)
        self.assertEqual(sheet['C3'].value,1235)

    def test_names_and_accounts_starting_with_equals_remain_literal_text(self):
        self.member(name='=SUM(1,2)',account='=HYPERLINK("https://example.test")')
        workbook,_=self.workbook()
        self.assertEqual(workbook['ARS']['A2'].data_type,'s')
        self.assertEqual(workbook['ARS']['A2'].value,'=SUM(1,2)')
        self.assertEqual(workbook['ARS']['B2'].data_type,'s')
        self.assertEqual(workbook['ARS']['B2'].value,'=HYPERLINK("https://example.test")')

    def test_archived_year_and_empty_year_have_valid_workbooks(self):
        self.member(name='Current year')
        old=m.ExamSession(exam_session_name='Old fee session',category='Path School',status='Confirmed',
            session_date=date(2025,11,10),format='Onsite',modules='Speaking')
        db.session.add(old);db.session.commit()
        self.member(name='Archived year',record=old)
        workbook,_=self.workbook(self.url.replace('2026','2025'))
        self.assertEqual(workbook['ARS']['A2'].value,'Archived year')
        self.assertEqual(workbook['ARS'].max_row,2)
        empty,_=self.workbook(self.url.replace('2026','2027'))
        self.assertEqual(empty.sheetnames,['Fee payments'])
        self.assertEqual(list(empty.active.values),[('Staff member','Account ID','Total sum')])

    def test_export_is_read_only_and_unknown_year_is_not_created(self):
        member=self.member()
        payment=m.StaffPayment(member_id=member.id,year=2026,invoice_verified=False,payment_completed=False)
        db.session.add(payment);db.session.commit()
        writes=[]
        def record(conn,cursor,statement,*args):
            if statement.lstrip().upper().startswith(('INSERT','UPDATE','DELETE')):writes.append(statement)
        event.listen(db.engine,'before_cursor_execute',record)
        try:
            self.workbook()
            for query in ['', '?session_year=invalid','?session_year=1999']:
                self.assertEqual(self.client.get('/staff-payments/export.xlsx'+query).status_code,400)
        finally:event.remove(db.engine,'before_cursor_execute',record)
        self.assertEqual(writes,[])
        db.session.refresh(payment)
        self.assertFalse(payment.invoice_verified);self.assertFalse(payment.payment_completed)
        self.assertIsNone(m.ExamSessionYear.query.filter_by(year=1999).first())
        self.assertEqual(self.client.post(self.url).status_code,405)

    def test_authenticated_view_permission_is_required_but_edit_permission_is_not(self):
        self.assertEqual(self.app.test_client().get(self.url).status_code,302)
        user=m.User(full_name='Fee Reader',email='fee-reader@example.test',department='Finance',is_active=True,is_superadmin=False,password_hash='test')
        db.session.add(user);db.session.flush()
        permission=m.UserMenuPermission(user_id=user.id,menu_key='staff_payments',can_view=False,can_edit=False)
        db.session.add(permission);db.session.commit()
        reader=self.app.test_client()
        with reader.session_transaction() as state:state.update(user=user.full_name,user_id=user.id,user_email=user.email,user_department=user.department)
        self.assertEqual(reader.get(self.url).status_code,403)
        permission.can_view=True;db.session.commit()
        self.workbook(client=reader)

    def test_button_keeps_only_selected_year_and_is_only_in_fee_payments(self):
        for index in range(6):self.member(name=f'Fee staff {index}')
        page=self.client.get('/staff-payments?session_year=2026&page=2&page_size=5')
        self.assertEqual(page.status_code,200)
        self.assertIn('href="/staff-payments/export.xlsx?session_year=2026"',page.text)
        self.assertIn('data-fee-payments-export',page.text)
        self.assertIn('Download all fees (Excel)',page.text)
        for tab in ['approval','payments']:
            page=self.client.get('/staff-payments?session_year=2026&tab='+tab)
            self.assertNotIn('data-fee-payments-export',page.text)


if __name__=='__main__':unittest.main()
