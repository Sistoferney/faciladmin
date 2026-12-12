"""
Vistas de administración personalizadas para cada mini-página
Panel de administración intuitivo para dueños de negocios
"""
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.contrib import messages
from django.utils import timezone
from django.db.models import Count, Sum, Q
from datetime import timedelta
from .models import Negocio, BloqueoAgenda
from apps.servicios.models import Servicio
from apps.clientes.models import Cliente
from apps.citas.models import Cita, ultimas_observaciones
from apps.abonos.models import Abono
from apps.core.formato import hora_12, parsear_monto, pesos
from apps.notificaciones import pendientes
from apps.core.whatsapp import enlace_negocio_a_cliente
from apps.notificaciones.tasks import (
    enviar_notificacion_confirmacion_abono,
    notificar_cambio_cita,
    programar_notificacion,
)

import logging

logger = logging.getLogger(__name__)


def _avisar_cliente(cita, tarea, *args):
    """
    Avisa al cliente de un cambio en su cita solo si la cita aún no ha pasado
    (no tiene sentido avisar que se canceló o confirmó una cita vencida).
    Retorna True si se programó el aviso.
    """
    if cita.fecha_hora <= timezone.now():
        return False
    programar_notificacion(tarea, cita.id, *args)
    return True


def _aviso_al_dueno(avisado):
    return ' Le avisaremos al cliente.' if avisado else ''


def _volver(request, slug):
    """Vuelve a la pantalla desde donde se abrió la acción (?desde=abonos|pendientes)"""
    destinos = {
        'abonos': 'public:abonos_admin',
        'pendientes': 'public:admin_pendientes',
        'clientes': 'public:admin_clientes',
    }
    return redirect(destinos.get(request.GET.get('desde'), 'public:admin_agenda'), slug=slug)


def _resumen_pago(cita):
    """Texto corto del estado de pago para el panel: qué se pagó y qué falta cobrar"""
    if cita.pagado_completo:
        return f'✅ Pagado completo ({pesos(cita.monto_pagado)})'
    if cita.monto_pagado:
        return f'Abonó {pesos(cita.monto_pagado)} · Saldo por cobrar: {pesos(cita.saldo_pendiente)}'
    return f'Por cobrar: {pesos(cita.saldo_pendiente)}'


def _mensaje_pago_confirmado(cita):
    """'¡Pago confirmado! Ana abonó $20.000 · Saldo por cobrar: $30.000'"""
    cita.abono.refresh_from_db()
    if cita.pagado_completo:
        detalle = f'pagó el total ({pesos(cita.monto_pagado)})'
    else:
        detalle = f'abonó {pesos(cita.monto_pagado)} · Saldo por cobrar: {pesos(cita.saldo_pendiente)}'
    return f'¡Pago confirmado! {cita.cliente.nombre} {detalle}.'


def admin_required(view_func):
    """
    Decorador para verificar que el usuario sea el admin del negocio
    """
    def wrapper(request, slug, *args, **kwargs):
        if not request.user.is_authenticated:
            # Ir al login y volver a esta página después (importante en la PWA,
            # que abre directamente el panel)
            return redirect_to_login(request.get_full_path())

        negocio = get_object_or_404(Negocio, slug=slug)

        # Verificar que el usuario sea el admin de este negocio o superadmin
        es_dueno = negocio.administrador_id == request.user.id
        if not es_dueno and not request.user.is_superuser:
            messages.error(request, 'No tienes permiso para acceder a este panel de administración.')
            return redirect('/')

        # Superadmin dando soporte: ve y actúa en el panel, pero su dispositivo
        # no se suscribe a los avisos del negocio (ver base_admin.html)
        request.modo_soporte = not es_dueno
        if request.modo_soporte and request.method == 'POST':
            logger.info('Soporte: %s hizo %s en el panel de %s', request.user.pk, request.path, slug)

        return view_func(request, slug, *args, **kwargs)

    return wrapper


@admin_required
def dashboard_admin(request, slug):
    """
    Dashboard principal del administrador
    Muestra resumen de citas, clientes, ingresos, etc.
    """
    negocio = get_object_or_404(Negocio, slug=slug)
    hoy = timezone.now().date()
    inicio_semana = hoy - timedelta(days=hoy.weekday())
    inicio_mes = hoy.replace(day=1)

    # Estadísticas generales
    total_clientes = Cliente.objects.filter(negocio=negocio, esta_activo=True).count()
    total_servicios = Servicio.objects.filter(negocio=negocio, esta_activo=True).count()

    # Citas de hoy
    citas_hoy = Cita.objects.filter(
        negocio=negocio,
        fecha_hora__date=hoy
    ).order_by('fecha_hora')

    # Citas pendientes de confirmar abono
    citas_pendientes_abono = Cita.objects.filter(
        negocio=negocio,
        estado='pendiente_abono'
    ).count()

    # Citas de la semana
    citas_semana = Cita.objects.filter(
        negocio=negocio,
        fecha_hora__date__gte=inicio_semana,
        fecha_hora__date__lte=hoy + timedelta(days=7)
    ).order_by('fecha_hora')[:10]

    # Ingresos del mes (de citas completadas)
    completadas_mes = Cita.objects.filter(
        negocio=negocio,
        estado='completada',
        fecha_hora__date__gte=inicio_mes
    )
    ingresos_mes = (completadas_mes.aggregate(total=Sum('servicio__precio'))['total'] or 0) + (
        # Los demás servicios de los paquetes
        Cita.servicios_extra.through.objects.filter(cita__in=completadas_mes)
        .aggregate(total=Sum('servicio__precio'))['total'] or 0
    )

    # Abonos pendientes de confirmar
    abonos_pendientes = Abono.objects.filter(
        cita__negocio=negocio,
        estado='pendiente'
    ).order_by('-fecha_creacion')[:5]

    # Clientes nuevos del mes
    clientes_nuevos_mes = Cliente.objects.filter(
        negocio=negocio,
        fecha_registro__gte=inicio_mes
    ).count()

    context = {
        'negocio': negocio,
        'seccion_activa': 'dashboard',
        'total_clientes': total_clientes,
        'total_servicios': total_servicios,
        'citas_hoy': citas_hoy,
        'citas_pendientes_abono': citas_pendientes_abono,
        'citas_semana': citas_semana,
        'ingresos_mes': ingresos_mes,
        'abonos_pendientes': abonos_pendientes,
        'clientes_nuevos_mes': clientes_nuevos_mes,
        'hoy': hoy,
    }

    return render(request, 'admin_panel/dashboard.html', context)


@admin_required
def servicios_admin(request, slug):
    """
    Gestión de servicios del negocio
    """
    negocio = get_object_or_404(Negocio, slug=slug)
    from apps.servicios.models import MAX_SERVICIOS_ACTIVOS, servicios_activos_restantes
    servicios = Servicio.objects.filter(negocio=negocio).order_by('orden', 'nombre')

    context = {
        'negocio': negocio,
        'seccion_activa': 'servicios',
        'servicios': servicios,
        'max_servicios': MAX_SERVICIOS_ACTIVOS,
        'servicios_activos': sum(1 for s in servicios if s.esta_activo),
        'puede_crear_servicio': servicios_activos_restantes(negocio) > 0,
    }

    return render(request, 'admin_panel/servicios.html', context)


