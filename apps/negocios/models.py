"""
Modelos para gestión de negocios y mini páginas
RF-08 a RF-12
"""
from django.db import models
from django.conf import settings
from django.utils.text import slugify
from django.core.exceptions import ValidationError
import hashlib
import uuid
from django.utils import timezone

from .colores import MARCA_PRINCIPAL, MARCA_SECUNDARIO, a_rgb, legible_sobre_blanco, texto_legible

# Palabras reservadas del sistema que no se pueden usar como slugs
SLUGS_RESERVADOS = [
    'admin', 'login', 'logout', 'registro', 'dashboard',
    'api', 'static', 'media', 'accounts',
    'auth', 'authentication', 'usuarios', 'users',
    'sistema', 'system', 'configuracion', 'config', 'settings',
    'superadmin', 'root', 'administrador',
    'precios', 'pricing', 'contacto', 'contact',
    'como-funciona', 'about', 'ayuda', 'help',
    'terminos', 'terms', 'privacidad', 'privacy',
    'legal', 'soporte', 'support',
]


class Negocio(models.Model):
    """
    Modelo del negocio (Spa, Peluquería, Barbería)
    RF-08: Crear y editar mini página
    RF-09: Enlace único compartible
    RF-10: Mostrar información del negocio
    """

    TIPO_NEGOCIO_CHOICES = [
        ('spa', 'Spa'),
        ('peluqueria', 'Peluquería'),
        ('barberia', 'Barbería'),
        ('salon_belleza', 'Salón de Belleza'),
        ('otro', 'Otro (escríbelo)'),
    ]

    # Relación con el administrador
    administrador = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='negocio',
        verbose_name='Administrador'
    )

    # Información básica
    nombre = models.CharField('Nombre del negocio', max_length=200)
    tipo = models.CharField('Tipo de negocio', max_length=20, choices=TIPO_NEGOCIO_CHOICES, default='spa')
    tipo_personalizado = models.CharField(
        '¿Qué tipo de negocio es?', max_length=60, blank=True,
        help_text='Solo con el tipo "Otro". Ej: Consultorio psicológico'
    )
    descripcion = models.TextField('Descripción', blank=True)

    # URL única para mini página (RF-09)
    slug = models.SlugField('URL única', unique=True, max_length=100, blank=True)

    # Información de contacto
    telefono = models.CharField('Teléfono de contacto', max_length=20)
    email = models.EmailField('Email de contacto', blank=True)
    whatsapp = models.CharField('WhatsApp', max_length=20, blank=True)

    # Dirección
    direccion = models.CharField('Dirección', max_length=300, blank=True)
    ciudad = models.CharField('Ciudad', max_length=100, blank=True)
    estado = models.CharField('Estado', max_length=100, blank=True)
    codigo_postal = models.CharField('Código postal', max_length=10, blank=True)

    # Tipo de servicio
    es_a_domicilio = models.BooleanField(
        'Servicio a domicilio',
        default=False,
        help_text='Marcar si el negocio ofrece servicios a domicilio (sin local fijo)'
    )

    # Horarios de atención
    horario_apertura = models.TimeField('Hora de apertura', null=True, blank=True)
    horario_cierre = models.TimeField('Hora de cierre', null=True, blank=True)

    # Hasta cuántos días adelante pueden agendar los clientes desde la vitrina
    # (el dueño puede agendar cualquier fecha desde el panel)
    DIAS_MAXIMOS_RESERVA = [
        (7, '1 semana'),
        (15, '15 días'),
        (30, '1 mes'),
        (60, '2 meses'),
        (90, '3 meses'),
    ]
    dias_maximos_reserva = models.PositiveSmallIntegerField(
        'Los clientes pueden agendar hasta', choices=DIAS_MAXIMOS_RESERVA, default=30,
        help_text='Desde hoy: así las citas no quedan tan lejos que se olviden o choquen con cambios de horario',
    )
    dias_atencion = models.CharField(
        'Días de atención',
        max_length=200,
        default='Lunes a Viernes',
        help_text='Ejemplo: Lunes a Viernes, Lunes a Sábado'
    )

    # Configuración de abonos
    requiere_abono = models.BooleanField('Requiere abono', default=False)
    porcentaje_abono = models.DecimalField(
        'Porcentaje de abono (%)',
        max_digits=5,
        decimal_places=2,
        default=50.00,
        help_text='Porcentaje del servicio que se requiere como abono'
    )
    monto_abono_fijo = models.DecimalField(
        'Monto fijo de abono',
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text='Si se define, se usa este monto en lugar del porcentaje'
    )

    # Información bancaria para abonos (RF-51)
    banco = models.CharField('Banco', max_length=100, blank=True)
    numero_cuenta = models.CharField('Número de cuenta', max_length=50, blank=True)
    clabe = models.CharField('Número de cuenta bancaria', max_length=50, blank=True)
    titular_cuenta = models.CharField('Titular de la cuenta', max_length=200, blank=True)

    # Otros medios de pago (opcionales): el cliente solo ve los configurados
    nequi = models.CharField('Nequi', max_length=20, blank=True, help_text='Número de celular de Nequi')
    daviplata = models.CharField('Daviplata', max_length=20, blank=True, help_text='Número de celular de Daviplata')
    llave_breb = models.CharField(
        'Llave Bre-B', max_length=100, blank=True,
        help_text='Tu llave para pagos inmediatos (celular, cédula, correo o alfanumérica)'
    )
    qr_pago = models.ImageField(
        'Código QR de pago', upload_to='negocios/qr_pago/', blank=True, null=True,
        help_text='Imagen del QR de tu banco o billetera para que el cliente escanee y pague'
    )

    @property
    def tiene_medios_pago(self):
        """Si configuró al menos un medio para recibir abonos"""
        return any([self.numero_cuenta, self.nequi, self.daviplata, self.llave_breb, self.qr_pago])

    def texto_medios_pago(self):
        """Medios de pago configurados, en texto para mensajes (email/SMS/WhatsApp)"""
        lineas = []
        if self.nequi:
            lineas.append(f'📱 Nequi: {self.nequi}')
        if self.daviplata:
            lineas.append(f'📱 Daviplata: {self.daviplata}')
        if self.llave_breb:
            lineas.append(f'⚡ Llave Bre-B: {self.llave_breb}')
        if self.numero_cuenta:
            cuenta = f'🏦 {self.banco or "Cuenta"}: {self.numero_cuenta}'
            if self.titular_cuenta:
                cuenta += f' (Titular: {self.titular_cuenta})'
            lineas.append(cuenta)
        if self.qr_pago:
            lineas.append('🔳 También puedes pagar con el código QR en la app')
        return '\n'.join(lineas)

    # Personalización de mini página
    logo = models.ImageField('Logo', upload_to='negocios/logos/', blank=True, null=True)
    imagen_portada = models.ImageField('Imagen de portada', upload_to='negocios/portadas/', blank=True, null=True)
    color_primario = models.CharField('Color primario', max_length=7, default=MARCA_PRINCIPAL)
    color_secundario = models.CharField('Color secundario', max_length=7, default=MARCA_SECUNDARIO)
    usar_degradado = models.BooleanField('Usar degradado', default=False)

    # Configuración
    esta_activo = models.BooleanField('Activo', default=True)
    acepta_reservas_online = models.BooleanField('Acepta reservas online', default=True)

    # Redes sociales
    facebook = models.URLField('Facebook', blank=True)
    instagram = models.URLField('Instagram', blank=True)
    twitter = models.URLField('Twitter', blank=True)
    tiktok = models.URLField('TikTok', blank=True)

    # Metadata
    fecha_creacion = models.DateTimeField('Fecha de creación', auto_now_add=True)
    fecha_actualizacion = models.DateTimeField('Última actualización', auto_now=True)

    class Meta:
        verbose_name = 'Negocio'
        verbose_name_plural = 'Negocios'
        ordering = ['-fecha_creacion']

    def __str__(self):
        return self.nombre

    def clean(self):
        """Validar que el slug no sea una palabra reservada"""
        super().clean()
        if self.slug and self.slug.lower() in SLUGS_RESERVADOS:
            raise ValidationError({
                'slug': f'El nombre "{self.slug}" está reservado por el sistema. Por favor elige otro nombre para tu negocio.'
            })

    def save(self, *args, **kwargs):
        """Generar slug automáticamente si no existe y validar palabras reservadas"""
        if not self.slug:
            base_slug = slugify(self.nombre)

            # Verificar si el slug base es una palabra reservada
            if base_slug.lower() in SLUGS_RESERVADOS:
                # Agregar sufijo automático para evitar palabras reservadas
                base_slug = f"{base_slug}-negocio"

            slug = base_slug
            counter = 1

            # Buscar un slug único que no esté reservado
            while Negocio.objects.filter(slug=slug).exists() or slug.lower() in SLUGS_RESERVADOS:
                slug = f"{base_slug}-{counter}"
                counter += 1

            self.slug = slug

        # Validación final antes de guardar
        self.full_clean()
        super().save(*args, **kwargs)

    @property
    def tipo_visible(self):
        """Tipo que ven los clientes: el que escribió el dueño si eligió 'Otro'"""
        if self.tipo == 'otro' and self.tipo_personalizado:
            return self.tipo_personalizado
        return self.get_tipo_display()

    @property
    def version_logo(self):
        """
        Cambia con cada logo nuevo: va en la URL de los íconos de la app para
        que el celular vea un ícono distinto y actualice el instalado.
        """
        if not self.logo:
            return ''
        return hashlib.md5(self.logo.name.encode()).hexdigest()[:10]

    @property
    def texto_sobre_marca(self):
        """Color del texto sobre la barra y los botones"""
        if self.usar_degradado:
            return self.texto_sobre_degradado
        return texto_legible(self.color_primario)

    @property
    def texto_sobre_degradado(self):
        return texto_legible(self.color_primario, self.color_secundario)

    @property
    def color_acento(self):
        """Color de marca para textos e íconos sobre fondo blanco"""
        return legible_sobre_blanco(self.color_primario)

    @property
    def color_acento_rgb(self):
        return ', '.join(str(canal) for canal in a_rgb(self.color_acento))

    @property
    def fecha_maxima_reserva(self):
        """Último día que un cliente puede elegir al agendar desde la vitrina"""
        from datetime import timedelta
        return timezone.localdate() + timedelta(days=self.dias_maximos_reserva)

    @property
    def url_publica(self):
        """RF-09: URL única compartible"""
        return f"{settings.SITE_URL}/{self.slug}"

    @property
    def monto_abono_servicio(self):
        """Calcula el monto de abono para un servicio dado"""
        if self.monto_abono_fijo:
            return self.monto_abono_fijo
        return None  # Se calculará por servicio

    def get_horarios_disponibles(self, fecha):
        """
        Obtiene los horarios disponibles para una fecha específica
        RF-10: Horarios disponibles
        """
        # Implementación en la vista
        pass


