"""
Hora de almuerzo (los clientes no agendan en esa franja) y citas que el dueño
agenda aunque se crucen con otra o estén fuera de horario.
"""
from datetime import datetime, time, timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.authentication.models import Usuario
from apps.citas.models import Cita
from apps.clientes.models import Cliente
from apps.servicios.models import Servicio

from .disponibilidad import horarios_disponibles
from .forms import ConfiguracionNegocioForm
from .models import ConfiguracionHorario, Especialista, HorarioEspecialista, Negocio


class _Base(TestCase):

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.admin = Usuario.objects.create_user(telefono='3000000000', password='x', nombre='Admin', email='a@a.com')
        self.negocio = Negocio.objects.create(
            administrador=self.admin, nombre='Spa', telefono='3000000000',
            horario_apertura=time(9, 0), horario_cierre=time(15, 0),
        )
        self.servicio = Servicio.objects.create(negocio=self.negocio, nombre='Corte', precio=10000, duracion_minutos=60)
        self.fecha = timezone.localdate() + timedelta(days=3)
        self.client.force_login(self.admin)

    def _dt(self, hhmm, fecha=None):
        return timezone.make_aware(datetime.strptime(f'{fecha or self.fecha} {hhmm}', '%Y-%m-%d %H:%M'))

    def _almuerzo(self, desde=time(12, 0), hasta=time(13, 0), dias=range(7)):
        for dia in range(7):
            ConfiguracionHorario.objects.update_or_create(
                negocio=self.negocio, dia_semana=dia,
                defaults={'esta_abierto': True, 'hora_apertura': time(9, 0), 'hora_cierre': time(15, 0),
                          'descanso_inicio': desde if dia in dias else None,
                          'descanso_fin': hasta if dia in dias else None},
            )


class AlmuerzoTests(_Base):

    def test_clientes_no_agendan_en_el_almuerzo(self):
        self._almuerzo()
        horas = horarios_disponibles(self.negocio, self.fecha, 60)
        # Servicio de 1 hora: no puede empezar 11:30, 12:00 ni 12:30 (pisaría el almuerzo)
        self.assertEqual(horas, ['09:00', '09:30', '10:00', '10:30', '11:00', '13:00', '13:30', '14:00'])

    def test_almuerzo_solo_los_dias_marcados(self):
        otro_dia = (self.fecha.weekday() + 1) % 7
        self._almuerzo(dias=[otro_dia])
        self.assertIn('12:00', horarios_disponibles(self.negocio, self.fecha, 60))

    def test_especialista_con_su_propio_almuerzo(self):
        laura = Especialista.objects.create(negocio=self.negocio, nombre='Laura', usa_horario_negocio=False)
        Especialista.objects.create(negocio=self.negocio, nombre='Sofía')
        HorarioEspecialista.objects.create(
            especialista=laura, dia_semana=self.fecha.weekday(), hora_apertura=time(9, 0), hora_cierre=time(15, 0),
            descanso_inicio=time(13, 0), descanso_fin=time(14, 0),
        )
        horas_laura = horarios_disponibles(self.negocio, self.fecha, 60, especialista=laura)
        self.assertNotIn('13:00', horas_laura)
        self.assertIn('12:00', horas_laura)
        # "Me da igual": a las 13:00 atiende Sofía
        self.assertIn('13:00', horarios_disponibles(self.negocio, self.fecha, 60, servicio=self.servicio))

    def _guardar_configuracion(self, **extra):
        datos = {k: v for k, v in ConfiguracionNegocioForm(instance=self.negocio).initial.items()
                 if v not in (None, '') and k not in ('logo', 'imagen_portada', 'qr_pago')}
        datos.update({'horario_apertura': '09:00', 'horario_cierre': '15:00', 'dia_lunes': 'on', 'dia_martes': 'on'})
        datos.update(extra)
        return self.client.post(reverse('public:admin_configuracion', args=[self.negocio.slug]), datos)

    def test_configurar_almuerzo_y_aplicarlo_a_todos_los_dias(self):
        dias = {f'almuerzo_dia_{n}': 'on' for n in range(7)}
        resp = self._guardar_configuracion(almuerzo_desde='12:00', almuerzo_hasta='13:00', **dias)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(
            sorted(ConfiguracionHorario.objects.filter(negocio=self.negocio).values_list('descanso_inicio', flat=True)),
            [time(12, 0)] * 7,
        )
        # Al volver a la pantalla, el almuerzo aparece cargado
        pantalla = self.client.get(reverse('public:admin_configuracion', args=[self.negocio.slug]))
        self.assertContains(pantalla, 'value="12:00"')
        self.assertContains(pantalla, 'Aplicar a todos los días')

    def test_quitar_almuerzo(self):
        self._almuerzo()
        self._guardar_configuracion()
        self.assertFalse(ConfiguracionHorario.objects.filter(negocio=self.negocio, descanso_inicio__isnull=False).exists())

    def test_almuerzo_fuera_del_horario_no_se_guarda(self):
        resp = self._guardar_configuracion(almuerzo_desde='16:00', almuerzo_hasta='17:00', almuerzo_dia_0='on')
        self.assertContains(resp, 'dentro del horario de atención')

    def test_almuerzo_incompleto(self):
        resp = self._guardar_configuracion(almuerzo_desde='12:00', almuerzo_dia_0='on')
        self.assertContains(resp, 'desde y hasta qué hora')

    def test_almuerzo_del_especialista_desde_su_formulario(self):
        datos = {'nombre': 'Laura', 'cargo': 'Estilista', 'orden': 0, 'esta_activo': 'on',
                 'almuerzo_desde': '13:00', 'almuerzo_hasta': '14:00'}
        for n in range(7):
            datos.update({f'dia_{n}_trabaja': '1', f'dia_{n}_desde': '09:00', f'dia_{n}_hasta': '18:00'})
        resp = self.client.post(reverse('public:especialista_crear', args=[self.negocio.slug]), datos)
        self.assertEqual(resp.status_code, 302)
        laura = Especialista.objects.get(nombre='Laura')
        self.assertEqual(set(laura.horarios.values_list('descanso_inicio', flat=True)), {time(13, 0)})

        datos['almuerzo_desde'], datos['almuerzo_hasta'] = '19:00', '20:00'
        resp = self.client.post(reverse('public:especialista_editar', args=[self.negocio.slug, laura.id]), datos)
        self.assertContains(resp, 'queda fuera del horario')

    def test_la_agenda_muestra_el_almuerzo(self):
        self._almuerzo()
        resp = self.client.get(reverse('public:admin_agenda', args=[self.negocio.slug]), {'fecha': self.fecha.isoformat()})
        self.assertContains(resp, f'"{self.fecha.isoformat()}_12:00"')
        self.assertContains(resp, '"descanso": true')


