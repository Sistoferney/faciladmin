"""
Hasta cuántos días adelante pueden agendar los clientes desde la vitrina.
El dueño puede agendar cualquier fecha desde el panel.
"""
from datetime import datetime, time, timedelta
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.authentication.models import Usuario
from apps.citas.models import Cita
from apps.clientes.models import Cliente
from apps.servicios.models import Servicio

from .forms import ConfiguracionNegocioForm
from .models import Negocio


@patch('apps.citas.signals.enviar_confirmacion_cita', create=True)
@patch('apps.notificaciones.services.NotificacionService')
class LimiteDeReservaTests(TestCase):

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.admin = Usuario.objects.create_user(telefono='3000000000', password='x', nombre='Admin', email='a@a.com')
        self.negocio = Negocio.objects.create(
            administrador=self.admin, nombre='Spa', telefono='3000000000',
            horario_apertura=time(9, 0), horario_cierre=time(18, 0),
        )
        self.servicio = Servicio.objects.create(negocio=self.negocio, nombre='Corte', precio=10000, duracion_minutos=30)
        self.hoy = timezone.localdate()

    def _horas(self, fecha):
        return self.client.get(
            reverse('public:disponibilidad_api', args=[self.negocio.slug]),
            {'fecha': fecha.isoformat(), 'servicio': self.servicio.id},
        ).json()

    def _fechas(self, fecha):
        return self.client.get(
            reverse('public:fechas_disponibles_api', args=[self.negocio.slug]),
            {'servicio': self.servicio.id, 'year': fecha.year, 'month': fecha.month},
        ).json()

    def _agendar(self, fecha):
        return self.client.post(reverse('public:agendar', args=[self.negocio.slug]), {
            'nombre': 'Beto', 'telefono': '3002222222', 'servicio': self.servicio.id,
            'fecha': fecha.isoformat(), 'hora': '10:00',
        }, follow=True)

    def test_un_mes_por_defecto(self, *mocks):
        self.assertEqual(self.negocio.dias_maximos_reserva, 30)
        self.assertEqual(self.negocio.fecha_maxima_reserva, self.hoy + timedelta(days=30))

    def test_sin_horas_despues_del_limite(self, *mocks):
        self.assertTrue(self._horas(self.hoy + timedelta(days=30))['horarios'])
        respuesta = self._horas(self.hoy + timedelta(days=31))
        self.assertEqual(respuesta['horarios'], [])
        self.assertTrue(respuesta['fuera_de_plazo'])

    def test_el_calendario_no_ofrece_dias_despues_del_limite(self, *mocks):
        self.negocio.dias_maximos_reserva = 7
        self.negocio.save()
        limite = self.hoy + timedelta(days=7)
        for mes in {self.hoy, limite + timedelta(days=1)}:
            respuesta = self._fechas(mes)
            self.assertEqual(respuesta['fecha_maxima'], limite.isoformat())
            self.assertTrue(all(f <= limite.isoformat() for f in respuesta['fechas']))

    def test_el_servidor_rechaza_una_reserva_fuera_de_plazo(self, *mocks):
        resp = self._agendar(self.hoy + timedelta(days=45))
        self.assertContains(resp, 'Puedes agendar hasta el')
        self.assertFalse(Cita.objects.exists())

    def test_dentro_del_plazo_si_agenda(self, *mocks):
        self._agendar(self.hoy + timedelta(days=10))
        self.assertEqual(Cita.objects.count(), 1)

    def test_reprogramar_desde_mis_citas_respeta_el_limite(self, *mocks):
        cliente = Cliente.objects.create(negocio=self.negocio, nombre='Ana', telefono='3001111111')
        cita = Cita.objects.create(
            negocio=self.negocio, cliente=cliente, servicio=self.servicio, estado='confirmada',
            fecha_hora=timezone.make_aware(datetime.combine(self.hoy + timedelta(days=5), time(10, 0))),
            duracion_minutos=30,
        )
        self.client.post(reverse('public:mis_citas', args=[self.negocio.slug]), {'usuario': '3001111111'})
        url = reverse('public:editar_cita_cliente', args=[self.negocio.slug, cita.id])
        self.assertContains(self.client.get(url), f'max="{self.negocio.fecha_maxima_reserva.isoformat()}"')

        resp = self.client.post(url, {
            'servicio': self.servicio.id, 'fecha': (self.hoy + timedelta(days=60)).isoformat(), 'hora': '10:00',
        }, follow=True)
        self.assertContains(resp, 'Puedes agendar hasta el')
        cita.refresh_from_db()
        self.assertEqual(timezone.localtime(cita.fecha_hora).date(), self.hoy + timedelta(days=5))

    def test_el_dueno_ve_horas_y_agenda_mas_alla_del_limite(self, *mocks):
        self.client.force_login(self.admin)
        lejos = self.hoy + timedelta(days=90)
        self.assertTrue(self._horas(lejos)['horarios'])
        resp = self.client.post(reverse('public:cita_nueva', args=[self.negocio.slug]), {
            'telefono': '310 555 1234', 'nombre': 'Carla Ruiz', 'servicio': self.servicio.id,
            'fecha': lejos.isoformat(), 'hora': '10:00',
        })
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Cita.objects.count(), 1)

    def test_se_configura_desde_horarios(self, *mocks):
        self.client.force_login(self.admin)
        url = reverse('public:admin_configuracion', args=[self.negocio.slug])
        self.assertContains(self.client.get(url), 'Con cuánta anticipación pueden agendar')
        datos = {k: v for k, v in ConfiguracionNegocioForm(instance=self.negocio).initial.items()
                 if v not in (None, '') and k not in ('logo', 'imagen_portada', 'qr_pago')}
        datos.update({'horario_apertura': '09:00', 'horario_cierre': '18:00', 'dias_maximos_reserva': '15'})
        self.client.post(url, datos)
        self.negocio.refresh_from_db()
        self.assertEqual(self.negocio.dias_maximos_reserva, 15)

    def test_la_vitrina_avisa_hasta_cuando_se_puede_agendar(self, *mocks):
        resp = self.client.get(reverse('public:agendar', args=[self.negocio.slug]))
        self.assertContains(resp, 'Puedes agendar hasta el')