@admin_required
def agenda_admin(request, slug):
    """
    Agenda de citas del negocio - Vista de calendario semanal
    """
    negocio = get_object_or_404(Negocio, slug=slug)
    from datetime import datetime, time, timedelta

    # Obtener fecha de referencia (por defecto hoy)
    fecha_str = request.GET.get('fecha')
    if fecha_str:
        try:
            fecha_referencia = datetime.strptime(fecha_str, '%Y-%m-%d').date()
        except ValueError:
            fecha_referencia = timezone.now().date()
    else:
        fecha_referencia = timezone.now().date()

    # Calcular inicio de la semana (lunes)
    dias_desde_lunes = fecha_referencia.weekday()
    inicio_semana = fecha_referencia - timedelta(days=dias_desde_lunes)

    # Generar los 7 días de la semana
    dias_semana = []
    for i in range(7):
        dia = inicio_semana + timedelta(days=i)
        dias_semana.append({
            'fecha': dia,
            'nombre': ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom'][i],
            'es_hoy': dia == timezone.now().date()
        })

    # Obtener todas las citas de la semana
    fecha_inicio_semana = datetime.combine(inicio_semana, time.min)
    fecha_fin_semana = datetime.combine(inicio_semana + timedelta(days=6), time.max)

    citas_semana = Cita.objects.filter(
        negocio=negocio,
        fecha_hora__gte=fecha_inicio_semana,
        fecha_hora__lte=fecha_fin_semana
    ).select_related('cliente', 'servicio', 'abono', 'especialista').prefetch_related(
        'servicios_extra'
    ).order_by('fecha_hora')

    # Las canceladas no se dibujan: si el cliente vuelve a agendar a la misma
    # hora, la nueva quedaba junto a la cancelada y se confundían. Se conservan
    # (historial del cliente) y se pueden ver con ?canceladas=1
    ver_canceladas = request.GET.get('canceladas') == '1'
    canceladas_semana = citas_semana.filter(estado='cancelada')
    if not ver_canceladas:
        citas_semana = citas_semana.exclude(estado='cancelada')

    # Con varios especialistas: ver la agenda de uno (sus citas, las que no
    # tienen especialista asignado y los bloqueos suyos o de todo el negocio)
    from .disponibilidad import especialistas_activos, MINIMO_ESPECIALISTAS
    especialistas = especialistas_activos(negocio)
    varios_especialistas = len(especialistas) >= MINIMO_ESPECIALISTAS
    filtro = request.GET.get('especialista', '')
    especialista_filtro = next((e for e in especialistas if str(e.id) == filtro), None) if varios_especialistas else None
    if especialista_filtro:
        citas_semana = citas_semana.filter(Q(especialista=especialista_filtro) | Q(especialista__isnull=True))
        canceladas_semana = canceladas_semana.filter(Q(especialista=especialista_filtro) | Q(especialista__isnull=True))

    # Bloques de 30 minutos: el horario del negocio (y 2 horas después del
    # cierre), ampliado si hay citas por fuera (las que el dueño agenda en
    # horario extra) para que siempre se vean
    def _media_hora(momento):
        return momento.replace(minute=momento.minute - momento.minute % 30, second=0, microsecond=0)

    hora_inicio = negocio.horario_apertura or time(8, 0)
    hora_fin = negocio.horario_cierre or time(20, 0)
    hora_actual = datetime.combine(fecha_referencia, hora_inicio)
    hora_final = datetime.combine(fecha_referencia, hora_fin) + timedelta(hours=2)
    for cita in citas_semana:
        inicio_cita = datetime.combine(fecha_referencia, _media_hora(timezone.localtime(cita.fecha_hora)).time())
        hora_actual = min(hora_actual, inicio_cita)
        hora_final = max(hora_final, inicio_cita + timedelta(minutes=cita.duracion_minutos))
    hora_final = min(hora_final, datetime.combine(fecha_referencia, time(23, 59)))

    bloques_tiempo = []
    while hora_actual < hora_final:
        bloques_tiempo.append({
            'hora': hora_actual.time(),
            'hora_str': hora_actual.strftime('%H:%M'),
            # Fuera del horario general (se ve distinto, pero el dueño puede agendar)
            'fuera_de_horario': hora_actual.time() >= hora_fin or hora_actual.time() < hora_inicio,
        })
        hora_actual += timedelta(minutes=30)

    # Obtener bloqueos de la semana
    bloqueos_semana = BloqueoAgenda.objects.filter(
        negocio=negocio,
        esta_activo=True,
        fecha_inicio__lte=fecha_fin_semana,
        fecha_fin__gte=fecha_inicio_semana
    ).order_by('fecha_inicio')
    if especialista_filtro:
        bloqueos_semana = bloqueos_semana.filter(Q(especialista=especialista_filtro) | Q(especialista__isnull=True))

    # Crear una matriz para mapear citas y bloqueos a cada celda del calendario
    calendario_grid = {}

    # "La última vez" de cada cita (mismo cliente y servicio), en una consulta
    ultimas = ultimas_observaciones(citas_semana)

    # Mapear citas y marcar todos los slots que ocupan
    for cita in citas_semana:
        # Convertir a zona horaria local (America/Bogota)
        fecha_hora_local = timezone.localtime(cita.fecha_hora)

        # Calcular cuántos slots de 30 minutos ocupa esta cita (desde el
        # bloque donde empieza: una cita de las 7:15 va en el de las 7:00)
        duracion_minutos = cita.duracion_minutos
        inicio_slot = _media_hora(fecha_hora_local)
        minutos_en_bloque = (fecha_hora_local - inicio_slot).seconds // 60
        num_slots = (minutos_en_bloque + duracion_minutos + 29) // 30  # Redondear hacia arriba

        # Datos serializables de la cita
        cita_data = {
            'id': cita.id,
            'cliente': cita.cliente.nombre,
            'servicio': cita.servicios_texto,
            'estado': cita.estado,
            'hora': fecha_hora_local.strftime('%H:%M'),
            'hora_texto': hora_12(fecha_hora_local),
            'duracion': duracion_minutos,
            # Botón para escribirle al cliente por WhatsApp desde el detalle
            'whatsapp': enlace_negocio_a_cliente(cita),
            'pago': _resumen_pago(cita),
            'especialista': cita.especialista.nombre if cita.especialista else '',
            'especialista_id': cita.especialista_id,
            'cliente_id': cita.cliente_id,
            'observaciones': cita.observaciones,
            # Completada sin anotar lo que se hizo, en un servicio que lo pide
            'falta_anotar': cita.estado == 'completada' and any(s.pedir_observaciones for s in cita.servicios) and not cita.observaciones,
            'ultima_vez': ultimas[cita.id].resumen_observaciones() if cita.id in ultimas else None,
        }

        # Marcar todos los slots que ocupa esta cita
        for i in range(num_slots):
            slot_tiempo = inicio_slot + timedelta(minutes=i * 30)
            dia_key = slot_tiempo.date().isoformat()
            hora_key = slot_tiempo.strftime('%H:%M')
            celda_key = f"{dia_key}_{hora_key}"

            if celda_key not in calendario_grid:
                calendario_grid[celda_key] = {'citas': [], 'bloqueado': False, 'bloqueos': []}

            # Solo agregar la cita completa en el primer slot
            # En los slots siguientes, marcar como ocupado
            if i == 0:
                calendario_grid[celda_key]['citas'].append(cita_data)
            else:
                # Marcar este slot como continuación de la cita anterior
                calendario_grid[celda_key]['citas'].append({
                    **cita_data,
                    'servicio': f"(Continuación) {cita.servicios_texto}",
                    'es_continuacion': True,
                })

    # Mapear bloqueos - simplificado y corregido
    for bloqueo in bloqueos_semana:
        bloqueo_data = {
            'id': bloqueo.id,
            'motivo': bloqueo.motivo_interno,
        }

        # Convertir a timezone-aware si es necesario
        inicio_dt = bloqueo.fecha_inicio
        fin_dt = bloqueo.fecha_fin

        # Iterar por cada día que abarca el bloqueo
        dia_actual = inicio_dt.date()
        while dia_actual <= fin_dt.date():
            dia_key = dia_actual.isoformat()

            # Iterar por cada bloque de tiempo del día
            for bloque in bloques_tiempo:
                # Crear datetime para este bloque
                bloque_dt = datetime.combine(dia_actual, bloque['hora'])

                # Hacer timezone-aware si es necesario
                if timezone.is_aware(inicio_dt):
                    bloque_dt = timezone.make_aware(bloque_dt)

                # Calcular fin del bloque (30 minutos después)
                bloque_fin_dt = bloque_dt + timedelta(minutes=30)

                # Verificar si este bloque se solapa con el bloqueo
                if bloque_dt < fin_dt and bloque_fin_dt > inicio_dt:
                    celda_key = f"{dia_key}_{bloque['hora_str']}"

                    if celda_key not in calendario_grid:
                        calendario_grid[celda_key] = {'citas': [], 'bloqueado': False, 'bloqueos': []}

                    calendario_grid[celda_key]['bloqueado'] = True
                    # Evitar duplicados
                    if not any(b['id'] == bloqueo_data['id'] for b in calendario_grid[celda_key]['bloqueos']):
                        calendario_grid[celda_key]['bloqueos'].append(bloqueo_data)

            dia_actual += timedelta(days=1)

    # Hora de almuerzo de cada día
    from .disponibilidad import descanso_del_dia, descanso_especialista
    for dia in dias_semana:
        franja = (descanso_especialista(especialista_filtro, dia['fecha']) if especialista_filtro
                  else descanso_del_dia(negocio, dia['fecha']))
        if not franja:
            continue
        desde = datetime.combine(dia['fecha'], franja[0])
        hasta = datetime.combine(dia['fecha'], franja[1])
        for bloque in bloques_tiempo:
            bloque_dt = datetime.combine(dia['fecha'], bloque['hora'])
            if bloque_dt < hasta and bloque_dt + timedelta(minutes=30) > desde:
                celda_key = f"{dia['fecha'].isoformat()}_{bloque['hora_str']}"
                calendario_grid.setdefault(celda_key, {'citas': [], 'bloqueado': False, 'bloqueos': []})
                calendario_grid[celda_key]['descanso'] = True

    # Estadísticas de la semana
    stats = {
        'total': citas_semana.exclude(estado='cancelada').count(),
        'confirmadas': citas_semana.filter(estado='confirmada').count(),
        'pendientes': citas_semana.filter(estado='pendiente_abono').count(),
        'completadas': citas_semana.filter(estado='completada').count(),
        'canceladas': canceladas_semana.count(),
    }

    # Navegación de semanas
    semana_anterior = inicio_semana - timedelta(days=7)
    semana_siguiente = inicio_semana + timedelta(days=7)
    fecha_hoy = timezone.localdate()  # Fecha actual en Colombia (no UTC)

    context = {
        'negocio': negocio,
        'seccion_activa': 'agenda',
        'fecha_referencia': fecha_referencia,
        'fecha_hoy': fecha_hoy,
        'inicio_semana': inicio_semana,
        'semana_anterior': semana_anterior,
        'semana_siguiente': semana_siguiente,
        'dias_semana': dias_semana,
        'bloques_tiempo': bloques_tiempo,
        # Se pasa con json_script en el template: escapa '</script>' y HTML
        # (los nombres de clientes vienen del formulario público)
        'calendario_grid': calendario_grid,
        'stats': stats,
        'varios_especialistas': varios_especialistas,
        'especialistas': especialistas,
        'especialista_filtro': especialista_filtro,
        'ver_canceladas': ver_canceladas,
        'especialistas_json': [{'id': e.id, 'nombre': e.nombre} for e in especialistas],
    }

    return render(request, 'admin_panel/agenda_calendario.html', context)


