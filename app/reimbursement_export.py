"""Export the complete reimbursement payment view and its expense details."""
from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter


def build_reimbursement_payment_export(payments):
    workbook = Workbook()
    summary = workbook.active
    summary.title = 'Reimbursement payments'
    details = workbook.create_sheet('Expenses')
    summary.append(('Payment ID', 'Status', 'Staff member', 'Account ID', 'Total sum',
                    'Currency', 'Completed at', 'Expense count'))
    details.append(('Payment ID', 'Payment status', 'Staff member', 'Account ID',
                    'Session', 'Concept', 'Amount', 'Currency', 'Expense status'))
    for payment in payments:
        summary.append((payment['id'], payment['status'], payment['staff_name'],
                        payment['account_id'], Decimal(payment['total']), payment['currency'],
                        payment['completed_at'], len(payment['items'])))
        for item in payment['items']:
            details.append((payment['id'], payment['status'], payment['staff_name'],
                            payment['account_id'], item['session_name'], item['concept'],
                            Decimal(item['amount']), item['currency'], item['current_status']))
    for sheet, money_column in ((summary, 5), (details, 7)):
        for row in sheet.iter_rows(min_row=2):
            for cell in row:
                if isinstance(cell.value, str):
                    cell.data_type = 's'
                    cell.number_format = '@'
            row[money_column - 1].number_format = '0.00'
        for cell in sheet[1]:
            cell.font = Font(name='Calibri', bold=True, color='FFFFFF', size=11)
            cell.fill = PatternFill('solid', fgColor='00506B')
            sheet.column_dimensions[get_column_letter(cell.column)].width = 28
        sheet.row_dimensions[1].height = 24
        sheet.freeze_panes = 'A2'
        sheet.auto_filter.ref = sheet.dimensions
    workbook.properties.creator = 'Path Examinations'
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()