class ConfiguracionHorario(models.Model):
    """
    Configuración de horarios por día de la semana
    Permite definir horarios diferentes para cada día
    """

    DIAS_SEMANA = [
        (0, 'Lunes'),
        (1, 'Martes'),
        (2, 'Miércoles'),
        (3, 'Jueves'),
        (4, 'Viernes'),
        (5, 'Sábado'),
        (6, 'Domingo'),
    ]

    negocio = models.ForeignKey(
        Negocio,
        on_delete=models.CASCADE,
        related_name='configuraciones_horario',
        verbose_name='Negocio'
    )
    dia_semana = models.IntegerField('Día de la semana', choices=DIAS_SEMANA)
    esta_abierto = models.BooleanField('Está abierto', default=True)
    hora_apertura = models.TimeField('Hora de apertura')
    hora_cierre = models.TimeField('Hora de cierre')
    # Almuerzo: en esa franja no se ofrecen horas a los clientes
    descanso_inicio = models.TimeField('Almuerzo desde', null=True, blank=True)
    descanso_fin = models.TimeField('Almuerzo hasta', null=True, blank=True)

    class Meta:
        verbose_name = 'Configuración de horario'
        verbose_name_plural = 'Configuraciones de horario'
        unique_together = ('negocio', 'dia_semana')
        ordering = ['dia_semana']

    def __str__(self):
        return f"{self.negocio.nombre} - {self.get_dia_semana_display()}"

    @property
    def descanso(self):
        """(desde, hasta) del almuerzo, o None si ese día no hay"""
        if self.descanso_inicio and self.descanso_fin:
            return self.descanso_inicio, self.descanso_fin
        return None