@admin_required
def clientes_admin(request, slug):
    """
    Gestión de clientes del negocio
    """
    negocio = get_object_or_404(Negocio, slug=slug)

    # Búsqueda. Por defecto solo activos; ?baja=1 muestra los dados de baja
    q = request.GET.get('q', '')
    ver_baja = request.GET.get('baja') == '1'
    clientes = Cliente.objects.filter(negocio=negocio, esta_activo=not ver_baja)

    if q:
        clientes = clientes.filter(
            Q(nombre__icontains=q) |
            Q(telefono__icontains=q) |
            Q(email__icontains=q)
        )

    clientes = clientes.order_by('-fecha_baja' if ver_baja else '-fecha_registro')

    from apps.fidelizacion.recuperacion import clientes_por_recuperar

    context = {
        'negocio': negocio,
        'seccion_activa': 'clientes',
        'clientes': clientes,
        'q': q,
        'ver_baja': ver_baja,
        'total_baja': Cliente.objects.filter(negocio=negocio, esta_activo=False).count(),
        'total_por_recuperar': len(clientes_por_recuperar(negocio)),
    }

    return render(request, 'admin_panel/clientes.html', context)


@admin_required
def cliente_baja(request, slug, cliente_id):
    """
    Dar de baja a un cliente que no quiere volver. No se permite si tiene citas
    próximas: la pantalla las muestra para cancelarlas primero.
    """
    negocio = get_object_or_404(Negocio, slug=slug)
    cliente = get_object_or_404(Cliente, id=cliente_id, negocio=negocio, esta_activo=True)
    citas_proximas = list(cliente.citas_proximas())

    if request.method == 'POST' and not citas_proximas:
        cliente.dar_de_baja(request.POST.get('motivo', ''))
        messages.success(request, f'{cliente.nombre} fue dado de baja. No recibirá más mensajes automáticos.')
        return redirect('public:admin_clientes', slug=slug)

    return render(request, 'admin_panel/cliente_baja.html', {
        'negocio': negocio,
        'seccion_activa': 'clientes',
        'cliente': cliente,
        'citas_proximas': citas_proximas,
    })


@admin_required
def cliente_reactivar(request, slug, cliente_id):
    """Vuelve a dar de alta a un cliente dado de baja"""
    negocio = get_object_or_404(Negocio, slug=slug)
    cliente = get_object_or_404(Cliente, id=cliente_id, negocio=negocio, esta_activo=False)
    if request.method == 'POST':
        cliente.reactivar()
        messages.success(request, f'{cliente.nombre} fue reactivado.')
    return redirect(f"{reverse('public:admin_clientes', args=[slug])}?baja=1")


@admin_required
def abonos_admin(request, slug):
    """
    Gestión de abonos pendientes
    """
    negocio = get_object_or_404(Negocio, slug=slug)

    # Filtrar por estado
    # Por defecto: los que requieren una decisión del dueño (pendientes y vencidos)
    estado = request.GET.get('estado', 'por_revisar')

    abonos = Abono.objects.filter(
        cita__negocio=negocio
    ).select_related('cita__cliente', 'cita__servicio')

    if estado == 'por_revisar':
        abonos = abonos.filter(estado__in=['pendiente', 'vencido'])
    elif estado and estado != 'todos':
        abonos = abonos.filter(estado=estado)

    abonos = abonos.order_by('-fecha_creacion')

    context = {
        'negocio': negocio,
        'seccion_activa': 'abonos',
        'abonos': abonos,
        'estado_filtro': estado,
    }

    return render(request, 'admin_panel/abonos.html', context)


MAX_CITAS_EN_AVISO = 5


def _avisar_citas_en_almuerzo(request, negocio, especialista=None):
    """Si quedaron citas dentro de la hora de almuerzo, se lo dice al dueño (no las mueve)"""
    from django.utils.formats import date_format
    from django.utils.html import format_html, format_html_join
    from .disponibilidad import citas_en_almuerzo

    citas = citas_en_almuerzo(negocio, especialista)
    if not citas:
        return
    url_agenda = reverse('public:admin_agenda', args=[negocio.slug])
    lista = format_html_join('', '<li>{} · {}{} · <a href="{}?fecha={}">Ver en la agenda</a></li>', (
        (
            date_format(timezone.localtime(cita.fecha_hora), 'D j M, H:i'),
            cita.cliente.nombre,
            f' con {cita.especialista.nombre}' if cita.especialista else '',
            url_agenda,
            timezone.localtime(cita.fecha_hora).date().isoformat(),
        )
        for cita in citas[:MAX_CITAS_EN_AVISO]
    ))
    mas = len(citas) - MAX_CITAS_EN_AVISO
    messages.warning(request, format_html(
        '<strong>{} {} en la hora de almuerzo.</strong> No se movieron: '
        'si quieres, reprográmalas o deja que se atiendan así.<ul class="mb-0 mt-2">{}</ul>{}',
        len(citas), 'cita quedó' if len(citas) == 1 else 'citas quedaron', lista,
        format_html('<div class="mt-1">y {} más.</div>', mas) if mas > 0 else '',
    ))


@admin_required
def configuracion_admin(request, slug):
    """
    Configuración del negocio - Permite editar información, imágenes y personalización
    """
    from .forms import ConfiguracionNegocioForm

    negocio = get_object_or_404(Negocio, slug=slug)

    if request.method == 'POST':
        form = ConfiguracionNegocioForm(request.POST, request.FILES, instance=negocio)
        if form.is_valid():
            form.save()
            messages.success(request, '¡Configuración actualizada exitosamente!')
            _avisar_citas_en_almuerzo(request, negocio)
            return redirect('public:admin_configuracion', slug=slug)
        else:
            messages.error(request, 'Por favor corrige los errores en el formulario.')
    else:
        form = ConfiguracionNegocioForm(instance=negocio)

    context = {
        'negocio': negocio,
        'seccion_activa': 'configuracion',
        'form': form,
    }

    return render(request, 'admin_panel/configuracion.html', context)


@admin_required
def servicio_crear(request, slug):
    """
    Crear nuevo servicio desde el dashboard del cliente
    """
    from .forms import ServicioForm
    from apps.servicios.models import MAX_SERVICIOS_ACTIVOS, servicios_activos_restantes

    negocio = get_object_or_404(Negocio, slug=slug)

    if servicios_activos_restantes(negocio) == 0:
        messages.error(
            request,
            f'Ya tienes {MAX_SERVICIOS_ACTIVOS} servicios activos, el máximo. '
            'Desactiva o elimina uno para crear otro.'
        )
        return redirect('public:admin_servicios', slug=slug)

    if request.method == 'POST':
        form = ServicioForm(request.POST, request.FILES, negocio=negocio)
        if form.is_valid():
            servicio = form.save(commit=False)
            servicio.negocio = negocio
            try:
                servicio.save()
                messages.success(request, f'¡Servicio "{servicio.nombre}" creado exitosamente!')
                return redirect('public:admin_servicios', slug=slug)
            except Exception as e:
                # Manejar error de nombre duplicado
                if 'unique constraint' in str(e).lower() or 'duplicate key' in str(e).lower():
                    messages.error(request, f'Ya existe un servicio con el nombre "{servicio.nombre}". Por favor usa un nombre diferente.')
                else:
                    logger.exception('Error al crear servicio en %s', slug)
                    messages.error(request, 'No se pudo crear el servicio. Por favor intenta de nuevo.')
        else:
            messages.error(request, 'Por favor corrige los errores en el formulario.')
    else:
        form = ServicioForm(negocio=negocio)

    context = {
        'negocio': negocio,
        'seccion_activa': 'servicios',
        'form': form,
        'accion': 'crear',
    }

    return render(request, 'admin_panel/servicio_form.html', context)


