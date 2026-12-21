"""Fee payments workbook: three columns, one sheet per currency, literal account IDs."""
from collections import defaultdict
from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

HEADERS = ('Staff member', 'Account ID', 'Total sum')


def build_fee_payment_export(rows):
    currencies = defaultdict(list)
    for row in rows:
        currencies[row['currency_label']].append(row)
    workbook = Workbook()
    workbook.remove(workbook.active)
    workbook.properties.creator = 'Path Examinations'
    for currency, members in sorted(currencies.items()) or [('Fee payments', [])]:
        sheet = workbook.create_sheet(currency)
        sheet.append(HEADERS)
        for row in members:
            name = sheet.cell(row=sheet.max_row + 1, column=1, value=row['member'].full_name)
            name.data_type = 's'
            name.number_format = '@'
            account = sheet.cell(row=name.row, column=2, value=row['account_id'] or None)
            account.data_type = 's'
            account.number_format = '@'
            total = sheet.cell(row=name.row, column=3, value=int(row['total_label']))
            total.number_format = '0'
            total.alignment = Alignment(horizontal='right')
        for cell in sheet[1]:
            cell.font = Font(name='Calibri', bold=True, color='FFFFFF', size=11)
            cell.fill = PatternFill('solid', fgColor='00506B')
            cell.alignment = Alignment(vertical='center')
        sheet.row_dimensions[1].height = 24
        sheet.column_dimensions['A'].width = 42
        sheet.column_dimensions['B'].width = 34
        sheet.column_dimensions['C'].width = 20
        sheet.freeze_panes = 'A2'
        sheet.auto_filter.ref = f'A1:C{sheet.max_row}'
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()