class CitaForzadaTests(_Base):

    def setUp(self):
        super().setUp()
        self.url = reverse('public:cita_nueva', args=[self.negocio.slug])
        self.cliente = Cliente.objects.create(negocio=self.negocio, nombre='Ana', telefono='3001111111')

    def _agendar(self, hora, **extra):
        return self.client.post(self.url, {
            'telefono': '310 555 1234', 'nombre': 'Carla Ruiz', 'servicio': self.servicio.id,
            'fecha': self.fecha.isoformat(), 'hora': hora, **extra,
        })

    def _cita_existente(self, hhmm='10:00'):
        return Cita.objects.create(
            negocio=self.negocio, cliente=self.cliente, servicio=self.servicio,
            fecha_hora=self._dt(hhmm), duracion_minutos=60, estado='confirmada',
        )

    def test_sin_forzar_no_se_cruza(self):
        self._cita_existente()
        resp = self._agendar('10:00')
        self.assertContains(resp, 'Agendar aunque se cruce')
        self.assertEqual(Cita.objects.count(), 1)

    def test_forzada_encima_de_otra_cita(self):
        self._cita_existente()
        resp = self._agendar('', forzar='1', hora_libre='10:00')
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Cita.objects.filter(fecha_hora=self._dt('10:00')).count(), 2)

    def test_forzada_fuera_de_horario_y_se_ve_en_la_agenda(self):
        resp = self._agendar('', forzar='1', hora_libre='07:15')
        self.assertEqual(resp.status_code, 302)
        cita = Cita.objects.get(fecha_hora=self._dt('07:15'))
        self.assertEqual(cita.estado, 'confirmada')

        agenda = self.client.get(reverse('public:admin_agenda', args=[self.negocio.slug]), {'fecha': self.fecha.isoformat()})
        # Va en el bloque de las 7:00, aunque el negocio abre a las 9:00
        self.assertContains(agenda, f'id="cell-{self.fecha.isoformat()}_07:00"')
        self.assertContains(agenda, f'"{self.fecha.isoformat()}_07:00"')
        self.assertContains(agenda, '"hora": "07:15"')

    def test_forzada_en_el_almuerzo(self):
        self._almuerzo()
        resp = self._agendar('', forzar='1', hora_libre='12:00')
        self.assertEqual(resp.status_code, 302)

    def test_forzada_no_acepta_horas_pasadas(self):
        ayer = (timezone.localdate() - timedelta(days=1)).isoformat()
        resp = self.client.post(self.url, {
            'telefono': '310 555 1234', 'nombre': 'Carla Ruiz', 'servicio': self.servicio.id,
            'fecha': ayer, 'forzar': '1', 'hora_libre': '10:00',
        })
        self.assertContains(resp, 'Esa hora ya pasó')
        self.assertFalse(Cita.objects.exists())

    def test_forzada_con_varios_especialistas_pide_con_quien_si_nadie_esta_libre(self):
        laura = Especialista.objects.create(negocio=self.negocio, nombre='Laura')
        Especialista.objects.create(negocio=self.negocio, nombre='Sofía')
        resp = self._agendar('', forzar='1', hora_libre='07:00')
        self.assertContains(resp, 'elige con quién va la cita')

        resp = self._agendar('', forzar='1', hora_libre='07:00', especialista=laura.id)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Cita.objects.get().especialista, laura)