class BloqueoAgenda(models.Model):
    """
    RF-46, RF-47, RF-48: Bloqueo de horarios específicos
    """

    negocio = models.ForeignKey(
        Negocio,
        on_delete=models.CASCADE,
        related_name='bloqueos',
        verbose_name='Negocio'
    )
    fecha_inicio = models.DateTimeField('Fecha y hora de inicio')
    fecha_fin = models.DateTimeField('Fecha y hora de fin')
    motivo_interno = models.CharField(
        'Motivo interno',
        max_length=200,
        help_text='Este motivo solo lo ve el administrador'
    )
    # Vacío = bloquea todo el negocio; con especialista = solo su agenda
    especialista = models.ForeignKey(
        'Especialista', on_delete=models.CASCADE, null=True, blank=True,
        related_name='bloqueos', verbose_name='Especialista',
        help_text='Déjalo vacío para bloquear a todo el negocio'
    )
    esta_activo = models.BooleanField('Activo', default=True)
    fecha_creacion = models.DateTimeField('Fecha de creación', auto_now_add=True)

    class Meta:
        verbose_name = 'Bloqueo de agenda'
        verbose_name_plural = 'Bloqueos de agenda'
        ordering = ['-fecha_inicio']

    def __str__(self):
        return f"{self.negocio.nombre} - {timezone.localtime(self.fecha_inicio).strftime('%d/%m/%Y %H:%M')} - {self.motivo_interno}"


