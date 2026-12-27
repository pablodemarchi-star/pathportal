"""Public, bilingual congratulations gated by the live Results release workflow."""
from io import BytesIO
from math import cos, sin, pi
from flask import Blueprint, abort, current_app, has_request_context, jsonify, render_template, request, send_file, url_for
from app import models as m

bp = Blueprint('results_celebration', __name__)
COPY = {
    'es': dict(title='¡Felicitaciones!', eyebrow='UN NUEVO CAPÍTULO', heading=['Tu esfuerzo', 'merece', 'celebrarse.'],
        message='Felicitaciones por tu compromiso, tu dedicación y todo lo que aprendiste en tus exámenes de inglés.',
        available='RESULTADOS DISPONIBLES', sinapsis='Tu institución ya puede consultar los resultados en Sinapsis.',
        footer='Seguí creciendo. Seguí llegando más lejos.', share='Compartir enlace', copied='¡Enlace copiado!',
        download='Descargar video', poster='Descargar imagen', pause='Pausar animación', play='Reproducir animación',
        saving='Preparando tu video…', saved='Video listo. ¡Compartilo con tu comunidad!',
        failed='No se pudo preparar el video. Volvé a intentarlo manteniendo esta página abierta.',
        unsupported='Este navegador no permite descargar video. Podés compartir el enlace o descargar la imagen.',
        clipboard='Copiá este enlace para compartir la felicitación:', checking='Verificando disponibilidad…',
        locked='Esta felicitación ya no está disponible. Consultá con tu institución.',
        hint='Una celebración para compartir. Video vertical de 8 segundos, sin sonido.',
        progress='Grabando', share_text='¡Celebramos el esfuerzo y los logros en nuestros exámenes de inglés!',
        cancel='Cancelar descarga', cancelled='Descarga cancelada.', new_tab='Abrir felicitación',
        panel='Un logro para celebrar', pending='La felicitación se habilitará cuando Path complete la liberación de los resultados.',
        panel_description='Compartí una felicitación animada con tus candidatos. Podés descargar el video o compartir su enlace.',
        institutions='Elegí tu institución', no_institutions='La felicitación estará disponible cuando se configure tu institución.',
        unavailable='Este enlace de resultados no está disponible.', language='Idioma de la felicitación'),
    'en': dict(title='Congratulations!', eyebrow='YOUR NEXT CHAPTER', heading=['Your effort', 'deserves', 'a celebration.'],
        message='Congratulations on your commitment, your dedication and everything you learned through your English exams.',
        available='RESULTS ARE HERE', sinapsis='Your institution can now view the results in Sinapsis.',
        footer='Keep growing. Keep going further.', share='Share link', copied='Link copied!',
        download='Download video', poster='Download image', pause='Pause animation', play='Play animation',
        saving='Preparing your video…', saved='Your video is ready. Share it with your community!',
        failed='We could not prepare the video. Try again and keep this page open.',
        unsupported='This browser cannot download video. You can share the link or download the image.',
        clipboard='Copy this link to share the celebration:', checking='Checking availability…',
        locked='This celebration is no longer available. Please contact your institution.',
        hint='A celebration worth sharing. An 8-second vertical video, without sound.',
        progress='Recording', share_text='Celebrating the effort and achievements in our English exams!',
        cancel='Cancel download', cancelled='Download cancelled.', new_tab='Open celebration',
        panel='An achievement worth celebrating', pending='The celebration will be available once Path completes Results release.',
        panel_description='Share an animated congratulations message with your candidates. Download the video or share its link.',
        institutions='Choose your institution', no_institutions='The celebration will be available once your institution is configured.',
        unavailable='This results link is unavailable.', language='Celebration language'),
}


def language():
    return 'es' if request.args.get('lang') == 'es' else 'en'


def released_context(record):
    from app.results_tracking import raw_summaries
    from app.results_communication import contexts
    if not record.id:
        return dict(released=False)
    if not has_request_context():
        with current_app.test_request_context():
            return contexts([record], raw_summaries([record]))[record.id]
    return contexts([record], raw_summaries([record]))[record.id]


def institution_options(record):
    """Only real institutions on this session may personalize the public piece."""
    from app.post_attendance import institution_key
    values, seen = [], set()
    configured = m.ExamFeedbackInstitution.query.filter_by(exam_session_id=record.id, active=True).order_by(m.ExamFeedbackInstitution.id).all()
    attendance = m.AttendanceInstitution.query.filter_by(exam_session_id=record.id, is_main=False).order_by(m.AttendanceInstitution.id).all()
    # Configured names remain authoritative if an old Attendance copy is renamed.
    inactive = {institution_key(row.name) for row in m.ExamFeedbackInstitution.query.filter_by(exam_session_id=record.id, active=False).all()}
    for prefix, rows in [('f', configured), ('a', attendance)]:
        for row in rows:
            key = institution_key(row.name)
            if not key or key in seen or prefix == 'a' and key in inactive:
                continue
            seen.add(key)
            values.append(dict(key=f'{prefix}-{row.id}', name=row.name))
    return values


def journey_card(record, external, lang, public_share=None):
    from app.routes import journey_share_for_session
    share = public_share or journey_share_for_session(record.id, 'external_public' if external else 'public')
    ready = released_context(record)['released']
    enabled = bool(ready and share and share.is_enabled and not share.revoked_at)
    options = institution_options(record) if external else []
    def link(institution=None):
        if not enabled or not has_request_context():
            return ''
        fields = dict(token=share.token, lang=lang, _external=True)
        if institution:fields['institution'] = institution
        return url_for('results_celebration.view', **fields)
    return dict(enabled=enabled, released=ready, external=external, copy=COPY[lang],
        url=link() if not external else '',
        options=[dict(item, url=link(item['key'])) for item in options])


