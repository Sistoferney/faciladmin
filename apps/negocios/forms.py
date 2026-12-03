"""
Formularios para gestión de negocios
"""
from django import forms
from .colores import PALETAS
from .imagenes import ImagenesAjustadasMixin, TIPOS_ACEPTADOS
from .models import Negocio, BloqueoAgenda, Especialista
from apps.servicios.models import Servicio


class TipoPersonalizadoMixin:
    """
    Con el tipo 'Otro' el dueño escribe el suyo (ej: Consultorio psicológico).
    Va después de 'tipo' en fields, para que el tipo ya esté validado aquí.
    """

    def clean_tipo_personalizado(self):
        texto = ' '.join(self.cleaned_data.get('tipo_personalizado', '').split())
        if self.cleaned_data.get('tipo') != 'otro':
            return ''
        if not texto:
            raise forms.ValidationError('Escribe qué tipo de negocio es.')
        return texto


class ConfiguracionNegocioForm(TipoPersonalizadoMixin, ImagenesAjustadasMixin, forms.ModelForm):
    """
    Formulario para que el admin del negocio configure su mini-página
    """
    paletas = PALETAS

    # Almuerzo: una franja que se aplica a los días marcados
    almuerzo_desde = forms.TimeField(
        required=False, label='Almuerzo desde',
        widget=forms.TimeInput(attrs={'class': 'form-control', 'type': 'time'}, format='%H:%M'),
    )
    almuerzo_hasta = forms.TimeField(
        required=False, label='Almuerzo hasta',
        widget=forms.TimeInput(attrs={'class': 'form-control', 'type': 'time'}, format='%H:%M'),
    )
    DIAS_ALMUERZO = [('almuerzo_dia_%d' % numero, nombre) for numero, nombre in (
        (0, 'Lunes'), (1, 'Martes'), (2, 'Miércoles'), (3, 'Jueves'), (4, 'Viernes'), (5, 'Sábado'), (6, 'Domingo'),
    )]

    # Checkboxes para días laborables
    dia_lunes = forms.BooleanField(required=False, label='Lunes')
    dia_martes = forms.BooleanField(required=False, label='Martes')
    dia_miercoles = forms.BooleanField(required=False, label='Miércoles')
    dia_jueves = forms.BooleanField(required=False, label='Jueves')
    dia_viernes = forms.BooleanField(required=False, label='Viernes')
    dia_sabado = forms.BooleanField(required=False, label='Sábado')
    dia_domingo = forms.BooleanField(required=False, label='Domingo')

    class Meta:
        model = Negocio
        fields = [
            # Información básica
            'nombre',
            'tipo',
            'tipo_personalizado',
            'descripcion',
            'telefono',
            'email',
            'whatsapp',

            # Dirección
            'direccion',
            'ciudad',
            'estado',

            # Tipo de servicio
            'es_a_domicilio',

            # Horarios
            'horario_apertura',
            'horario_cierre',
            'dias_maximos_reserva',

            # Personalización
            'logo',
            'imagen_portada',
            'color_primario',
            'color_secundario',
            'usar_degradado',

            # Redes sociales
            'facebook',
            'instagram',
            'tiktok',

            # Configuración de abonos
            'requiere_abono',
            'porcentaje_abono',
            'monto_abono_fijo',
            'banco',
            'numero_cuenta',
            'clabe',
            'titular_cuenta',
            'nequi',
            'daviplata',
            'llave_breb',
            'qr_pago',

            # Estado
            'esta_activo',
            'acepta_reservas_online',
        ]

        widgets = {
            'nombre': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Nombre de tu negocio'
            }),
            'tipo': forms.Select(attrs={'class': 'form-select'}),
            'tipo_personalizado': forms.TextInput(attrs={
                'class': 'form-control', 'placeholder': 'Ej: Consultorio psicológico'
            }),
            'descripcion': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 4,
                'placeholder': 'Describe brevemente tu negocio...'
            }),
            'telefono': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '+57 XXX XXX XXXX'
            }),
            'email': forms.EmailInput(attrs={
                'class': 'form-control',
                'placeholder': 'correo@ejemplo.com'
            }),
            'whatsapp': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '+57 XXX XXX XXXX'
            }),
            'direccion': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Calle y número'
            }),
            'ciudad': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Ciudad'
            }),
            'estado': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Departamento'
            }),
            'es_a_domicilio': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'dias_maximos_reserva': forms.Select(attrs={'class': 'form-select'}),
            'horario_apertura': forms.TimeInput(attrs={
                'class': 'form-control',
                'type': 'time'
            }),
            'horario_cierre': forms.TimeInput(attrs={
                'class': 'form-control',
                'type': 'time'
            }),
            'logo': forms.FileInput(attrs={
                'class': 'form-control',
                'accept': TIPOS_ACEPTADOS
            }),
            'imagen_portada': forms.FileInput(attrs={
                'class': 'form-control',
                'accept': TIPOS_ACEPTADOS
            }),
            'color_primario': forms.TextInput(attrs={
                'class': 'form-control',
                'type': 'color'
            }),
            'color_secundario': forms.TextInput(attrs={
                'class': 'form-control',
                'type': 'color'
            }),
            'usar_degradado': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'facebook': forms.URLInput(attrs={
                'class': 'form-control',
                'placeholder': 'https://facebook.com/tu-pagina'
            }),
            'instagram': forms.URLInput(attrs={
                'class': 'form-control',
                'placeholder': 'https://instagram.com/tu-usuario'
            }),
            'tiktok': forms.URLInput(attrs={
                'class': 'form-control',
                'placeholder': 'https://tiktok.com/@tu-usuario'
            }),
            'requiere_abono': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'porcentaje_abono': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '0',
                'max': '100',
                'step': '0.01'
            }),
            'monto_abono_fijo': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '0',
                'step': '0.01'
            }),
            'banco': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Nombre del banco'
            }),
            'numero_cuenta': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Número de cuenta'
            }),
            'clabe': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Confirma el número de cuenta'
            }),
            'titular_cuenta': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Nombre del titular'
            }),
            'nequi': forms.TextInput(attrs={
                'class': 'form-control', 'placeholder': '300 123 4567', 'inputmode': 'tel'
            }),
            'daviplata': forms.TextInput(attrs={
                'class': 'form-control', 'placeholder': '300 123 4567', 'inputmode': 'tel'
            }),
            'llave_breb': forms.TextInput(attrs={
                'class': 'form-control', 'placeholder': 'Ej: 3001234567 o @minegocio'
            }),
            'qr_pago': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'esta_activo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'acepta_reservas_online': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

        labels = {
            'nombre': 'Nombre del Negocio',
            'tipo': 'Tipo de Negocio',
            'descripcion': 'Descripción',
            'telefono': 'Teléfono',
            'email': 'Email',
            'whatsapp': 'WhatsApp',
            'direccion': 'Dirección',
            'ciudad': 'Ciudad',
            'estado': 'Departamento',
            'es_a_domicilio': 'Servicio a Domicilio',
            'horario_apertura': 'Hora de Apertura',
            'horario_cierre': 'Hora de Cierre',
            'logo': 'Logo',
            'imagen_portada': 'Imagen de Portada',
            'color_primario': 'Color Primario',
            'color_secundario': 'Color Secundario',
            'usar_degradado': 'Usar degradado',
            'facebook': 'Facebook',
            'instagram': 'Instagram',
            'tiktok': 'TikTok',
            'requiere_abono': 'Requiere Abono para Reservar',
            'porcentaje_abono': 'Porcentaje de Abono (%)',
            'monto_abono_fijo': 'Monto Fijo de Abono ($)',
            'banco': 'Banco',
            'numero_cuenta': 'Número de Cuenta',
            'clabe': 'Confirmar Número de Cuenta',
            'titular_cuenta': 'Titular de la Cuenta',
            'esta_activo': 'Negocio Activo',
            'acepta_reservas_online': 'Acepta Reservas Online',
        }

        help_texts = {
            'descripcion': 'Describe brevemente tu negocio y servicios',
            'es_a_domicilio': 'Marcar si ofreces servicios a domicilio (sin local fijo). Se solicitará la dirección del cliente al agendar.',
            'logo': 'Sube la imagen que tengas: la ajustamos por ti',
            'imagen_portada': 'Una foto horizontal. En celular se recorta un poco: deja lo importante en el centro',
            'color_primario': 'Color principal de tu marca (botones, enlaces)',
            'color_secundario': 'Se combina con el principal en la portada y en el degradado',
            'usar_degradado': 'La barra superior y los botones pasan del color primario al secundario, de izquierda a derecha',
            'requiere_abono': 'Marcar si deseas que los clientes paguen un abono al reservar',
            'porcentaje_abono': 'Porcentaje del servicio que se requiere como abono',
            'monto_abono_fijo': 'O define un monto fijo en lugar del porcentaje',
            'clabe': 'Vuelve a escribir el número de cuenta para confirmar que esté correcto',
            'esta_activo': 'Si está desactivado, tu vitrina no será visible',
            'acepta_reservas_online': 'Si está desactivado, no se podrán hacer reservas desde la web',
        }

    def __init__(self, *args, **kwargs):
        """Cargar estado actual de días laborables desde ConfiguracionHorario"""
        super().__init__(*args, **kwargs)

        for campo, nombre in self.DIAS_ALMUERZO:
            self.fields[campo] = forms.BooleanField(
                required=False, label=nombre,
                widget=forms.CheckboxInput(attrs={'class': 'form-check-input dia-almuerzo'}),
            )
        if self.instance and self.instance.pk:
            configs = {c.dia_semana: c for c in self.instance.configuraciones_horario.all()}
            con_almuerzo = [c for c in configs.values() if c.descanso]
            if con_almuerzo:
                self.fields['almuerzo_desde'].initial, self.fields['almuerzo_hasta'].initial = con_almuerzo[0].descanso
            for numero, (campo, _) in enumerate(self.DIAS_ALMUERZO):
                config = configs.get(numero)
                # Sin almuerzo configurado: quedan marcados los días que abre (listos para aplicar)
                self.fields[campo].initial = bool(config and config.descanso) if con_almuerzo else (
                    config.esta_abierto if config else numero != 6
                )

        if self.instance and self.instance.pk:
            from .models import ConfiguracionHorario

            # Mapeo de días
            dias_map = {
                0: 'dia_lunes',
                1: 'dia_martes',
                2: 'dia_miercoles',
                3: 'dia_jueves',
                4: 'dia_viernes',
                5: 'dia_sabado',
                6: 'dia_domingo',
            }

            # Cargar configuraciones existentes
            for dia_num, field_name in dias_map.items():
                config = ConfiguracionHorario.objects.filter(
                    negocio=self.instance,
                    dia_semana=dia_num
                ).first()

                if config:
                    # Si existe configuración, usar su valor
                    self.fields[field_name].initial = config.esta_abierto
                else:
                    # Si no existe, por defecto todos abiertos excepto domingo
                    self.fields[field_name].initial = (dia_num != 6)

    def save(self, commit=True):
        """Guardar negocio y crear/actualizar ConfiguracionHorario"""
        instance = super().save(commit=commit)

        if commit:
            from .models import ConfiguracionHorario
            from datetime import time

            # Mapeo de días
            dias_map = {
                0: self.cleaned_data.get('dia_lunes', True),
                1: self.cleaned_data.get('dia_martes', True),
                2: self.cleaned_data.get('dia_miercoles', True),
                3: self.cleaned_data.get('dia_jueves', True),
                4: self.cleaned_data.get('dia_viernes', True),
                5: self.cleaned_data.get('dia_sabado', True),
                6: self.cleaned_data.get('dia_domingo', False),
            }

            # Obtener horarios del negocio
            hora_apertura = instance.horario_apertura or time(9, 0)
            hora_cierre = instance.horario_cierre or time(19, 0)

            desde = self.cleaned_data.get('almuerzo_desde')
            hasta = self.cleaned_data.get('almuerzo_hasta')

            # Crear o actualizar configuración para cada día
            for dia_num, esta_abierto in dias_map.items():
                con_almuerzo = desde and hasta and self.cleaned_data.get(self.DIAS_ALMUERZO[dia_num][0])
                ConfiguracionHorario.objects.update_or_create(
                    negocio=instance,
                    dia_semana=dia_num,
                    defaults={
                        'esta_abierto': esta_abierto,
                        'hora_apertura': hora_apertura,
                        'hora_cierre': hora_cierre,
                        'descanso_inicio': desde if con_almuerzo else None,
                        'descanso_fin': hasta if con_almuerzo else None,
                    }
                )

        return instance

    def clean_qr_pago(self):
        qr = self.cleaned_data.get('qr_pago')
        if qr and hasattr(qr, 'size') and qr.size > 2 * 1024 * 1024:
            raise forms.ValidationError('La imagen del QR no debe superar 2 MB.')
        return qr

    def clean(self):
        """Validar horarios de apertura y cierre, y confirmación de número de cuenta"""
        cleaned_data = super().clean()
        hora_apertura = cleaned_data.get('horario_apertura')
        hora_cierre = cleaned_data.get('horario_cierre')
        numero_cuenta = cleaned_data.get('numero_cuenta')
        clabe = cleaned_data.get('clabe')

        # Validar horarios
        if hora_apertura and hora_cierre:
            if hora_cierre <= hora_apertura:
                raise forms.ValidationError(
                    'El horario de cierre debe ser posterior al horario de apertura.'
                )

        # Almuerzo: las dos horas o ninguna, dentro del horario de atención
        desde = cleaned_data.get('almuerzo_desde')
        hasta = cleaned_data.get('almuerzo_hasta')
        if bool(desde) != bool(hasta):
            self.add_error('almuerzo_hasta', 'Escribe desde y hasta qué hora es el almuerzo, o deja las dos vacías.')
        elif desde and hasta:
            if hasta <= desde:
                self.add_error('almuerzo_hasta', 'La hora final del almuerzo debe ser después de la inicial.')
            elif hora_apertura and hora_cierre and (desde < hora_apertura or hasta > hora_cierre):
                self.add_error('almuerzo_desde', 'El almuerzo debe estar dentro del horario de atención.')
            elif not any(cleaned_data.get(campo) for campo, _ in self.DIAS_ALMUERZO):
                self.add_error('almuerzo_desde', 'Marca los días en que aplica el almuerzo.')

        # Validar que el número de cuenta y su confirmación coincidan
        if numero_cuenta and clabe:
            # Limpiar espacios en blanco
            numero_cuenta_limpio = numero_cuenta.strip()
            clabe_limpio = clabe.strip()

            if numero_cuenta_limpio != clabe_limpio:
                self.add_error('clabe', 'Los números de cuenta no coinciden. Por favor verifica.')

        return cleaned_data


