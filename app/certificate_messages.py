"""WhatsApp text for the initial certificate contact; no delivery side effects."""

DOMESTIC_PAYMENT_URL='https://mpago.la/29CdP9r'
INTERNATIONAL_PAYMENT_URL='https://buy.stripe.com/dRm4gA4VudfOdwOeb32VG0A'
WEEKDAYS=('lunes','martes','miércoles','jueves','viernes','sábado','domingo')
MONTHS=('enero','febrero','marzo','abril','mayo','junio','julio','agosto','septiembre','octubre','noviembre','diciembre')


def spanish_date(value):
    return f'{WEEKDAYS[value.weekday()]} {value.day} de {MONTHS[value.month-1]} de {value.year}'


def initial_message(config,payment_date):
    if config['fees_payment'] and payment_date is None:
        return None
    names=config['names']
    institution=names[0] if len(names)==1 else ', '.join(names[:-1])+' y '+names[-1]
    sections=[]
    if config['paper'] and config['delivery']=='domestic':
        sections.append('📦 *DATOS PARA EL ENVÍO DE CERTIFICADOS*\n\n'
            'Para agilizar el despacho de sus certificados una vez que lleguen a nuestra oficina, les pedimos que nos compartan los siguientes datos. Es importante que nos indiquen una dirección donde siempre haya alguien disponible para recibirlos, incluso durante el mes de enero:\n\n'
            '- Calle:\n- Altura:\n- Ciudad:\n- Código postal:\n- Provincia:\n- Teléfono:\n- Información adicional para la entrega (si corresponde):')
    elif config['paper'] and config['delivery']=='international':
        sections.append('📦 *DATOS PARA EL ENVÍO DE CERTIFICADOS*\n\n'
            'Para agilizar el despacho de sus certificados una vez que lleguen a nuestra oficina, les pedimos que nos indiquen cómo prefieren recibirlos. Los envíos se realizarán *a través de DAC*.\n\n'
            '👉 *Retiro en sucursal:* les pedimos que nos indiquen en qué sucursal de DAC prefieren retirarlos y nos compartan los siguientes datos:\n\n'
            '- Cédula / ID:\n- Sucursal de DAC:\n- Teléfono:\n\n'
            '👉 *Envío a domicilio:* les solicitamos los siguientes datos. Es importante que nos indiquen una dirección donde haya alguien disponible para recibirlos, incluso durante el mes de enero:\n\n'
            '- Cédula / ID:\n- Calle:\n- Altura:\n- Ciudad:\n- Código postal:\n- Departamento:\n- Teléfono:\n- Información adicional para la entrega (si corresponde):')
    if config['paper'] and config['shipping_payment'] and config['delivery'] in {'domestic','international'}:
        link=DOMESTIC_PAYMENT_URL if config['delivery']=='domestic' else INTERNATIONAL_PAYMENT_URL
        sections.append('🔗 *PAGO DE LA GESTIÓN DEL ENVÍO*\n\n'
            'Como parte de los beneficios de nuestro programa de certificación, la gestión del envío de certificados se encuentra bonificada para instituciones con 30 o más candidatos inscriptos durante el año.\n\n'
            'Dado que en esta oportunidad no se alcanzó esa cantidad de inscripciones, les compartimos el *enlace para abonar el importe correspondiente* a la gestión del envío: '+link)
    if config['fees_payment']:
        sections.append('🤝 *PROGRAMA DE ACOMPAÑAMIENTO ECONÓMICO INSTITUCIONAL*\n\n'
            'Les compartimos el detalle del importe que recibirán en concepto de derechos de inscripción a examen, como parte de nuestro programa de acompañamiento económico institucional.\n\n'
            f'El pago se realizará el *{spanish_date(payment_date)}*. Para poder gestionarlo, necesitamos que nos compartan los siguientes datos:\n\n'
            '- Alias o CBU:\n- CUIL o CUIT:\n- Titular de la cuenta:\n- Email donde recibirán la notificación automática del pago:')
    intro='¡Esperamos que se encuentren muy bien! Estamos avanzando con las últimas gestiones del año'
    intro+= ' y queremos compartirles la siguiente información:' if sections else '.'
    return '\n\n'.join([f'¡Hola, equipo de {institution}! 👋',intro,*sections,
        '¡Muchas gracias por seguir confiando en Path Examinations y permitirnos acompañarlos un año más! 💙',
        'Cualquier consulta, ¡quedamos a disposición!','Saludos,\nBrenda'])