@admin_required
def servicio_editar(request, slug, servicio_id):
    """
    Editar servicio existente desde el dashboard del cliente
    """
    from .forms import ServicioForm

    negocio = get_object_or_404(Negocio, slug=slug)
    servicio = get_object_or_404(Servicio, id=servicio_id, negocio=negocio)

    if request.method == 'POST':
        form = ServicioForm(request.POST, request.FILES, instance=servicio, negocio=negocio)
        if form.is_valid():
            try:
                form.save()
                messages.success(request, f'¡Servicio "{servicio.nombre}" actualizado exitosamente!')
                return redirect('public:admin_servicios', slug=slug)
            except Exception as e:
                # Manejar error de nombre duplicado
                if 'unique constraint' in str(e).lower() or 'duplicate key' in str(e).lower():
                    messages.error(request, f'Ya existe otro servicio con el nombre "{form.cleaned_data.get("nombre")}". Por favor usa un nombre diferente.')
                else:
                    logger.exception('Error al actualizar servicio %s', servicio_id)
                    messages.error(request, 'No se pudo actualizar el servicio. Por favor intenta de nuevo.')
        else:
            messages.error(request, 'Por favor corrige los errores en el formulario.')
    else:
        form = ServicioForm(instance=servicio, negocio=negocio)

    context = {
        'negocio': negocio,
        'seccion_activa': 'servicios',
        'form': form,
        'servicio': servicio,
        'accion': 'editar',
    }

    return render(request, 'admin_panel/servicio_form.html', context)


@admin_required
def servicio_eliminar(request, slug, servicio_id):
    """
    Elimina el servicio si nunca tuvo citas; si tuvo, solo se desactiva
    (las citas lo protegen y se conserva el historial). Desactivado deja de
    aparecer para reservar y no cuenta para el tope de servicios.
    """
    negocio = get_object_or_404(Negocio, slug=slug)
    servicio = get_object_or_404(Servicio, id=servicio_id, negocio=negocio)

    if request.method == 'POST':
        nombre = servicio.nombre
        if servicio.citas.exists() or servicio.citas_extra.exists():
            servicio.esta_activo = False
            servicio.save(update_fields=['esta_activo'])
            messages.success(request, f'Servicio "{nombre}" desactivado (se conserva su historial de citas).')
        else:
            servicio.delete()
            messages.success(request, f'Servicio "{nombre}" eliminado exitosamente.')
        return redirect('public:admin_servicios', slug=slug)

    context = {
        'negocio': negocio,
        'seccion_activa': 'servicios',
        'servicio': servicio,
    }

    return render(request, 'admin_panel/servicio_confirmar_eliminar.html', context)


# ==================== GESTIÓN DE BLOQUEOS DE AGENDA ====================

@admin_required
def bloqueos_admin(request, slug):
    """
    Listado de bloqueos de horarios
    """
    negocio = get_object_or_404(Negocio, slug=slug)

    # Obtener bloqueos futuros y actuales
    hoy = timezone.now()
    bloqueos_activos = BloqueoAgenda.objects.filter(
        negocio=negocio,
        fecha_fin__gte=hoy,
        esta_activo=True
    ).order_by('fecha_inicio')

    bloqueos_pasados = BloqueoAgenda.objects.filter(
        negocio=negocio,
        fecha_fin__lt=hoy
    ).order_by('-fecha_inicio')[:10]  # Últimos 10

    context = {
        'negocio': negocio,
        'seccion_activa': 'agenda',
        'bloqueos_activos': bloqueos_activos,
        'bloqueos_pasados': bloqueos_pasados,
    }

    return render(request, 'admin_panel/bloqueos.html', context)


@admin_required
def bloqueo_crear(request, slug):
    """
    Crear nuevo bloqueo de horario
    Acepta parámetros GET fecha_inicio y fecha_fin para pre-llenar el formulario
    """
    from .forms import BloqueoAgendaForm
    from datetime import datetime

    negocio = get_object_or_404(Negocio, slug=slug)

    if request.method == 'POST':
        form = BloqueoAgendaForm(request.POST, negocio=negocio)
        if form.is_valid():
            bloqueo = form.save(commit=False)
            bloqueo.negocio = negocio
            bloqueo.save()
            messages.success(request, '¡Bloqueo de horario creado exitosamente!')
            return redirect('public:admin_agenda', slug=slug)
        else:
            messages.error(request, 'Por favor corrige los errores en el formulario.')
    else:
        # Pre-llenar formulario con parámetros de la URL
        initial_data = {}
        fecha_inicio_param = request.GET.get('fecha_inicio')
        fecha_fin_param = request.GET.get('fecha_fin')

        if fecha_inicio_param:
            try:
                # Formato esperado: 2024-01-15T10:00
                initial_data['fecha_inicio'] = datetime.fromisoformat(fecha_inicio_param)
            except ValueError:
                pass

        if fecha_fin_param:
            try:
                initial_data['fecha_fin'] = datetime.fromisoformat(fecha_fin_param)
            except ValueError:
                pass

        # Desde la agenda filtrada por especialista: bloquear solo a esa persona
        especialista_param = request.GET.get('especialista', '')
        if especialista_param.isdigit():
            initial_data['especialista'] = especialista_param

        form = BloqueoAgendaForm(initial=initial_data if initial_data else None, negocio=negocio)

    context = {
        'negocio': negocio,
        'seccion_activa': 'agenda',
        'form': form,
        'accion': 'crear',
    }

    return render(request, 'admin_panel/bloqueo_form.html', context)


@admin_required
def bloqueo_editar(request, slug, bloqueo_id):
    """
    Editar bloqueo de horario existente
    """
    from .forms import BloqueoAgendaForm

    negocio = get_object_or_404(Negocio, slug=slug)
    bloqueo = get_object_or_404(BloqueoAgenda, id=bloqueo_id, negocio=negocio)

    if request.method == 'POST':
        form = BloqueoAgendaForm(request.POST, instance=bloqueo, negocio=negocio)
        if form.is_valid():
            form.save()
            messages.success(request, '¡Bloqueo actualizado exitosamente!')
            return redirect('public:bloqueos_admin', slug=slug)
        else:
            messages.error(request, 'Por favor corrige los errores en el formulario.')
    else:
        form = BloqueoAgendaForm(instance=bloqueo, negocio=negocio)

    context = {
        'negocio': negocio,
        'seccion_activa': 'agenda',
        'form': form,
        'bloqueo': bloqueo,
        'accion': 'editar',
    }

    return render(request, 'admin_panel/bloqueo_form.html', context)


@admin_required
def bloqueo_eliminar(request, slug, bloqueo_id):
    """
    Eliminar bloqueo de horario
    """
    negocio = get_object_or_404(Negocio, slug=slug)
    bloqueo = get_object_or_404(BloqueoAgenda, id=bloqueo_id, negocio=negocio)

    if request.method == 'POST':
        bloqueo.delete()
        messages.success(request, 'Bloqueo eliminado exitosamente.')
        return redirect('public:bloqueos_admin', slug=slug)

    context = {
        'negocio': negocio,
        'seccion_activa': 'agenda',
        'bloqueo': bloqueo,
    }

    return render(request, 'admin_panel/bloqueo_confirmar_eliminar.html', context)


# ==================== GESTIÓN DE ESTADOS DE CITAS ====================

@admin_required
def cita_confirmar(request, slug, cita_id):
    """
    Confirmar una cita.
    Si tiene un abono por resolver, el dueño elige:
    - 'pago': recibió el abono -> abono confirmado
    - 'sin_abono': confía en el cliente -> abono exonerado (se detienen los
      recordatorios de pago y la alerta de vencido). Opcionalmente marca al
      cliente para no volver a pedirle abono.
    """
    negocio = get_object_or_404(Negocio, slug=slug)
    cita = get_object_or_404(Cita, id=cita_id, negocio=negocio)

    abono = getattr(cita, 'abono', None)
    abono_por_resolver = abono if abono and abono.estado in ('pendiente', 'vencido') else None

    if request.method == 'POST':
        modo = request.POST.get('modo', 'pago')

        if abono_por_resolver and modo == 'sin_abono':
            abono_por_resolver.exonerar(request.user, request.POST.get('nota', '').strip())
            if request.POST.get('no_exigir_mas'):
                cita.cliente.no_exigir_abono = True
                cita.cliente.save(update_fields=['no_exigir_abono'])
            avisado = _avisar_cliente(cita, notificar_cambio_cita, 'confirmada')
            messages.success(request, f'Cita de {cita.cliente.nombre} confirmada sin abono.{_aviso_al_dueno(avisado)}')

        elif abono_por_resolver:
            abono_por_resolver.confirmar_pago(request.user, parsear_monto(request.POST.get('monto_pagado')))
            cita.refresh_from_db()
            # "✅ Tu pago ha sido confirmado. Tu cita está asegurada"
            _avisar_cliente(cita, enviar_notificacion_confirmacion_abono)
            messages.success(request, _mensaje_pago_confirmado(cita))

        else:
            cita.estado = 'confirmada'
            cita.save()
            pendientes.resolver(cita, tipos=['cita_nueva'])
            avisado = _avisar_cliente(cita, notificar_cambio_cita, 'confirmada')
            messages.success(request, f'Cita de {cita.cliente.nombre} confirmada.{_aviso_al_dueno(avisado)}')

        return _volver(request, slug)

    context = {
        'negocio': negocio,
        'seccion_activa': 'agenda',
        'cita': cita,
        'abono': abono_por_resolver,
    }

    return render(request, 'admin_panel/cita_confirmar.html', context)


