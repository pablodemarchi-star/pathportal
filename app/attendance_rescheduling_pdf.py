"""Compact, destination-scoped considerations for completed Sinapsis reassignments."""
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from flask import abort, jsonify, request, send_file
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, LongTable, TableStyle, Flowable
import reportlab
from werkzeug.utils import secure_filename

from app.attendance_rescheduling_summary import approved_rows, destination, selected, module_values, MODULES
from app.post_attendance import rescheduling_updated


class ReviewCheckbox(Flowable):
    """A local PDF form field; it has no action, script or portal connection."""
    def __init__(self, name, tooltip):
        super().__init__()
        self.width = self.height = 10
        self.field_name = name
        self.tooltip = tooltip

    def draw(self):
        self.canv.acroForm.checkbox(name=self.field_name, tooltip=self.tooltip,
            x=0, y=0, size=10, relative=True, checked=False,
            buttonStyle='check', fieldFlags='', annotationFlags='print',
            borderWidth=.6, borderColor=colors.HexColor('#627b86'),
            fillColor=colors.white, textColor=colors.HexColor('#00506b'))


def destination_rows(key):
    candidates, sessions = approved_rows()
    selected_rows = []
    info = None
    for row in candidates:
        candidate_destination = destination(selected(row), row.session_date, sessions)
        if candidate_destination['key'] == key:
            info = candidate_destination
            selected_rows.append(row)
    if not selected_rows or not key.startswith(('session:', 'period:')):
        abort(404)
    if any(not rescheduling_updated(row) for row in selected_rows):
        return info, None
    # Merge repeated source reports without dropping modules or distinct considerations.
    merged = {}
    for row in selected_rows:
        identity = row.number.strip().casefold() if row.number and row.number.strip() else f'missing-number:{row.id}'
        entry = merged.setdefault(identity, dict(number=(row.number or '').strip(), names=[], institutions=[], modules=set(), considerations=[]))
        for key_name, value in [('names', row.name), ('institutions', row.institution_name), ('considerations', row.rescheduling_considerations)]:
            value = (value or '').strip()
            if value and value not in entry[key_name]: entry[key_name].append(value)
        entry['modules'].update(module_values(row.absent_modules))
    return info, sorted(merged.values(), key=lambda row: (row['institutions'], row['names'], row['number']))


def build_pdf(info, rows):
    fonts = Path(reportlab.__file__).parent / 'fonts'
    for name, filename in [('RescheduleBody', 'Vera.ttf'), ('RescheduleBold', 'VeraBd.ttf')]:
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(fonts / filename)))
    ink = colors.HexColor('#193e50')
    blue = colors.HexColor('#00506b')
    muted = colors.HexColor('#627b86')
    styles = {
        'title': ParagraphStyle('RescheduleTitle', fontName='RescheduleBold', fontSize=17, leading=21, textColor=blue, spaceAfter=5),
        'eyebrow': ParagraphStyle('RescheduleEyebrow', fontName='RescheduleBold', fontSize=7, leading=10, textColor=blue, spaceAfter=5),
        'meta': ParagraphStyle('RescheduleMeta', fontName='RescheduleBody', fontSize=8, leading=11, textColor=muted),
        'body': ParagraphStyle('RescheduleCell', fontName='RescheduleBody', fontSize=8, leading=10.5, textColor=ink, splitLongWords=True),
        'head': ParagraphStyle('RescheduleColumn', fontName='RescheduleBold', fontSize=7.5, leading=9.5, textColor=colors.white),
    }
    def paragraph(value, style='body'):
        return Paragraph(escape(str(value)).replace('\n', '<br/>'), styles[style])
    output = BytesIO()
    doc = SimpleDocTemplate(output, pagesize=A4, leftMargin=24, rightMargin=24, topMargin=25, bottomMargin=30,
                            title=info['name'], author='Path Examinations')
    date_label = '/'.join(reversed(info['date'].split('-'))) if info.get('date') else 'Date to be confirmed'
    story = [paragraph('PATH EXAMINATIONS / RESCHEDULED CANDIDATES', 'eyebrow'), paragraph(info['name'], 'title'),
             paragraph(f"{date_label} · {info['format']} · {len(rows)} {'candidate' if len(rows)==1 else 'candidates'} · Sinapsis confirmed", 'meta'),
             paragraph('Modules: LS = Listening and Speaking · RW = Reading and Writing', 'meta'), Spacer(1, 10)]
    data = [[paragraph(label, 'head') for label in ['', 'Candidate number', 'Candidate full name', 'Institution', 'Absent modules', 'Considerations']]]
    module_order = {value:index for index,value in enumerate(MODULES)}
    for index, row in enumerate(rows, 1):
        modules = sorted(row['modules'], key=lambda value:(module_order.get(value,99), value))
        modules = [{'Listening and speaking':'LS', 'Reading and writing':'RW'}.get(value, value) for value in modules]
        checkbox = ReviewCheckbox(f'considerations_reviewed_{index}', f"Considerations reviewed: {row['number']} · {' / '.join(row['names'])}")
        data.append([checkbox] + [paragraph(value) for value in [row['number'] or 'Not recorded', '\n'.join(row['names']) or 'Not recorded',
            '\n'.join(row['institutions']) or 'Not recorded', ' · '.join(modules),
            '\n\n'.join(row['considerations']) or 'No additional considerations']])
    width = doc.width - 12
    table = LongTable(data, colWidths=[16, 61, 99, 100, 72, width-348], repeatRows=1, hAlign='LEFT', splitByRow=1, splitInRow=1)
    table.setStyle(TableStyle([
        ('BACKGROUND',(0,0),(-1,0),blue), ('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#f0f5f7')]),
        ('VALIGN',(0,0),(-1,-1),'TOP'), ('LEFTPADDING',(0,0),(-1,-1),6), ('RIGHTPADDING',(0,0),(-1,-1),6),
        ('LEFTPADDING',(0,0),(0,-1),3), ('RIGHTPADDING',(0,0),(0,-1),3),
        ('TOPPADDING',(0,0),(-1,0),7), ('BOTTOMPADDING',(0,0),(-1,0),7),
        ('TOPPADDING',(0,1),(-1,-1),4), ('BOTTOMPADDING',(0,1),(-1,-1),4),
        ('LINEBELOW',(0,1),(-1,-1),.3,colors.HexColor('#dae5e9'))]))
    story.append(table)
    def footer(canvas, document):
        canvas.saveState()
        canvas.setFont('RescheduleBody', 7)
        canvas.setFillColor(muted)
        canvas.drawString(30, 17, 'Path Examinations · Approved rescheduled candidates')
        canvas.drawRightString(A4[0]-30, 17, f'Page {document.page}')
        canvas.restoreState()
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()


def download():
    from app.routes import require_menu_view
    require_menu_view('pre_session_control_tower')
    info, rows = destination_rows(request.args.get('destination', ''))
    if rows is None:
        result = jsonify(ok=False, error='All candidates must be rescheduled in Sinapsis before downloading the PDF.')
        result.status_code = 409
    else:
        result = send_file(BytesIO(build_pdf(info, rows)), mimetype='application/pdf', as_attachment=True,
                           download_name=(secure_filename(info['name']) or 'rescheduled-candidates')+'-considerations.pdf')
    result.headers['Cache-Control'] = 'private, no-store'
    result.headers['X-Content-Type-Options'] = 'nosniff'
    return result