TRACKING_URLS={
    'domestic':('Correo Argentino','https://www.correoargentino.com.ar/formularios/e-commerce'),
    'international':('DAC','https://www.dac.com.uy/envios/rastrear'),
}


def notification_kind(config):
    """Digital decisions and both delivery milestones gate the final message."""
    if config['digital'] is None:return None
    paper=config['paper'] and config['delivery'] in TRACKING_URLS
    digital=config['digital'] is True
    if not paper and not digital:return None
    if paper and config['shipping_status']!='Dispatched':return None
    if digital and config['digital_status'] not in {'Released','Institution(s) notified'}:return None
    return 'combined' if paper and digital else 'paper' if paper else 'digital'


def notification_message(config,recess_enabled=False,return_date=None):
    kind=notification_kind(config)
    if not kind or recess_enabled and return_date is None:return None
    names=config['names'];institution=names[0] if len(names)==1 else ', '.join(names[:-1])+' y '+names[-1]
    sections=['*MENSAJE AUTOMÁTICO*',f'¡Hola, equipo de {institution}! 👋']
    congratulations='¡*Felicitaciones a sus estudiantes por este gran logro y a todo el equipo docente* por acompañarlos en su aprendizaje!'
    if kind=='digital':
        sections.extend([
            '¡Tenemos excelentes noticias! 🎉 Ya se encuentran *disponibles los certificados digitales* de sus candidatos.',
            'Podrán acceder a ellos y descargarlos desde el menú _*Results and certification*_ de la plataforma Sinapsis. 📲',
            congratulations+' Nos alegra mucho seguir siendo parte de este camino. 💙',
        ])
    else:
        carrier,url=TRACKING_URLS[config['delivery']]
        if kind=='combined':
            sections.extend([
                '¡Tenemos excelentes noticias! 🎉 *Los certificados impresos de sus candidatos ya están en camino y sus certificados digitales se encuentran disponibles en Sinapsis*.',
                '📲 *Certificados digitales:* podrán acceder a ellos y descargarlos desde el menú _*Results and certification*_ de la plataforma Sinapsis.',
            ])
            tracking=f'📦 *Certificados impresos:* podrán realizar el seguimiento del envío a través de {carrier} con los siguientes datos:'
        else:
            sections.append('¡Tenemos excelentes noticias! 🎉 *Los certificados de sus candidatos ya están en camino*.')
            tracking=f'📦 Podrán realizar el seguimiento del envío a través de {carrier} con los siguientes datos:'
        sections.extend([tracking,f'👉 *Sitio web:* {url}\n👉 *Número de seguimiento:*'])
        if kind=='combined':
            sections.extend([congratulations,'*Gracias por seguir confiando en Path Examinations*. ¡Nos alegra mucho ser parte de este camino de crecimiento compartido! 💙'])
        else:
            sections.extend([
                '¡Ya falta muy poco para que puedan celebrar este gran logro junto a sus estudiantes y sus familias! 🎓',
                '*Gracias por seguir confiando en Path Examinations* para acompañarlos en este camino de aprendizaje y crecimiento. 💙',
            ])
    if recess_enabled:
        sections.append('☀️ _*Les recordamos que nos encontramos en receso de verano. Este mensaje es automático. Retomaremos nuestras actividades el '+spanish_date(return_date)+', cuando estaremos nuevamente disponibles para atender sus consultas.*_')
        sections.append('¡Les deseamos un excelente verano!')
    sections.append('*Equipo de Path Examinations*')
    return '\n\n'.join(sections)