@admin_required
def cliente_no_exigir_abono(request, slug, cliente_id):
    """
    Activa/desactiva "no exigir abono" para un cliente de confianza:
    sus próximas citas quedan confirmadas sin pedir anticipo.
    """
    negocio = get_object_or_404(Negocio, slug=slug)
    cliente = get_object_or_404(Cliente, id=cliente_id, negocio=negocio)

    if request.method == 'POST':
        cliente.no_exigir_abono = not cliente.no_exigir_abono
        cliente.save(update_fields=['no_exigir_abono'])
        if cliente.no_exigir_abono:
            messages.success(request, f'A {cliente.nombre} ya no se le pedirá abono en sus próximas citas.')
        else:
            messages.info(request, f'A {cliente.nombre} se le volverá a pedir abono cuando el servicio lo requiera.')

    return redirect('public:admin_clientes', slug=slug)


@admin_required
def cita_completar(request, slug, cita_id):
    """
    Marcar una cita como completada
    """
    negocio = get_object_or_404(Negocio, slug=slug)
    cita = get_object_or_404(Cita, id=cita_id, negocio=negocio)

    if request.method == 'POST':
        # Qué se hizo (ej: referencia del tinte) para la próxima vez
        cita.guardar_observaciones(request.POST.get('observaciones', ''), request.user)
        # Actualiza también última visita y tipo de cliente
        # (los usan las tareas de clientes inactivos y sugerencias)
        cita.marcar_completada()
        messages.success(request, f'Cita de {cita.cliente.nombre} marcada como completada.')
        return redirect('public:admin_agenda', slug=slug)

    context = {
        'negocio': negocio,
        'seccion_activa': 'agenda',
        'cita': cita,
        'ultima_vez': ultimas_observaciones([cita]).get(cita.id),
    }

    return render(request, 'admin_panel/cita_completar.html', context)


@admin_required
def cita_observaciones(request, slug, cita_id):
    """Escribir o corregir las observaciones de una cita desde el historial del cliente"""
    negocio = get_object_or_404(Negocio, slug=slug)
    cita = get_object_or_404(Cita, id=cita_id, negocio=negocio)
    if request.method == 'POST' and cita.guardar_observaciones(request.POST.get('observaciones', ''), request.user):
        messages.success(request, 'Observaciones guardadas.')
    url = reverse('public:admin_cliente_historial', args=[slug, cita.cliente_id])
    return redirect(f'{url}#cita-{cita.id}')


@admin_required
def cita_cancelar(request, slug, cita_id):
    """
    Cancelar una cita
    """
    negocio = get_object_or_404(Negocio, slug=slug)
    cita = get_object_or_404(Cita, id=cita_id, negocio=negocio)

    if request.method == 'POST':
        # Guarda el motivo en las notas internas de la cita y se lo avisa al cliente
        motivo = request.POST.get('motivo', '').strip()
        cita.cancelar(motivo)
        avisado = _avisar_cliente(cita, notificar_cambio_cita, 'cancelada', motivo)
        messages.success(request, f'Cita de {cita.cliente.nombre} cancelada.{_aviso_al_dueno(avisado)}')
        # Volver a abonos si se canceló desde ahí (abono vencido)
        return _volver(request, slug)

    context = {
        'negocio': negocio,
        'seccion_activa': 'agenda',
        'cita': cita,
    }

    return render(request, 'admin_panel/cita_cancelar.html', context)


@admin_required
def cita_no_asistio(request, slug, cita_id):
    """
    Marcar que el cliente no asistió a la cita
    """
    negocio = get_object_or_404(Negocio, slug=slug)
    cita = get_object_or_404(Cita, id=cita_id, negocio=negocio)

    if request.method == 'POST':
        cita.estado = 'no_asistio'
        cita.save()
        messages.warning(request, f'Cita de {cita.cliente.nombre} marcada como no asistió.')
        return redirect('public:admin_agenda', slug=slug)

    context = {
        'negocio': negocio,
        'seccion_activa': 'agenda',
        'cita': cita,
    }

    return render(request, 'admin_panel/cita_no_asistio.html', context)


@admin_required
def abono_confirmar(request, slug, abono_id):
    """
    Confirmar un abono pendiente
    RF-53: Confirmación manual del admin
    """
    from apps.abonos.models import Abono

    negocio = get_object_or_404(Negocio, slug=slug)
    abono = get_object_or_404(Abono, id=abono_id, cita__negocio=negocio)

    if request.method == 'POST':
        abono.confirmar_pago(request.user, parsear_monto(request.POST.get('monto_pagado')))

        # "✅ Tu pago ha sido confirmado. Tu cita está asegurada"
        _avisar_cliente(abono.cita, enviar_notificacion_confirmacion_abono)

        messages.success(request, _mensaje_pago_confirmado(abono.cita))
        return redirect('public:abonos_admin', slug=slug)

    context = {
        'negocio': negocio,
        'seccion_activa': 'abonos',
        'abono': abono,
    }

    return render(request, 'admin_panel/abono_confirmar.html', context)


@admin_required
def abono_rechazar(request, slug, abono_id):
    """
    Rechazar un abono pendiente
    """
    from apps.abonos.models import Abono

    negocio = get_object_or_404(Negocio, slug=slug)
    abono = get_object_or_404(Abono, id=abono_id, cita__negocio=negocio)

    if request.method == 'POST':
        motivo = request.POST.get('motivo', '').strip()
        abono.estado = 'rechazado'
        abono.notas_admin = motivo
        abono.save()

        # La cita no se cancela: el dueño decide (puede cancelarla desde la agenda)
        _avisar_cliente(abono.cita, notificar_cambio_cita, 'abono_rechazado', motivo)

        messages.warning(request, f'Abono rechazado. El cliente {abono.cita.cliente.nombre} será notificado.')
        return redirect('public:abonos_admin', slug=slug)

    context = {
        'negocio': negocio,
        'seccion_activa': 'abonos',
        'abono': abono,
    }

    return render(request, 'admin_panel/abono_rechazar.html', context)


# ==================== GENERACIÓN DE CÓDIGO QR ====================

