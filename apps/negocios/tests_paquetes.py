"""
Varios servicios en una misma cita (paquete): se suman los minutos, lo atiende
una sola persona y el abono es la suma del abono de cada servicio.
"""
from datetime import datetime, time, timedelta
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.abonos.models import Abono
from apps.authentication.models import Usuario
from apps.citas.models import Cita
from apps.clientes.models import Cliente
from apps.servicios.models import Servicio

from . import disponibilidad as d
from .models import Especialista, Negocio


def _a_las(fecha, hora, minuto=0):
    return timezone.make_aware(datetime.combine(fecha, time(hora, minuto)))


@patch('apps.notificaciones.services.NotificacionService')
class PaquetesTests(TestCase):

    def setUp(self):
        from django.core.cache import cache
        cache.clear()  # límite de reservas por IP
        self.admin = Usuario.objects.create_user(telefono='3000000000', password='x', nombre='Admin', email='a@a.com')
        self.negocio = Negocio.objects.create(
            administrador=self.admin, nombre='Spa', telefono='3000000000',
            horario_apertura=time(9, 0), horario_cierre=time(12, 0),
        )
        # Uñas pide un abono de $6.000; Corte no pide abono
        self.unas = Servicio.objects.create(
            negocio=self.negocio, nombre='Uñas', precio=20000, duracion_minutos=60,
            requiere_abono=True, monto_abono=6000,
        )
        self.corte = Servicio.objects.create(negocio=self.negocio, nombre='Corte', precio=15000, duracion_minutos=30)
        self.paquete = f'{self.unas.id},{self.corte.id}'
        self.cliente = Cliente.objects.create(negocio=self.negocio, nombre='Ana', telefono='3001111111')
        self.dia = timezone.localdate() + timedelta(days=3)

    def _cita_existente(self, hora, minuto=0, especialista=None):
        return Cita.objects.create(
            negocio=self.negocio, cliente=self.cliente, servicio=self.corte,
            fecha_hora=_a_las(self.dia, hora, minuto), duracion_minutos=30,
            estado='confirmada', especialista=especialista,
        )

    def _horas(self, servicio, **extra):
        resp = self.client.get(reverse('public:disponibilidad_api', args=[self.negocio.slug]),
                               {'fecha': self.dia.isoformat(), 'servicio': servicio, **extra})
        return resp.json()['horarios']

    def _reservar(self, hora, servicio=None, especialista=''):
        return self.client.post(reverse('public:agendar', args=[self.negocio.slug]), {
            'telefono': '3001111111', 'servicio': servicio or self.paquete,
            'fecha': self.dia.isoformat(), 'hora': hora, 'especialista': especialista,
        })

    # ---- Horarios ----
    def test_las_horas_suman_los_minutos_del_paquete(self, *mocks):
        self._cita_existente(11)  # ocupado de 11:00 a 11:30
        solo_unas = self._horas(self.unas.id)
        paquete = self._horas(self.paquete)  # 90 minutos
        self.assertIn('10:00', solo_unas)
        self.assertNotIn('10:00', paquete)  # 10:00-11:30 choca con la de las 11
        self.assertIn('09:30', paquete)

    def test_servicio_que_no_existe_en_el_paquete(self, *mocks):
        resp = self.client.get(reverse('public:disponibilidad_api', args=[self.negocio.slug]),
                               {'fecha': self.dia.isoformat(), 'servicio': f'{self.unas.id},99999'})
        self.assertEqual(resp.status_code, 400)

    # ---- Reserva desde la vitrina ----
    def test_reserva_de_paquete_crea_una_sola_cita(self, *mocks):
        self._reservar('09:00')
        cita = Cita.objects.get()
        self.assertEqual(cita.duracion_minutos, 90)
        self.assertEqual(cita.servicios_texto, 'Corte + Uñas')  # en el orden del negocio
        self.assertTrue(cita.es_paquete)
        self.assertEqual(cita.precio_total, 35000)
        # Abono: solo el de Uñas (Corte no pide)
        self.assertEqual(cita.estado, 'pendiente_abono')
        self.assertEqual(Abono.objects.get(cita=cita).monto, 6000)
        self.assertEqual(cita.saldo_pendiente, 35000)

    def test_paquete_que_no_cabe_se_rechaza(self, *mocks):
        self._cita_existente(11)
        self._reservar('10:30')  # 10:30-12:00 choca con la de las 11
        self.assertEqual(Cita.objects.count(), 1)

    def test_servicio_de_coordinacion_directa_no_va_en_paquete(self, *mocks):
        self.corte.requiere_contacto_directo = True
        self.corte.save()
        self._reservar('09:00')
        self.assertFalse(Cita.objects.exists())

    # ---- Especialistas: una sola persona hace todo el paquete ----
    def test_solo_quien_hace_todos_los_servicios(self, *mocks):
        laura = Especialista.objects.create(negocio=self.negocio, nombre='Laura')
        laura.servicios.set([self.unas])
        sofia = Especialista.objects.create(negocio=self.negocio, nombre='Sofía')
        sofia.servicios.set([self.unas, self.corte])
        self.assertEqual(d.especialistas_para(self.negocio, [self.unas, self.corte]), [sofia])

        self._reservar('09:00', especialista='cualquiera')
        self.assertEqual(Cita.objects.get().especialista, sofia)

    def test_sin_quien_haga_todo_no_hay_horas(self, *mocks):
        for nombre, servicio in (('Laura', self.unas), ('Sofía', self.corte)):
            Especialista.objects.create(negocio=self.negocio, nombre=nombre).servicios.set([servicio])
        self.assertEqual(self._horas(self.paquete), [])
        self._reservar('09:00', especialista='cualquiera')
        self.assertFalse(Cita.objects.exists())

    # ---- Panel del dueño ----
    def test_la_agenda_muestra_el_paquete(self, *mocks):
        self._reservar('09:00')
        self.client.force_login(self.admin)
        resp = self.client.get(reverse('public:admin_agenda', args=[self.negocio.slug]), {'fecha': self.dia.isoformat()})
        textos = [c['servicio'] for celda in resp.context['calendario_grid'].values() for c in celda['citas']
                  if not c.get('es_continuacion')]
        self.assertEqual(textos, ['Corte + Uñas'])

    def test_el_dueno_agenda_un_paquete(self, *mocks):
        self.client.force_login(self.admin)
        self.client.post(reverse('public:cita_nueva', args=[self.negocio.slug]), {
            'telefono': '3005552222', 'nombre': 'Marta', 'servicio': [self.corte.id, self.unas.id],
            'fecha': self.dia.isoformat(), 'hora': '09:00',
        })
        cita = Cita.objects.get()
        self.assertEqual(cita.duracion_minutos, 90)
        self.assertEqual(cita.servicios_texto, 'Corte + Uñas')
        self.assertEqual(cita.estado, 'confirmada')  # no pidió anticipo

    def test_el_dueno_ve_el_formulario_con_varios_servicios(self, *mocks):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse('public:cita_nueva', args=[self.negocio.slug]),
                               {'servicio': [self.corte.id, self.unas.id]})
        self.assertContains(resp, 'Agregar otro servicio')
        self.assertEqual(resp.context['form']['servicios'], [str(self.corte.id), str(self.unas.id)])

    # ---- La clienta mueve su paquete ----
    def test_mover_un_paquete_conserva_sus_servicios(self, *mocks):
        self._reservar('09:00')
        cita = Cita.objects.get()
        self.client.post(reverse('public:editar_cita_cliente', args=[self.negocio.slug, cita.id]), {
            'fecha': self.dia.isoformat(), 'hora': '10:30',
        })
        cita.refresh_from_db()
        self.assertEqual(timezone.localtime(cita.fecha_hora).strftime('%H:%M'), '10:30')
        self.assertEqual(cita.servicios_texto, 'Corte + Uñas')
        self.assertEqual(cita.duracion_minutos, 90)

    def test_al_mover_un_paquete_las_horas_usan_su_duracion(self, *mocks):
        self._reservar('09:00')
        cita = Cita.objects.get()
        self._cita_existente(11)
        # La página de edición pide horas con el servicio principal y el id de la cita
        horas = self._horas(cita.servicio_id, cita=cita.id)
        self.assertIn('09:30', horas)
        self.assertNotIn('10:00', horas)  # 10:00-11:30 no cabe

    def test_borrar_servicio_de_un_paquete_lo_desactiva(self, *mocks):
        self._reservar('09:00')
        self.client.force_login(self.admin)
        self.client.post(reverse('public:servicio_eliminar', args=[self.negocio.slug, self.unas.id]))
        self.unas.refresh_from_db()
        self.assertFalse(self.unas.esta_activo)