class Especialista(models.Model):
    """
    Colaborador del negocio que atiende citas (manicurista, estilista...).

    - Con 0 o 1 especialista activo el negocio funciona como antes: una sola
      agenda. Con 2 o más, el cliente elige con quién (o "me da igual") y
      cada especialista tiene su propia agenda (ver disponibilidad.py).
    - servicios vacío = hace todos los servicios del negocio.
    - usa_horario_negocio: si es False, trabaja según sus HorarioEspecialista.
    """
    negocio = models.ForeignKey(
        Negocio, on_delete=models.CASCADE, related_name='especialistas', verbose_name='Negocio'
    )
    nombre = models.CharField('Nombre', max_length=100)
    cargo = models.CharField('Especialidad', max_length=100, blank=True,
                             help_text='Ej: Manicurista, Estilista, Barbero')
    foto = models.ImageField('Foto', upload_to='negocios/especialistas/', blank=True, null=True)
    telefono = models.CharField('Celular', max_length=20, blank=True,
                                help_text='Para escribirle por WhatsApp desde la agenda (opcional)')
    servicios = models.ManyToManyField(
        'servicios.Servicio', blank=True, related_name='especialistas', verbose_name='Servicios que hace',
        help_text='Si no marcas ninguno, hace todos los servicios'
    )
    usa_horario_negocio = models.BooleanField('Trabaja el horario del negocio', default=True)
    esta_activo = models.BooleanField('Activo', default=True)
    orden = models.PositiveSmallIntegerField('Orden', default=0)
    fecha_creacion = models.DateTimeField('Fecha de creación', auto_now_add=True)

    class Meta:
        verbose_name = 'Especialista'
        verbose_name_plural = 'Especialistas'
        ordering = ['orden', 'nombre']

    def __str__(self):
        return f'{self.nombre} ({self.negocio.nombre})'

    def hace_servicio(self, servicio):
        ids = [s.id for s in self.servicios.all()]
        return not ids or servicio.id in ids


class HorarioEspecialista(models.Model):
    """Horario propio de un especialista para un día de la semana"""
    especialista = models.ForeignKey(
        Especialista, on_delete=models.CASCADE, related_name='horarios', verbose_name='Especialista'
    )
    dia_semana = models.IntegerField('Día de la semana', choices=ConfiguracionHorario.DIAS_SEMANA)
    esta_abierto = models.BooleanField('Trabaja', default=True)
    hora_apertura = models.TimeField('Desde')
    hora_cierre = models.TimeField('Hasta')
    descanso_inicio = models.TimeField('Almuerzo desde', null=True, blank=True)
    descanso_fin = models.TimeField('Almuerzo hasta', null=True, blank=True)

    class Meta:
        verbose_name = 'Horario de especialista'
        verbose_name_plural = 'Horarios de especialistas'
        unique_together = ('especialista', 'dia_semana')
        ordering = ['dia_semana']

    descanso = ConfiguracionHorario.descanso
