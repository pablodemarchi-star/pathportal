import unittest
from datetime import date
from itertools import product
from app.certificate_messages import initial_message, DOMESTIC_PAYMENT_URL, INTERNATIONAL_PAYMENT_URL


class CertificateInitialMessageTest(unittest.TestCase):
    def config(self,**values):
        data=dict(names=['School A'],year=2026,paper=True,delivery='domestic',shipping_payment=True,fees_payment=True)
        data.update(values);return data

    def test_conditional_sections_and_payment_links_for_every_configuration(self):
        for paper,delivery,shipping,fees in product((False,True),('none','ceremony','domestic','international'),(False,True),(False,True)):
            with self.subTest(paper=paper,delivery=delivery,shipping=shipping,fees=fees):
                text=initial_message(self.config(paper=paper,delivery=delivery,shipping_payment=shipping,fees_payment=fees),date(2027,2,15))
                address=paper and delivery in {'domestic','international'}
                payment=address and shipping
                self.assertEqual('*DATOS PARA EL ENVÍO DE CERTIFICADOS*' in text,address)
                self.assertEqual('*PAGO DE LA GESTIÓN DEL ENVÍO*' in text,payment)
                self.assertEqual('*PROGRAMA DE ACOMPAÑAMIENTO ECONÓMICO INSTITUCIONAL*' in text,fees)
                self.assertEqual(DOMESTIC_PAYMENT_URL in text,payment and delivery=='domestic')
                self.assertEqual(INTERNATIONAL_PAYMENT_URL in text,payment and delivery=='international')
                self.assertTrue(text.endswith('Saludos,\nBrenda'))
                self.assertNotIn('&#',text);self.assertNotIn('**',text)

    def test_international_requests_id_and_phone_for_both_alternatives(self):
        text=initial_message(self.config(delivery='international',fees_payment=False),None)
        branch,home=text.split('👉 *Envío a domicilio:*')
        self.assertIn('*a través de DAC*',text)
        for section in (branch,home):
            self.assertIn('- Cédula / ID:',section);self.assertIn('- Teléfono:',section)
        self.assertIn('- Departamento:',home);self.assertIn('- Sucursal de DAC:',branch)

    def test_spanish_names_payment_date_and_no_fee_amount_are_preserved(self):
        text=initial_message(self.config(names=['School A','School B','School C']),date(2027,2,15))
        self.assertTrue(text.startswith('¡Hola, equipo de School A, School B y School C! 👋'))
        self.assertIn('*lunes 15 de febrero de 2027*',text)
        self.assertIn('Les compartimos el detalle del importe',text)
        self.assertIn('- Alias o CBU:',text);self.assertIn('- CUIL o CUIT:',text)
        two=initial_message(self.config(names=['A','B'],fees_payment=False),None)
        self.assertTrue(two.startswith('¡Hola, equipo de A y B!'))

    def test_no_applicable_sections_uses_an_intro_without_empty_information_promise(self):
        text=initial_message(self.config(paper=False,delivery='none',fees_payment=False),None)
        self.assertNotIn('la siguiente información',text)
        self.assertNotIn('DATOS PARA',text);self.assertNotIn('Sinapsis',text)
        self.assertIn('Estamos avanzando con las últimas gestiones del año.',text)
        self.assertIn('¡Muchas gracias por seguir confiando',text)

    def test_payment_date_is_required_only_for_fee_payment_groups(self):
        self.assertIsNone(initial_message(self.config(),None))
        self.assertIsNotNone(initial_message(self.config(fees_payment=False),None))


class CertificateNotificationMessageTest(unittest.TestCase):
    def config(self,**values):
        data=dict(names=['School A','School B'],paper=True,digital=True,delivery='domestic',digital_status='Released',shipping_status='Dispatched')
        data.update(values);return data

    def test_visibility_requires_every_applicable_milestone_and_digital_decision(self):
        from app.certificate_messages import notification_kind
        for digital,paper,delivery,digital_status,shipping_status in product((None,False,True),(False,True),('none','ceremony','domestic','international'),('Pending','In progress','Released','Institution(s) notified'),('Pending','Label issued','Dispatched')):
            with self.subTest(digital=digital,paper=paper,delivery=delivery,digital_status=digital_status,shipping_status=shipping_status):
                has_paper=paper and delivery in {'domestic','international'}
                expected=digital is not None and (digital or has_paper) and (not has_paper or shipping_status=='Dispatched') and (not digital or digital_status in {'Released','Institution(s) notified'})
                self.assertEqual(bool(notification_kind(self.config(digital=digital,paper=paper,delivery=delivery,digital_status=digital_status,shipping_status=shipping_status))),bool(expected))

    def test_messages_match_certificate_formats_and_transport_without_placeholder_noise(self):
        from app.certificate_messages import notification_message
        for delivery,digital in product(('domestic','international'),(False,True)):
            text=notification_message(self.config(delivery=delivery,digital=digital),True,date(2027,1,18))
            self.assertTrue(text.startswith('*MENSAJE AUTOMÁTICO*\n\n¡Hola, equipo de School A y School B! 👋'))
            self.assertIn('Correo Argentino' if delivery=='domestic' else 'DAC',text)
            self.assertIn('correoargentino.com.ar' if delivery=='domestic' else 'dac.com.uy/envios/rastrear',text)
            self.assertNotIn('dac.com.uy' if delivery=='domestic' else 'correoargentino.com.ar',text)
            self.assertIn('👉 *Número de seguimiento:*\n\n',text)
            self.assertEqual('Results and certification' in text,digital)
            self.assertIn('lunes 18 de enero de 2027',text)
            self.assertNotIn('&#',text);self.assertNotIn('**',text);self.assertTrue(text.endswith('*Equipo de Path Examinations*'))
        digital=notification_message(self.config(delivery='ceremony'))
        self.assertIn('*disponibles los certificados digitales* de sus candidatos',digital)
        self.assertNotIn('seguimiento',digital);self.assertNotIn('receso',digital);self.assertNotIn('excelente verano',digital)
        self.assertIsNone(notification_message(self.config(),True,None))
