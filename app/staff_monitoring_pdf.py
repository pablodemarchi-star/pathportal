"""Concise generalised feedback with aggregate evidence and a separate participation register."""
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

import reportlab
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
                               PageBreak, KeepInFrame, Image, Flowable, KeepTogether)
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from app.staff_monitoring import RATINGS
from app.staff_monitoring_brief import validate_brief

BLUE = colors.HexColor('#00506B')
INK = colors.HexColor('#243D49')
MUTED = colors.HexColor('#647985')
PALE = colors.HexColor('#EFF5F7')
LINE = colors.HexColor('#DCE6EA')
WIDTH = 499
FRAME_HEIGHT = 691


class InitialsImage(Flowable):
    """A neutral profile placeholder, without network or storage dependencies."""
    def __init__(self, name):
        super().__init__()
        self.width = self.height = 70
        self.initials = ''.join(part[0] for part in name.split()[:2]).upper()

    def draw(self):
        canvas = self.canv
        canvas.setFillColor(PALE)
        canvas.roundRect(0, 0, 70, 70, 9, fill=1, stroke=0)
        canvas.setFillColor(BLUE); canvas.setFont('PathBold', 24)
        canvas.drawCentredString(35, 26, self.initials)


def build_pdf(name, report, updated_at=None, *, profile=None, photo=None):
    """Feedback never cites case details; the participation register contains attendance metadata only."""
    brief = report['pdf_brief']
    validate_brief(brief)
    profile = profile or {}
    font_path = Path(reportlab.__file__).parent / 'fonts'
    for font, filename in [('PathBody', 'Vera.ttf'), ('PathBold', 'VeraBd.ttf')]:
        if font not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(font, str(font_path / filename)))
    pdfmetrics.registerFontFamily('PathBody', normal='PathBody', bold='PathBold', italic='PathBody', boldItalic='PathBold')
    styles = {
        'body': ParagraphStyle('body', fontName='PathBody', fontSize=9.1, leading=12.5, textColor=INK, spaceAfter=6),
        'small': ParagraphStyle('small', fontName='PathBody', fontSize=7.5, leading=10.5, textColor=MUTED, spaceAfter=4),
        'label': ParagraphStyle('label', fontName='PathBold', fontSize=7.5, leading=11, textColor=BLUE, spaceAfter=6),
        'name': ParagraphStyle('name', fontName='PathBold', fontSize=23, leading=28, textColor=BLUE, spaceAfter=6),
        'h1': ParagraphStyle('h1', fontName='PathBold', fontSize=19, leading=25, textColor=BLUE, spaceAfter=10, keepWithNext=True),
        'h2': ParagraphStyle('h2', fontName='PathBold', fontSize=11, leading=15, textColor=BLUE, spaceBefore=8, spaceAfter=6, keepWithNext=True),
    }
    if len(name) > 75:
        styles['name'].fontSize = 18
        styles['name'].leading = 22
    def p(text, style='body'):
        return Paragraph(escape(str(text)).replace('\n', '<br/>'), styles[style])
    def rating_paragraph(key):
        rating = RATINGS[key]
        style = ParagraphStyle('status-'+key, parent=styles['small'], fontName='PathBold',
                               textColor=colors.HexColor(rating['color']), spaceAfter=0)
        return Paragraph(escape(rating['label']), style)
    def table(rows, widths, header=True):
        t = Table(rows, colWidths=widths, hAlign='LEFT', repeatRows=1 if header else 0)
        commands = [('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),9),
                    ('RIGHTPADDING',(0,0),(-1,-1),9),('TOPPADDING',(0,0),(-1,-1),6),
                    ('BOTTOMPADDING',(0,0),(-1,-1),5),('LINEBELOW',(0,0),(-1,-1),.4,LINE)]
        if header:commands += [('BACKGROUND',(0,0),(-1,0),PALE)]
        t.setStyle(TableStyle(commands))
        return t
    avatar = Image(BytesIO(photo), width=70, height=70) if photo else InitialsImage(name)
    identity = [p('INDIVIDUAL FEEDBACK / ' + report['period'].upper(), 'label'), p(name,'name')]
    roles = ' · '.join(profile.get('roles', []))
    identity += [p(roles,'small')] if roles else []
    identity += [p(profile['city'],'small')] if profile.get('city') else []
    if report.get('senior_staff'):
        identity += [p('Senior staff member','label')]
    identity_table = Table([[avatar, identity]], colWidths=[86,WIDTH-86], hAlign='LEFT')
    identity_table.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'MIDDLE'),('LEFTPADDING',(0,0),(-1,-1),0),
                                      ('RIGHTPADDING',(0,0),(-1,-1),0),('BOTTOMPADDING',(0,0),(-1,-1),12)]))
    band = table([[rating_paragraph(report['rating'])]], [WIDTH], False)
    band.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),PALE),
                             ('LINEBEFORE',(0,0),(0,0),4,colors.HexColor(RATINGS[report['rating']]['color'])),
                             ('TOPPADDING',(0,0),(-1,-1),10),('BOTTOMPADDING',(0,0),(-1,-1),10)]))
    first = [identity_table, band, Spacer(1,10)]
    if report.get('senior_staff'):
        from app.staff_monitoring_brief import SENIOR_CONTEXT
        senior_note = table([[[p('SENIOR STAFF DEVELOPMENT','label'),p(brief.get('senior_context') or SENIOR_CONTEXT,'small')]]], [WIDTH], False)
        senior_note.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),PALE)]))
        first += [senior_note,Spacer(1,5)]
    first += [p('Overall assessment','h2'),p(brief['overview'])]
    coverage = report['coverage']
    metric_style = ParagraphStyle('metric',parent=styles['body'],fontName='PathBold',fontSize=17,leading=21,textColor=BLUE,spaceAfter=0)
    metrics = [('total_sessions','Sessions worked'),('assessed_sessions','Individually assessed sessions'),
               ('assessment_records','Individual assessments'),('discrepancies','Linked discrepancies')]
    counts = table([[Paragraph(str(coverage.get(key,0)),metric_style) for key,_ in metrics],
                    [p(label,'small') for _,label in metrics]], [WIDTH/4]*4, False)
    counts.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),PALE),('LINEBELOW',(0,0),(-1,0),0,PALE)]))
    first += [Spacer(1,5),counts,p('Your contribution','h2')]
    # Evidence counts are period-wide and are never attached to a register row.
    participation = [[p('Role','label'),p('Onsite','label'),p('Online','label'),p('Online at exam centre','label')]]
    by_role = {}
    for item in report['participation']:
        by_role.setdefault(item['role'], {})[item['format']] = item['count']
    for role, counts in sorted(by_role.items()):
        participation.append([p(role,'small')] + [p(counts.get(fmt, '—'),'small') for fmt in ['Onsite','Online','Online at exam centre']])
    if by_role:
        first += [table(participation,[166,76,76,181])]
    else:
        first += [p('No confirmed past sessions in the selected period.','small')]
    strengths = [p('Strengths to maintain','h2')]
    for text in brief['strengths'] or ['Individual strengths cannot yet be established fairly. This reflects limited evidence rather than a negative assessment.']:
        strengths += [p(text)]
    priorities = [p('Priorities for improvement','h2')]
    for i, text in enumerate(brief['priorities'],1):
        priorities += [p(f'{i:02d} / {text}')]
    if not brief['priorities']:
        priorities += [p('Maintain the documented standards and seek specific guidance as you prepare for future assignments.')]
    columns = Table([[strengths,priorities]],colWidths=[WIDTH*.45,WIDTH*.55],hAlign='LEFT')
    columns.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(0,0),0),
                                ('RIGHTPADDING',(0,0),(0,0),18),('LEFTPADDING',(1,0),(1,0),14),
                                ('RIGHTPADDING',(1,0),(1,0),0),('LINEBEFORE',(1,0),(1,0),.5,LINE)]))
    first += [Spacer(1,6),columns]
    second = [p('ASSESSMENT & NEXT STEPS','label'),p('Build on strengths.\nFocus your development.','h1')]
    rows = [[p('Performance dimension','label'),p('Assessment','label')]]
    for dimension in report['dimensions']:
        rows.append([p(dimension['label'],'small'),rating_paragraph(dimension['rating'])])
    second += [table(rows,[WIDTH*.6,WIDTH*.4]),p('Your development priorities','h2')]
    for index,item in enumerate(brief['development_plan'],1):
        second += [KeepTogether([p(f"{index:02d} / {item['focus']}",'label'),p(item['action']),p('Success measure: '+item['success'],'small'),Spacer(1,4)])]
    if not brief['development_plan']:
        second += [p('Maintain preparation and procedural standards. Use future assignments to build consistency and request targeted guidance where needed.')]
    second += [Spacer(1,7),p('Use this feedback to guide future preparation and development. The assessment applies to the areas for which individual evidence is available; unassessed areas remain open. The internal team manages the correction of existing materials discrepancies.','small')]
    register_note = p('This register records participation only. The feedback and evidence totals apply to the period as a whole and are not linked to individual sessions or evaluators.','small')
    register_note.keepWithNext = True
    second += [p('Participation register','h2'),register_note]
    session_rows = [[p(label,'label') for label in ['Date','Exam session','Format','Role']]]
    for item in report['sessions']:
        session_rows.append([p(item[key],'small') for key in ['date','name','format','role']])
    if report['sessions']:
        second += [table(session_rows,[67,217,106,109])]
    else:
        second += [p('No confirmed past sessions in the selected period.','small')]
    logo = Path(__file__).parent/'static'/'img'/'path-logo-white-transparent.png'
    def page(canvas, doc):
        w,h = doc.pagesize
        canvas.saveState();canvas.setFillColor(BLUE);canvas.rect(0,h-72,w,72,fill=1,stroke=0)
        if logo.exists():
            reader=ImageReader(str(logo));iw,ih=reader.getSize();scale=min(108/iw,46/ih)
            canvas.drawImage(reader,48,h-36-ih*scale/2,width=iw*scale,height=ih*scale,mask='auto')
        canvas.setFillColor(colors.white);canvas.setFont('PathBold',8)
        canvas.drawRightString(w-48,h-32,'STAFF PERFORMANCE & DEVELOPMENT')
        canvas.setFont('PathBody',7);canvas.drawRightString(w-48,h-46,'PATH EXAMINATIONS / '+report['period'])
        canvas.setStrokeColor(LINE);canvas.line(48,40,w-48,40)
        canvas.setFillColor(MUTED);canvas.setFont('PathBody',7)
        canvas.drawString(48,25,'Personal feedback · Preparation, performance and professional growth')
        canvas.restoreState()
    class NumberedCanvas(Canvas):
        def __init__(self,*args,**kwargs):
            super().__init__(*args,**kwargs)
            self.pages=[]

        def showPage(self):
            self.pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total=len(self.pages)
            for state in self.pages:
                self.__dict__.update(state)
                self.saveState();self.setFillColor(MUTED);self.setFont('PathBody',7)
                self.drawRightString(547.28,25,f'{self._pageNumber} / {total}')
                self.restoreState()
                super().showPage()
            super().save()

    # Keep the overview compact when possible; never make type tiny to force a page limit.
    frame=KeepInFrame(WIDTH,FRAME_HEIGHT,first,mode='shrink',hAlign='LEFT',vAlign='TOP')
    frame.wrapOn(Canvas(BytesIO()),WIDTH-12,FRAME_HEIGHT)
    opening=[frame] if getattr(frame,'_scale',1)<=1.17 else first
    output=BytesIO()
    doc=SimpleDocTemplate(output,pagesize=(595.28,841.89),leftMargin=48,rightMargin=48,topMargin=92,bottomMargin=46,
        title=f'Staff feedback | {name}',author='Path Examinations',subject='Individual strengths and development priorities',pageCompression=1)
    doc.build([*opening,PageBreak(),*second],onFirstPage=page,onLaterPages=page,canvasmaker=NumberedCanvas)
    return output.getvalue()