def public_context(token):
    share = m.ExamSessionJourneyShare.query.filter_by(token=token).first()
    if not share or share.audience not in {'public', 'external_public'}:
        abort(404)
    if not share.is_enabled or share.revoked_at:
        abort(410)
    record = share.exam_session
    if not record or record.format not in {'Onsite', 'Online', 'Online at exam centre'} or not released_context(record)['released']:
        abort(404)
    institution = request.args.get('institution', '')
    name = ''
    if share.audience == 'external_public':
        item = next((item for item in institution_options(record) if item['key'] == institution), None)
        if not item:abort(404)
        name = item['name']
    elif institution:
        abort(404)
    lang = language()
    fields = dict(token=share.token, lang=lang, _external=True)
    if institution:fields['institution'] = institution
    return dict(language=lang, copy=COPY[lang], session_name=record.exam_session_name,
        institution_name=name, date=record.session_date.strftime('%d/%m/%Y'), year=record.session_date.year,
        share_url=url_for('results_celebration.view', **fields),
        status_url=url_for('results_celebration.status', **fields),
        poster_url=url_for('results_celebration.poster', **fields),
        logo_url=url_for('static', filename='img/path-logo-white-transparent.png'))


@bp.after_request
def private_response(response):
    response.headers['Cache-Control'] = 'private, no-store'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['X-Robots-Tag'] = 'noindex, nofollow'
    return response


@bp.errorhandler(404)
@bp.errorhandler(410)
def unavailable(error):
    return render_template('results_celebration.html', celebration=None, copy=COPY[language()], lang=language()), error.code


@bp.get('/exam-results/<token>')
def view(token):
    data = public_context(token)
    return render_template('results_celebration.html', celebration=data, copy=data['copy'], lang=data['language'])


@bp.get('/exam-results/<token>/status')
def status(token):
    public_context(token)
    return jsonify(ok=True)


def render_poster(data):
    """A matching 9:16 image for social previews and browsers without video export."""
    from PIL import Image, ImageDraw, ImageFont
    image = Image.new('RGB', (720, 1280), '#071325')
    draw = ImageDraw.Draw(image)
    for y in range(1280):
        ratio = y / 1280
        draw.line((0,y,720,y), fill=(int(7+5*ratio), int(19+30*ratio), int(37+33*ratio)))
    draw.rounded_rectangle((26,26,694,1254), radius=28, outline='#2c5667', width=2)
    draw.ellipse((470,-100,960,390), outline='#226377', width=3)
    draw.ellipse((-270,870,180,1320), outline='#226377', width=3)
    logo = Image.open(current_app.static_folder+'/img/path-logo-white-transparent.png').convert('RGBA')
    logo.thumbnail((230,84))
    image.paste(logo,(54,55),logo)
    def text(value, x, y, size, color='#f5f8f7', max_width=612):
        font = ImageFont.load_default(size=size)
        while font.getlength(value)>max_width and size>12:
            size-=1; font=ImageFont.load_default(size=size)
        draw.text((x,y),value,font=font,fill=color)
    def block(value,x,y,size,height,color='#f5f8f7'):
        while True:
            font=ImageFont.load_default(size=size)
            lines=[];line=''
            for word in value.split():
                if font.getlength(word)>612:
                    if line:lines.append(line);line=''
                    for char in word:
                        if font.getlength(line+char)>612:lines.append(line);line=''
                        line+=char
                elif line and font.getlength(line+' '+word)>612:
                    lines.append(line);line=word
                else:line=(line+' '+word).strip()
            if line:lines.append(line)
            if len(lines)*size*1.25<=height or size<=12:break
            size-=1
        for index,line in enumerate(lines):draw.text((x,y+index*size*1.25),line,font=font,fill=color)
    text(data['copy']['eyebrow'],54,181,19,'#6de0d4')
    points=[]
    for i in range(8):
        a=-pi/2+i*pi/4;r=82 if i%2==0 else 25
        points.append((578+cos(a)*r,300+sin(a)*r))
    draw.polygon(points, fill='#ead29b')
    for i,line in enumerate(data['copy']['heading']):text(line,50,277+i*85,77)
    text(data['copy']['title'],54,570,35,'#6de0d4')
    block(data['session_name'],54,702,37,100)
    if data['institution_name']:block(data['institution_name'],54,818,28,62,'#c6d7dc')
    text(data['date'],54,902,21,'#9ab6c2')
    draw.rounded_rectangle((52,953,668,1093),radius=20,fill='#123f49',outline='#2b716e',width=2)
    text(data['copy']['available'],78,975,21,'#89e9d7')
    words=data['copy']['sinapsis'].split();lines=[];line=''
    for word in words:
        candidate=(line+' '+word).strip()
        if ImageFont.load_default(size=24).getlength(candidate)>555 and line:lines.append(line);line=word
        else:line=candidate
    lines.append(line)
    for i,line in enumerate(lines):text(line,78,1020+31*i,24)
    text(data['copy']['footer'],54,1135,24,'#e8d3a2')
    text('PATH INTERNATIONAL EXAMINATIONS',54,1190,16,'#85a3b1')
    output=BytesIO();image.save(output,format='PNG');output.seek(0)
    return output


@bp.get('/exam-results/<token>/poster.png')
def poster(token):
    data = public_context(token)
    return send_file(render_poster(data), mimetype='image/png', download_name='Path-results.png')