class ServicioForm(forms.ModelForm):
    """
    Formulario para crear y editar servicios desde el dashboard del cliente
    """
    class Meta:
        model = Servicio
        fields = [
            'nombre',
            'descripcion',
            'precio',
            'duracion_minutos',
            'frecuencia_dias',
            'imagen',
            'orden',
            'esta_activo',
            'requiere_contacto_directo',
            'guia_observaciones',
            'pedir_observaciones',
            'requiere_abono',
            'monto_abono',
            'porcentaje_abono',
        ]

        widgets = {
            'nombre': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Ej: Corte de cabello, Manicure, Masaje relajante'
            }),
            'descripcion': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Describe el servicio, qué incluye, beneficios...'
            }),
            'precio': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '0',
                'step': '0.01',
                'placeholder': '0.00'
            }),
            'duracion_minutos': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '5',
                'max': '360',
                'step': '5',
                'placeholder': '60'
            }),
            'frecuencia_dias': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '1',
                'placeholder': '30'
            }),
            'imagen': forms.FileInput(attrs={
                'class': 'form-control',
                'accept': 'image/*'
            }),
            'orden': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '0',
                'placeholder': '0'
            }),
            'esta_activo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'requiere_contacto_directo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'guia_observaciones': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Ej: Marca, tono, oxigenada y tiempo de exposición'
            }),
            'pedir_observaciones': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'requiere_abono': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'monto_abono': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '0',
                'step': '0.01',
                'placeholder': '0.00'
            }),
            'porcentaje_abono': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '0',
                'max': '100',
                'step': '0.01',
                'placeholder': '0'
            }),
        }

        labels = {
            'nombre': 'Nombre del Servicio',
            'descripcion': 'Descripción',
            'precio': 'Precio ($)',
            'duracion_minutos': 'Duración (minutos)',
            'frecuencia_dias': 'Frecuencia Sugerida (días)',
            'imagen': 'Imagen del Servicio',
            'orden': 'Orden de Visualización',
            'esta_activo': 'Servicio Activo',
            'requiere_contacto_directo': 'Requiere Coordinación Directa',
            'requiere_abono': 'Requiere Abono Específico',
            'monto_abono': 'Monto Fijo de Abono ($)',
            'porcentaje_abono': 'Porcentaje de Abono (%)',
        }

        help_texts = {
            'nombre': 'Nombre del servicio que aparecerá en tu vitrina',
            'descripcion': 'Descripción detallada del servicio',
            'precio': 'Precio del servicio en tu moneda local',
            'duracion_minutos': 'Duración aproximada del servicio (5-360 minutos / máx. 6 horas)',
            'frecuencia_dias': 'Cada cuántos días se recomienda repetir este servicio (opcional)',
            'imagen': 'Imagen que representa el servicio (opcional, 800x600 px recomendado)',
            'orden': 'Número para ordenar los servicios (menor número aparece primero)',
            'esta_activo': 'Si está desactivado, el servicio no será visible en tu vitrina',
            'requiere_contacto_directo': 'Marcar si este servicio requiere contactar directamente para coordinar (ej: servicios a domicilio). Los clientes serán redirigidos a WhatsApp/llamada en lugar de agendar directamente.',
            'guia_observaciones': 'Aparece como ayuda al escribir las observaciones de la atención (opcional)',
            'pedir_observaciones': 'El campo de observaciones aparece destacado al completar la cita, para que no se olvide. No es obligatorio.',
            'requiere_abono': 'Marcar si este servicio requiere un abono diferente al configurado para el negocio',
            'monto_abono': 'Monto fijo de abono para este servicio (deja vacío si usas porcentaje)',
            'porcentaje_abono': 'Porcentaje del precio como abono (deja vacío si usas monto fijo)',
        }

    def __init__(self, *args, negocio=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.negocio = negocio

    def clean_imagen(self):
        imagen = self.cleaned_data.get('imagen')
        if imagen and hasattr(imagen, 'size') and imagen.size > 5 * 1024 * 1024:
            raise forms.ValidationError('La imagen no debe superar 5 MB.')
        return imagen

    def clean_esta_activo(self):
        """Tope de servicios activos: al crear uno activo o reactivar uno desactivado"""
        from apps.servicios.models import MAX_SERVICIOS_ACTIVOS, servicios_activos_restantes
        activo = self.cleaned_data.get('esta_activo')
        ya_contaba = self.instance.pk and Servicio.objects.filter(pk=self.instance.pk, esta_activo=True).exists()
        if activo and not ya_contaba and self.negocio and servicios_activos_restantes(self.negocio) == 0:
            raise forms.ValidationError(
                f'Ya tienes {MAX_SERVICIOS_ACTIVOS} servicios activos, el máximo. '
                'Desactiva o elimina uno para activar este.'
            )
        return activo

    def clean_duracion_minutos(self):
        """Validar duración del servicio"""
        duracion = self.cleaned_data.get('duracion_minutos')

        if duracion is not None:
            if duracion < 5:
                raise forms.ValidationError('La duración mínima es de 5 minutos.')
            if duracion > 360:
                raise forms.ValidationError('La duración máxima es de 360 minutos (6 horas). Los servicios no pueden exceder este tiempo.')

        return duracion


class BloqueoAgendaForm(forms.ModelForm):
    """
    Formulario para bloquear horarios en la agenda
    """
    class Meta:
        model = BloqueoAgenda
        fields = [
            'especialista',
            'fecha_inicio',
            'fecha_fin',
            'motivo_interno',
            'esta_activo',
        ]

        widgets = {
            'fecha_inicio': forms.DateTimeInput(attrs={
                'class': 'form-control',
                'type': 'datetime-local',
            }),
            'fecha_fin': forms.DateTimeInput(attrs={
                'class': 'form-control',
                'type': 'datetime-local',
            }),
            'motivo_interno': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Ej: Vacaciones, Mantenimiento, Evento privado'
            }),
            'esta_activo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'especialista': forms.Select(attrs={'class': 'form-select'}),
        }

        labels = {
            'especialista': '¿A quién bloquear?',
            'fecha_inicio': 'Fecha y Hora de Inicio',
            'fecha_fin': 'Fecha y Hora de Fin',
            'motivo_interno': 'Motivo del Bloqueo',
            'esta_activo': 'Bloqueo Activo',
        }

        help_texts = {
            'fecha_inicio': 'Fecha y hora desde la cual comienza el bloqueo',
            'fecha_fin': 'Fecha y hora hasta la cual termina el bloqueo',
            'motivo_interno': 'Motivo del bloqueo (solo visible para ti)',
            'esta_activo': 'Si está desactivado, el bloqueo no afectará la disponibilidad',
        }

    def __init__(self, *args, negocio=None, **kwargs):
        super().__init__(*args, **kwargs)
        # Solo los especialistas de este negocio; sin especialistas, se bloquea todo el negocio
        especialistas = Especialista.objects.filter(negocio=negocio, esta_activo=True) if negocio else Especialista.objects.none()
        self.fields['especialista'].queryset = especialistas
        self.fields['especialista'].empty_label = 'Todo el negocio'
        if not especialistas.exists():
            self.fields['especialista'].widget = forms.HiddenInput()

    def clean(self):
        cleaned_data = super().clean()
        fecha_inicio = cleaned_data.get('fecha_inicio')
        fecha_fin = cleaned_data.get('fecha_fin')

        if fecha_inicio and fecha_fin:
            if fecha_fin <= fecha_inicio:
                raise forms.ValidationError(
                    'La fecha de fin debe ser posterior a la fecha de inicio.'
                )

        return cleaned_data


