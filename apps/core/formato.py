"""
Montos en pesos colombianos: formato para mostrar y lectura de lo que se escribe
"""
import re
from datetime import datetime, time
from decimal import Decimal

from django.utils import timezone


def pesos(valor):
    """20000 -> '$20.000' (sin decimales, separador de miles con punto)"""
    if valor is None or valor == '':
        return ''
    return '$' + f'{int(round(Decimal(valor))):,}'.replace(',', '.')


def hora_12(valor):
    """
    14:30 -> '2:30 p. m.' (formato de 12 horas).
    Acepta datetime (las aware, en hora de Colombia), time o 'HH:MM'.
    """
    if not valor:
        return ''
    if isinstance(valor, str):
        valor = datetime.strptime(valor, '%H:%M').time()
    elif isinstance(valor, datetime):
        valor = timezone.localtime(valor) if timezone.is_aware(valor) else valor
    sufijo = 'a. m.' if valor.hour < 12 else 'p. m.'
    return f'{valor.hour % 12 or 12}:{valor.minute:02d} {sufijo}'


def a_la_hora(valor):
    """'a la 1:30 p. m.' / 'a las 3:00 p. m.'"""
    texto = hora_12(valor)
    return f"a {'la' if texto.startswith('1:') else 'las'} {texto}"


def parsear_monto(texto):
    """
    Lee un monto escrito por una persona: '50.000', '$ 50.000', '50000' -> Decimal(50000).
    Los pesos no usan centavos, así que se toman solo los dígitos.
    Retorna None si no hay un monto válido.
    """
    digitos = re.sub(r'\D', '', str(texto or ''))
    if not digitos:
        return None
    return Decimal(digitos)