class AvisoCitasEnAlmuerzoTests(_Base):
    """Al configurar el almuerzo, el dueño se entera de las citas que ya estaban en esa franja"""

    def setUp(self):
        super().setUp()
        self.cliente = Cliente.objects.create(negocio=self.negocio, nombre='Ana Gómez', telefono='3001111111')

    def _cita(self, hhmm, **extra):
        return Cita.objects.create(
            negocio=self.negocio, cliente=self.cliente, servicio=self.servicio,
            fecha_hora=self._dt(hhmm), duracion_minutos=60, **{'estado': 'confirmada', **extra}
        )

    def _guardar_almuerzo(self):
        datos = {k: v for k, v in ConfiguracionNegocioForm(instance=self.negocio).initial.items()
                 if v not in (None, '') and k not in ('logo', 'imagen_portada', 'qr_pago')}
        datos.update({'horario_apertura': '09:00', 'horario_cierre': '15:00',
                      'almuerzo_desde': '12:00', 'almuerzo_hasta': '13:00'})
        datos.update({f'almuerzo_dia_{n}': 'on' for n in range(7)})
        return self.client.post(reverse('public:admin_configuracion', args=[self.negocio.slug]), datos, follow=True)

    def test_avisa_las_citas_que_quedaron_en_el_almuerzo(self):
        cita = self._cita('11:30')  # 11:30 - 12:30: pisa el almuerzo
        self._cita('09:00')         # no lo pisa
        resp = self._guardar_almuerzo()
        self.assertContains(resp, '1 cita quedó en la hora de almuerzo')
        self.assertContains(resp, 'Ana Gómez')
        self.assertContains(resp, f'?fecha={self.fecha.isoformat()}')
        # La cita no se mueve ni se cancela
        cita.refresh_from_db()
        self.assertEqual((cita.estado, cita.fecha_hora), ('confirmada', self._dt('11:30')))

    def test_sin_citas_en_el_almuerzo_no_hay_aviso(self):
        self._cita('09:00')
        self.assertNotContains(self._guardar_almuerzo(), 'en la hora de almuerzo.')

    def test_canceladas_y_pasadas_no_cuentan(self):
        self._cita('12:00', estado='cancelada')
        self.assertNotContains(self._guardar_almuerzo(), 'en la hora de almuerzo.')

    def test_avisa_al_guardar_el_almuerzo_de_un_especialista(self):
        laura = Especialista.objects.create(negocio=self.negocio, nombre='Laura', usa_horario_negocio=False)
        Especialista.objects.create(negocio=self.negocio, nombre='Sofía')
        self._cita('13:00', especialista=laura)
        datos = {'nombre': 'Laura', 'cargo': 'Estilista', 'orden': 0, 'esta_activo': 'on',
                 'almuerzo_desde': '13:00', 'almuerzo_hasta': '14:00'}
        for n in range(7):
            datos.update({f'dia_{n}_trabaja': '1', f'dia_{n}_desde': '09:00', f'dia_{n}_hasta': '18:00'})
        resp = self.client.post(reverse('public:especialista_editar', args=[self.negocio.slug, laura.id]), datos, follow=True)
        self.assertContains(resp, '1 cita quedó en la hora de almuerzo')
        self.assertContains(resp, 'con Laura')
