"""
Agenda: las citas canceladas no se dibujan (se conservan y se pueden ver aparte)
"""
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from apps.citas.models import Cita
from apps.clientes.models import Cliente

from .tests_agendar_dueno import _a_las, _base


@patch('apps.notificaciones.services.NotificacionService')
class AgendaCanceladasTests(TestCase):

    def setUp(self):
        self.negocio, self.servicio = _base()
        self.client.force_login(self.negocio.administrador)
        mariana = Cliente.objects.create(negocio=self.negocio, nombre='Mariana', telefono='3001111111')
        # Canceló la cita del sábado a las 12 y volvió a agendar a la misma hora
        datos = dict(negocio=self.negocio, cliente=mariana, servicio=self.servicio,
                     fecha_hora=_a_las(2, 12), duracion_minutos=30)
        self.cancelada = Cita.objects.create(estado='cancelada', **datos)
        self.nueva = Cita.objects.create(estado='confirmada', **datos)
        self.url = reverse('public:admin_agenda', args=[self.negocio.slug])
        self.fecha = {'fecha': self.nueva.fecha_hora.date().isoformat()}

    def _ids_en_agenda(self, resp):
        return {c['id'] for celda in resp.context['calendario_grid'].values() for c in celda['citas']}

    def test_la_cancelada_no_se_dibuja(self, *mocks):
        resp = self.client.get(self.url, self.fecha)
        self.assertEqual(self._ids_en_agenda(resp), {self.nueva.id})
        self.assertEqual(resp.context['stats']['total'], 1)
        self.assertContains(resp, 'Ver canceladas (1)')
        # El registro se conserva
        self.assertTrue(Cita.objects.filter(id=self.cancelada.id, estado='cancelada').exists())

    def test_ver_canceladas_las_muestra(self, *mocks):
        resp = self.client.get(self.url, {**self.fecha, 'canceladas': '1'})
        self.assertEqual(self._ids_en_agenda(resp), {self.nueva.id, self.cancelada.id})
        self.assertEqual(resp.context['stats']['total'], 1)
        self.assertContains(resp, 'Ocultar canceladas')
        # La navegación de semanas conserva la opción
        self.assertContains(resp, '&canceladas=1" class="week-nav-btn"')

    def test_sin_canceladas_no_hay_enlace(self, *mocks):
        self.cancelada.delete()
        resp = self.client.get(self.url, self.fecha)
        self.assertNotContains(resp, 'Ver canceladas')