@admin_required
def generar_qr(request, slug):
    """
    Genera un código QR personalizado con la URL de la mini-página del negocio
    Incluye el nombre del negocio y opcionalmente el logo en el centro
    """
    from django.http import HttpResponse
    from django.conf import settings
    import qrcode
    from io import BytesIO
    from PIL import Image, ImageDraw, ImageFont
    import requests

    negocio = get_object_or_404(Negocio, slug=slug)

    # Construir URL completa de la mini-página usando la URL real del request
    # Esto garantiza que funcione tanto en local como en producción
    minipagina_url = request.build_absolute_uri(f'/{negocio.slug}/')

    # Crear código QR con alta corrección de errores (permite logo en el centro)
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_H,  # Alta corrección (permite hasta 30% de daño)
        box_size=10,
        border=4,
    )

    qr.add_data(minipagina_url)
    qr.make(fit=True)

    # Crear imagen del QR
    qr_img = qr.make_image(fill_color="black", back_color="white").convert('RGB')

    # Si tiene logo, agregarlo al centro del QR
    if negocio.logo:
        try:
            # Descargar/abrir logo
            if negocio.logo.url.startswith('http'):
                logo_response = requests.get(negocio.logo.url, timeout=5)
                logo = Image.open(BytesIO(logo_response.content))
            else:
                logo = Image.open(negocio.logo.path)

            # Calcular tamaño del logo (20% del QR)
            qr_width, qr_height = qr_img.size
            logo_size = int(qr_width * 0.2)

            # Redimensionar logo manteniendo aspecto
            logo.thumbnail((logo_size, logo_size), Image.Resampling.LANCZOS)

            # Crear fondo blanco para el logo (para mejor visibilidad)
            logo_bg_size = int(logo_size * 1.2)
            logo_bg = Image.new('RGB', (logo_bg_size, logo_bg_size), 'white')

            # Calcular posición centrada del logo
            logo_pos = ((logo_bg_size - logo.size[0]) // 2, (logo_bg_size - logo.size[1]) // 2)

            # Pegar logo en fondo blanco (con transparencia si existe)
            if logo.mode == 'RGBA':
                logo_bg.paste(logo, logo_pos, logo)
            else:
                logo_bg.paste(logo, logo_pos)

            # Calcular posición central en el QR
            qr_logo_pos = ((qr_width - logo_bg_size) // 2, (qr_height - logo_bg_size) // 2)

            # Pegar logo con fondo en el QR
            qr_img.paste(logo_bg, qr_logo_pos)
        except Exception as e:
            # Si falla, continuar sin logo
            logger.warning('Error agregando logo al QR de %s: %s', slug, e)

    # Crear imagen final con texto
    # Agregar espacio abajo para el nombre
    final_width = qr_img.size[0] + 40  # Padding lateral
    final_height = qr_img.size[1] + 100  # Espacio para texto
    final_img = Image.new('RGB', (final_width, final_height), 'white')

    # Pegar QR centrado
    qr_pos = (20, 20)
    final_img.paste(qr_img, qr_pos)

    # Agregar nombre del negocio
    draw = ImageDraw.Draw(final_img)

    # Intentar usar fuente del sistema, si no, usar default
    try:
        font_title = ImageFont.truetype("arial.ttf", 28)
        font_url = ImageFont.truetype("arial.ttf", 16)
    except:
        font_title = ImageFont.load_default()
        font_url = ImageFont.load_default()

    # Dibujar nombre del negocio
    text = negocio.nombre
    # Calcular posición centrada
    bbox = draw.textbbox((0, 0), text, font=font_title)
    text_width = bbox[2] - bbox[0]
    text_x = (final_width - text_width) // 2
    text_y = qr_img.size[1] + 30

    draw.text((text_x, text_y), text, fill='black', font=font_title)

    # Agregar URL pequeña
    url_text = f"{negocio.slug}"
    bbox_url = draw.textbbox((0, 0), url_text, font=font_url)
    url_width = bbox_url[2] - bbox_url[0]
    url_x = (final_width - url_width) // 2
    url_y = text_y + 40

    draw.text((url_x, url_y), url_text, fill='gray', font=font_url)

    # Guardar en buffer
    buffer = BytesIO()
    final_img.save(buffer, format='PNG')
    buffer.seek(0)

    # Retornar como respuesta HTTP
    response = HttpResponse(buffer.getvalue(), content_type='image/png')
    response['Content-Disposition'] = f'attachment; filename="qr_{negocio.slug}.png"'

    return response


# ==================== BANDEJA DE PENDIENTES ====================

@admin_required
def pendientes_admin(request, slug):
    """
    Bandeja de pendientes del dueño: lo que tiene por hacer (abiertos) y lo
    resuelto en los últimos 30 días. No depende de que haya llegado el push.
    """
    from apps.notificaciones.models import Pendiente

    negocio = get_object_or_404(Negocio, slug=slug)
    base = Pendiente.objects.filter(negocio=negocio).select_related(
        'cita__cliente', 'cita__servicio', 'cita__abono'
    )
    context = {
        'negocio': negocio,
        'seccion_activa': 'pendientes',
        'abiertos': base.filter(resuelto=False),
        'historial': base.filter(
            resuelto=True, resuelto_en__gte=timezone.now() - timedelta(days=30)
        ).order_by('-resuelto_en')[:50],
    }
    return render(request, 'admin_panel/pendientes.html', context)


@admin_required
def pendiente_resolver(request, slug, pendiente_id=None):
    """
    Marca como revisado un pendiente informativo (o todos con ?todos=1).
    Los de abono no: se resuelven al confirmar o exonerar el pago.
    """
    from apps.notificaciones.models import Pendiente

    negocio = get_object_or_404(Negocio, slug=slug)
    if request.method == 'POST':
        pendientes_qs = Pendiente.objects.filter(
            negocio=negocio, resuelto=False,
            tipo__in=['cita_nueva', 'cita_modificada', 'cita_cancelada'],
        )
        if pendiente_id is not None:
            pendientes_qs = pendientes_qs.filter(id=pendiente_id)
        ahora = timezone.now()
        pendientes_qs.update(resuelto=True, resuelto_en=ahora, actualizado_en=ahora)
    return redirect('public:admin_pendientes', slug=slug)


@admin_required
def pendientes_estado(request, slug):
    """
    Para la consulta periódica del panel (cada 60 s con la app abierta):
    total de pendientes abiertos y novedades desde `desde` (ISO), para mostrar
    una notificación local aunque el push no haya llegado.
    """
    from django.http import JsonResponse
    from django.utils.dateparse import parse_datetime
    from apps.notificaciones.models import Pendiente

    negocio = get_object_or_404(Negocio, slug=slug)
    abiertos = Pendiente.objects.filter(negocio=negocio, resuelto=False)
    ahora = timezone.now()

    novedades = []
    desde = parse_datetime(request.GET.get('desde', '') or '')
    if desde is not None:
        if timezone.is_naive(desde):
            desde = timezone.make_aware(desde)
        for p in abiertos.filter(actualizado_en__gt=desde).select_related(
            'cita__cliente', 'cita__servicio', 'cita__abono'
        )[:10]:
            novedades.append({
                'id': p.id,
                'cita_id': p.cita_id,
                'titulo': p.titulo,
                'texto': p.texto,
            })

    return JsonResponse({
        'total': abiertos.count(),
        'ahora': ahora.isoformat(),
        'novedades': novedades,
        'url': f'/{negocio.slug}/admin/pendientes/',
    })


@admin_required
def clientes_recuperar(request, slug):
    """
    Clientes por recuperar: superaron la frecuencia de su servicio habitual
    + 50% (o 90 días si el servicio no tiene frecuencia) y no tienen citas
    próximas. El dueño les escribe por WhatsApp con un mensaje prellenado.
    """
    from apps.core.whatsapp import enlace_whatsapp
    from apps.fidelizacion.recuperacion import clientes_por_recuperar
    from apps.notificaciones.models import Notificacion

    negocio = get_object_or_404(Negocio, slug=slug)
    lista = clientes_por_recuperar(negocio)

    # Último recordatorio automático enviado a cada uno (frecuencia + 2 días)
    recordatorios = {}
    for n in Notificacion.objects.filter(
        cliente_id__in=[s.cliente.id for s in lista], tipo='sugerencia_cita'
    ).order_by('fecha_creacion'):
        recordatorios[n.cliente_id] = n.fecha_creacion

    filas = []
    for s in lista:
        texto = (
            f'Hola {s.cliente.nombre.split()[0]}, hace un tiempo no te vemos en {negocio.nombre}. '
            f'¿Te agendamos tu próximo {s.servicio.nombre}?'
        )
        filas.append({
            'seguimiento': s,
            'whatsapp': enlace_whatsapp(s.cliente.telefono, texto),
            'recordatorio': recordatorios.get(s.cliente.id),
        })

    return render(request, 'admin_panel/clientes_recuperar.html', {
        'negocio': negocio,
        'seccion_activa': 'clientes',
        'filas': filas,
    })


# ---------- Agendar citas desde el panel (clientes que llaman) ----------

# Igual que en la reserva web: el anticipo se pide con al menos 2 días de margen
DIAS_MINIMOS_ABONO = 2


def _puede_pedir_abono(servicio, fecha_hora):
    """Algún servicio (o paquete) lleva abono y faltan al menos 2 días"""
    from .disponibilidad import como_lista
    return (any(s.requiere_pago_abono for s in como_lista(servicio))
            and fecha_hora - timedelta(days=DIAS_MINIMOS_ABONO) > timezone.now())


@admin_required
def cliente_historial(request, slug, cliente_id):
    """
    Ficha del cliente: todas sus citas con lo que se le hizo en cada una
    (observaciones), para repetirlo igual. Se puede filtrar por servicio.
    """
    negocio = get_object_or_404(Negocio, slug=slug)
    cliente = get_object_or_404(Cliente, id=cliente_id, negocio=negocio)

    citas = Cita.objects.filter(negocio=negocio, cliente=cliente).select_related(
        'servicio', 'especialista', 'observaciones_por'
    ).order_by('-fecha_hora')
    servicios_usados = Servicio.objects.filter(
        id__in=citas.values('servicio_id')
    ).order_by('nombre')

    filtro = request.GET.get('servicio', '')
    servicio_filtro = next((s for s in servicios_usados if str(s.id) == filtro), None)
    if servicio_filtro:
        citas = citas.filter(servicio=servicio_filtro)

    context = {
        'negocio': negocio,
        'seccion_activa': 'clientes',
        'cliente': cliente,
        'citas': citas,
        'servicios_usados': servicios_usados,
        'servicio_filtro': servicio_filtro,
    }
    return render(request, 'admin_panel/cliente_historial.html', context)


@admin_required
def cliente_buscar(request, slug):
    """Al escribir el teléfono en "Nueva cita": ¿ya es cliente del negocio?"""
    from django.http import JsonResponse

    negocio = get_object_or_404(Negocio, slug=slug)
    cliente = Cliente.buscar_por_telefono(negocio, request.GET.get('telefono', ''))
    if not cliente:
        return JsonResponse({'encontrado': False})
    # Por servicio, lo que se le hizo la última vez (al elegir el servicio se muestra)
    ultimas = {}
    for cita in Cita.objects.filter(negocio=negocio, cliente=cliente).exclude(
        observaciones=''
    ).select_related('especialista').order_by('-fecha_hora'):
        ultimas.setdefault(str(cita.servicio_id), cita.resumen_observaciones())
    return JsonResponse({
        'encontrado': True,
        'nombre': cliente.nombre,
        'de_baja': not cliente.esta_activo,
        'no_exigir_abono': cliente.no_exigir_abono,
        'ultimas_observaciones': ultimas,
    })


@admin_required
def cita_nueva(request, slug):
    """
    El dueño agenda una cita (cliente que llama o escribe). Se abre desde un
    espacio libre de la agenda. Si el teléfono no es de un cliente, se crea.
    La cita queda confirmada; si el servicio lleva anticipo, el dueño decide
    si pedirlo.

    Con "forzar", el dueño la agenda a la hora que escriba aunque se cruce con
    otra cita, un bloqueo, el almuerzo o sea fuera del horario (algo que el
    cliente nunca puede hacer desde la vitrina).
    """
    from datetime import datetime
    from django.db import transaction
    from apps.authentication.telefonos import normalizar_telefono
    from apps.citas.models import monto_abono_de
    from .disponibilidad import (
        MAX_SERVICIOS_PAQUETE, duracion_de, elegir_especialista, especialistas_activos, especialistas_para,
        resolver_especialista, servicios_de_peticion, tiene_varios_especialistas,
    )

    negocio = get_object_or_404(Negocio, slug=slug)
    servicios = Servicio.objects.filter(negocio=negocio, esta_activo=True).order_by('orden', 'nombre')
    datos = request.POST if request.method == 'POST' else request.GET

    form = {
        'telefono': datos.get('telefono', '').strip(),
        'nombre': datos.get('nombre', '').strip(),
        'servicio': datos.get('servicio', ''),
        # Uno o varios (paquete): un selector por servicio
        'servicios': [v for v in datos.getlist('servicio') if v.isdigit()],
        'fecha': datos.get('fecha', '') or timezone.localdate().isoformat(),
        'hora': datos.get('hora', ''),
        'notas': datos.get('notas', '').strip(),
        'pedir_abono': datos.get('pedir_abono') == '1',
        'especialista': datos.get('especialista', ''),
        'forzar': datos.get('forzar') == '1',
        'hora_libre': datos.get('hora_libre', ''),
    }
    varios = tiene_varios_especialistas(negocio)

    def mostrar(error=None):
        if error:
            messages.error(request, error)
        return render(request, 'admin_panel/cita_nueva.html', {
            'negocio': negocio,
            'seccion_activa': 'agenda',
            'servicios': servicios,
            'form': form,
            'dias_minimos_abono': DIAS_MINIMOS_ABONO,
            'max_servicios_paquete': MAX_SERVICIOS_PAQUETE,
            'varios_especialistas': varios,
            'especialistas': [
                {'id': e.id, 'nombre': e.nombre, 'servicios': [s.id for s in e.servicios.all()]}
                for e in especialistas_para(negocio)
            ] if varios else [],
        })

    if request.method != 'POST':
        return mostrar()

    telefono = normalizar_telefono(form['telefono'])
    if not telefono:
        return mostrar('El número de celular no es válido.')
    paquete = servicios_de_peticion(negocio, ','.join(form['servicios']))
    if not paquete:
        return mostrar('Selecciona un servicio.')
    servicio = paquete[0]
    hora = form['hora_libre'] if form['forzar'] else form['hora']
    try:
        fecha_hora = timezone.make_aware(datetime.strptime(f"{form['fecha']} {hora}", '%Y-%m-%d %H:%M'))
    except ValueError:
        return mostrar('Selecciona la fecha y la hora.')

    with transaction.atomic():
        # Mismo bloqueo que la reserva web: nadie más toma ese horario a la vez
        Negocio.objects.select_for_update().get(pk=negocio.pk)

        if form['forzar']:
            if fecha_hora <= timezone.now():
                return mostrar('Esa hora ya pasó. Escribe una hora futura.')
            if varios:
                elegido = form['especialista']
                especialista = next(
                    (e for e in especialistas_para(negocio, paquete) if str(e.id) == elegido), None
                ) if elegido.isdigit() else elegir_especialista(negocio, fecha_hora, duracion_de(paquete), paquete)
                if especialista is None:
                    return mostrar('A esa hora nadie está libre: elige con quién va la cita.')
            else:
                activos = especialistas_activos(negocio)
                especialista = activos[0] if len(activos) == 1 else None
        else:
            disponible, especialista = resolver_especialista(negocio, fecha_hora, paquete, form['especialista'])
            if not disponible:
                return mostrar(
                    'Ese horario ya no está disponible para este servicio. Elige otra hora, '
                    'o activa "Agendar aunque se cruce o esté fuera de horario".'
                )

        cliente = Cliente.buscar_por_telefono(negocio, telefono)
        if cliente is None:
            if not 2 <= len(form['nombre']) <= 200:
                return mostrar('Escribe el nombre del cliente nuevo.')
            cliente = Cliente.objects.create(
                negocio=negocio, telefono=telefono, nombre=form['nombre'], creado_manualmente=True,
            )
        elif not cliente.esta_activo:
            # Estaba dado de baja y volvió a pedir cita
            cliente.reactivar()

        exige_abono = form['pedir_abono'] and _puede_pedir_abono(paquete, fecha_hora)
        cita = Cita.objects.create(
            negocio=negocio,
            cliente=cliente,
            servicio=servicio,
            fecha_hora=fecha_hora,
            duracion_minutos=duracion_de(paquete),
            estado='pendiente_abono' if exige_abono else 'confirmada',
            origen='manual',
            especialista=especialista,
            notas_internas=form['notas'],
            fecha_limite_abono=fecha_hora - timedelta(days=2) if exige_abono else None,
        )
        cita.servicios_extra.set(paquete[1:])
        if exige_abono:
            Abono.objects.create(
                cita=cita,
                monto=monto_abono_de(paquete),
                metodo_pago='transferencia',
                estado='pendiente',
                fecha_limite=cita.fecha_limite_abono,
            )

    return redirect('public:cita_agendada', slug=slug, cita_id=cita.id)


@admin_required
def cita_agendada(request, slug, cita_id):
    """Resumen de la cita recién agendada, con el botón para confirmarle al cliente por WhatsApp"""
    from apps.core.whatsapp import enlace_cita_agendada
    from apps.notificaciones.tasks import _enlace_mis_citas

    negocio = get_object_or_404(Negocio, slug=slug)
    cita = get_object_or_404(
        Cita.objects.select_related('cliente', 'servicio', 'abono'), id=cita_id, negocio=negocio
    )
    return render(request, 'admin_panel/cita_agendada.html', {
        'negocio': negocio,
        'seccion_activa': 'agenda',
        'cita': cita,
        'whatsapp': enlace_cita_agendada(cita, _enlace_mis_citas(negocio)),
        'abono': getattr(cita, 'abono', None),
    })


# ---------- Especialistas (colaboradores que atienden citas) ----------

ESTADOS_CITA_PROXIMA = ['pendiente_abono', 'confirmada']


def _citas_proximas(especialista):
    return especialista.citas.filter(fecha_hora__gte=timezone.now(), estado__in=ESTADOS_CITA_PROXIMA)


@admin_required
def especialistas_admin(request, slug):
    """Lista de especialistas. Con 2 o más activos, el cliente elige con quién."""
    from .disponibilidad import MINIMO_ESPECIALISTAS

    negocio = get_object_or_404(Negocio, slug=slug)
    especialistas = negocio.especialistas.prefetch_related('servicios').annotate(
        proximas=Count('citas', filter=Q(
            citas__fecha_hora__gte=timezone.now(), citas__estado__in=ESTADOS_CITA_PROXIMA,
        ))
    ).order_by('-esta_activo', 'orden', 'nombre')
    activos = sum(1 for e in especialistas if e.esta_activo)
    return render(request, 'admin_panel/especialistas.html', {
        'negocio': negocio,
        'seccion_activa': 'especialistas',
        'especialistas': especialistas,
        'activos': activos,
        'minimo': MINIMO_ESPECIALISTAS,
        'eligen': activos >= MINIMO_ESPECIALISTAS,
    })


def _dias_horario(negocio, especialista, datos=None):
    """
    Las 7 filas del horario propio: lo que envió el formulario, lo guardado,
    o el horario del negocio como punto de partida.
    """
    from datetime import time
    from .disponibilidad import horario_del_dia
    from .forms import DIAS

    guardados = {h.dia_semana: h for h in especialista.horarios.all()} if especialista and especialista.pk else {}
    filas = []
    hoy = timezone.localdate()
    for numero, nombre in DIAS:
        if datos is not None:
            filas.append({
                'numero': numero, 'nombre': nombre,
                'trabaja': datos.get(f'dia_{numero}_trabaja') == '1',
                'desde': datos.get(f'dia_{numero}_desde', ''),
                'hasta': datos.get(f'dia_{numero}_hasta', ''),
            })
            continue
        if numero in guardados:
            h = guardados[numero]
            trabaja, desde, hasta = h.esta_abierto, h.hora_apertura, h.hora_cierre
        else:
            # Fecha cualquiera de ese día de la semana, para leer el horario del negocio
            fecha = hoy + timedelta(days=(numero - hoy.weekday()) % 7)
            horario = horario_del_dia(negocio, fecha)
            trabaja = horario is not None
            desde, hasta = horario if horario else (time(9, 0), time(18, 0))
        filas.append({
            'numero': numero, 'nombre': nombre, 'trabaja': trabaja,
            'desde': desde.strftime('%H:%M'), 'hasta': hasta.strftime('%H:%M'),
        })
    return filas


def _validar_horario(filas):
    from datetime import datetime
    errores, horario = [], []
    for fila in filas:
        if not fila['trabaja']:
            horario.append((fila['numero'], False, None, None))
            continue
        try:
            desde = datetime.strptime(fila['desde'], '%H:%M').time()
            hasta = datetime.strptime(fila['hasta'], '%H:%M').time()
        except ValueError:
            errores.append(f"{fila['nombre']}: escribe la hora de inicio y de fin.")
            continue
        if hasta <= desde:
            errores.append(f"{fila['nombre']}: la hora de fin debe ser después de la de inicio.")
            continue
        horario.append((fila['numero'], True, desde, hasta))
    return errores, horario


def _almuerzo_especialista(especialista, datos=None):
    """La franja de almuerzo del horario propio ('HH:MM', 'HH:MM'): lo enviado o lo guardado"""
    if datos is not None:
        return datos.get('almuerzo_desde', '').strip(), datos.get('almuerzo_hasta', '').strip()
    if especialista and especialista.pk:
        for horario in especialista.horarios.all():
            if horario.descanso:
                return tuple(h.strftime('%H:%M') for h in horario.descanso)
    return '', ''


def _validar_almuerzo(almuerzo, horario):
    """
    Valida la franja de almuerzo contra los días que trabaja.
    Retorna (errores, (desde, hasta) o None si no tiene almuerzo).
    """
    from datetime import datetime
    desde_txt, hasta_txt = almuerzo
    if not desde_txt and not hasta_txt:
        return [], None
    try:
        desde = datetime.strptime(desde_txt, '%H:%M').time()
        hasta = datetime.strptime(hasta_txt, '%H:%M').time()
    except ValueError:
        return ['Almuerzo: escribe desde y hasta qué hora, o deja las dos vacías.'], None
    if hasta <= desde:
        return ['Almuerzo: la hora final debe ser después de la inicial.'], None
    from .forms import DIAS
    nombres = dict(DIAS)
    fuera = [nombres[numero] for numero, trabaja, inicio, fin in horario
             if trabaja and (desde < inicio or hasta > fin)]
    if fuera:
        return [f"Almuerzo: queda fuera del horario del {', '.join(fuera)}."], None
    return [], (desde, hasta)


def _formulario_especialista(request, negocio, especialista=None):
    from datetime import time
    from django.db import transaction
    from .forms import EspecialistaForm
    from .models import HorarioEspecialista

    if request.method == 'POST':
        form = EspecialistaForm(request.POST, request.FILES, instance=especialista, negocio=negocio)
        filas = _dias_horario(negocio, especialista, request.POST)
        almuerzo = _almuerzo_especialista(especialista, request.POST)
        errores_horario, horario, franja = [], [], None
        if not request.POST.get('usa_horario_negocio'):
            errores_horario, horario = _validar_horario(filas)
            if not errores_horario and not any(trabaja for _, trabaja, _, _ in horario):
                errores_horario.append('Marca al menos un día de trabajo.')
            if not errores_horario:
                errores_horario, franja = _validar_almuerzo(almuerzo, horario)

        if form.is_valid() and not errores_horario:
            nuevo = form.save(commit=False)
            nuevo.negocio = negocio
            if especialista and especialista.esta_activo and not nuevo.esta_activo and _citas_proximas(especialista).exists():
                messages.error(request, f'{especialista.nombre} tiene citas próximas: reasígnalas o cancélalas desde la agenda antes de desactivarlo.')
            else:
                with transaction.atomic():
                    nuevo.save()
                    form.save_m2m()
                    for numero, trabaja, desde, hasta in horario:
                        HorarioEspecialista.objects.update_or_create(
                            especialista=nuevo, dia_semana=numero,
                            defaults={'esta_abierto': trabaja, 'hora_apertura': desde or time(9, 0),
                                      'hora_cierre': hasta or time(18, 0),
                                      'descanso_inicio': franja[0] if franja and trabaja else None,
                                      'descanso_fin': franja[1] if franja and trabaja else None},
                        )
                messages.success(request, f'Especialista "{nuevo.nombre}" guardado.')
                _avisar_citas_en_almuerzo(request, negocio, nuevo)
                return redirect('public:admin_especialistas', slug=negocio.slug)
        for error in errores_horario:
            messages.error(request, error)
    else:
        form = EspecialistaForm(instance=especialista, negocio=negocio)
        filas = _dias_horario(negocio, especialista)
        almuerzo = _almuerzo_especialista(especialista)

    return render(request, 'admin_panel/especialista_form.html', {
        'negocio': negocio,
        'seccion_activa': 'especialistas',
        'form': form,
        'especialista': especialista,
        'dias': filas,
        'almuerzo': almuerzo,
    })


@admin_required
def especialista_crear(request, slug):
    return _formulario_especialista(request, get_object_or_404(Negocio, slug=slug))


@admin_required
def especialista_editar(request, slug, especialista_id):
    from .models import Especialista
    negocio = get_object_or_404(Negocio, slug=slug)
    especialista = get_object_or_404(Especialista, id=especialista_id, negocio=negocio)
    return _formulario_especialista(request, negocio, especialista)


@admin_required
def especialista_eliminar(request, slug, especialista_id):
    """
    Elimina al especialista si nunca tuvo citas; si tuvo, solo se desactiva
    (conserva el historial). No se permite con citas próximas.
    """
    from .models import Especialista
    negocio = get_object_or_404(Negocio, slug=slug)
    especialista = get_object_or_404(Especialista, id=especialista_id, negocio=negocio)
    if request.method != 'POST':
        return redirect('public:admin_especialistas', slug=slug)

    if _citas_proximas(especialista).exists():
        messages.error(request, f'{especialista.nombre} tiene citas próximas: reasígnalas o cancélalas desde la agenda primero.')
    elif especialista.citas.exists():
        especialista.esta_activo = False
        especialista.save(update_fields=['esta_activo'])
        messages.success(request, f'{especialista.nombre} quedó desactivado (se conserva su historial de citas).')
    else:
        especialista.delete()
        messages.success(request, f'{especialista.nombre} fue eliminado.')
    return redirect('public:admin_especialistas', slug=slug)


@admin_required
def cita_asignar_especialista(request, slug, cita_id):
    """Desde la agenda: cambiar quién atiende una cita (debe estar libre a esa hora)"""
    from .disponibilidad import esta_disponible, especialista_de_peticion

    negocio = get_object_or_404(Negocio, slug=slug)
    cita = get_object_or_404(Cita, id=cita_id, negocio=negocio)
    volver = f"{reverse('public:admin_agenda', args=[slug])}?fecha={timezone.localtime(cita.fecha_hora).date().isoformat()}"
    if request.method != 'POST':
        return redirect(volver)

    nuevo = especialista_de_peticion(negocio, request.POST.get('especialista'), cita.servicios)
    if nuevo is None:
        messages.error(request, 'Elige un especialista que haga este servicio.')
    elif not esta_disponible(negocio, cita.fecha_hora, cita.duracion_minutos,
                             excluir_cita_id=cita.id, especialista=nuevo):
        messages.error(request, f'{nuevo.nombre} no está libre a esa hora.')
    else:
        cita.especialista = nuevo
        cita.save(update_fields=['especialista', 'fecha_actualizacion'])
        messages.success(request, f'La cita de {cita.cliente.nombre} ahora es con {nuevo.nombre}.')
    return redirect(volver)