DIAS = [
    (0, 'Lunes'), (1, 'Martes'), (2, 'Miércoles'), (3, 'Jueves'),
    (4, 'Viernes'), (5, 'Sábado'), (6, 'Domingo'),
]


class EspecialistaForm(forms.ModelForm):
    """Datos del especialista. El horario propio se maneja aparte (7 días)"""

    class Meta:
        model = Especialista
        fields = ['nombre', 'cargo', 'foto', 'telefono', 'servicios', 'usa_horario_negocio', 'orden', 'esta_activo']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: Laura'}),
            'cargo': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: Manicurista'}),
            'foto': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'telefono': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '300 123 4567', 'inputmode': 'tel'}),
            'servicios': forms.CheckboxSelectMultiple(),
            'usa_horario_negocio': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'orden': forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
            'esta_activo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
        help_texts = {
            'orden': 'Posición en la lista que ve el cliente (menor primero)',
        }

    def __init__(self, *args, negocio=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['servicios'].queryset = Servicio.objects.filter(negocio=negocio, esta_activo=True).order_by('orden', 'nombre')

# Importar formularios de onboarding
from .forms_onboarding import (
    DatosBasicosOnboardingForm,
    IdentidadVisualOnboardingForm,
    UbicacionContactoOnboardingForm,
    HorariosOnboardingForm,
)
