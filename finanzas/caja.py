"""Reglas de Movimientos de caja (README, «Movimientos de caja»). Todo se calcula en el servidor.

- El capital nunca es ingreso ni gasto: solo cambian la ganancia los rendimientos, los intereses, las
  pérdidas y lo que se recupere de ellas.
- Inversión: cada devolución cubre primero el capital; el excedente es rendimiento.
- Ahorro: un bolsillo. Total = valor inicial + agregado − sacado, nunca negativo. No rinde ni se cierra.
- Préstamos: cada abono separa capital e interés. Con plazo hay un calendario de cuotas.
- Cerrar: el capital sin volver es pérdida en la fecha de cierre.
"""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from core.formato import formato_cop

from .models import AbonoCaja, MovimientoCaja

Tipo = MovimientoCaja.Tipo
Estado = MovimientoCaja.Estado
TOPE = 2_000_000_000  # cabe en el entero de la base
DIAS_AVISO = 3  # como las facturas: una cuota avisa desde 3 días antes


# ───────── Cuotas ─────────


def sumar_meses(fecha, meses, dia=None):
    """La misma fecha `meses` después; si el mes no tiene ese día, el último."""
    anio, mes = divmod(fecha.month - 1 + meses, 12)
    anio, mes = fecha.year + anio, mes + 1
    return date(anio, mes, min(dia or fecha.day, monthrange(anio, mes)[1]))


def interes_del_mes(valor, porcentaje):
    """% mensual sobre lo prestado: el mismo todos los meses, al peso (la mitad sube)."""
    return int((Decimal(valor) * Decimal(porcentaje or 0) / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


@dataclass
class Cuota:
    numero: int
    fecha: date
    capital: int
    interes: int
    capital_pagado: int = 0
    interes_pagado: int = 0
    estado: str = "PENDIENTE"  # PAGADA, VENCIDA, PROXIMA o PENDIENTE
    dias: int = 0  # que faltan para vencer (negativo si ya venció)

    @property
    def total(self):
        return self.capital + self.interes

    @property
    def falta_capital(self):
        return self.capital - self.capital_pagado

    @property
    def falta_interes(self):
        return self.interes - self.interes_pagado

    @property
    def falta(self):
        return self.falta_capital + self.falta_interes

    @property
    def incompleta(self):
        return bool(self.falta and (self.capital_pagado or self.interes_pagado))


def plan_cuotas(valor, meses, porcentaje, fecha, primera=None):
    """Capital en partes iguales (la última ajusta el redondeo) más el interés del mes."""
    if not meses:
        return []
    primera = primera or sumar_meses(fecha, 1)
    dia = fecha.day if primera == sumar_meses(fecha, 1) else primera.day
    base, interes = valor // meses, interes_del_mes(valor, porcentaje)
    return [
        Cuota(n + 1, sumar_meses(primera, n, dia) if n else primera,
              base if n < meses - 1 else valor - base * (meses - 1), interes)
        for n in range(meses)
    ]


def perdonar_meses_sin_empezar(cuotas, prestado_el, saldado):
    """Pagado todo el capital antes de tiempo, los meses que aún no empezaban no cobran interés."""
    inicio = prestado_el
    for cuota in cuotas:
        if saldado and inicio >= saldado:
            cuota.interes = 0
        inicio = cuota.fecha
    return cuotas


def _abonos(movimiento):
    """Los abonos activos, en orden de fecha (usa el prefetch si lo hay)."""
    return sorted((a for a in movimiento.abonos.all() if a.activo), key=lambda a: (a.fecha, a.pk or 0))


def fecha_saldado(movimiento, abonos):
    """El día en que se terminó de devolver el capital; None si aún falta."""
    acumulado = 0
    for abono in abonos:
        acumulado += abono.capital
        if acumulado >= movimiento.valor:
            return abono.fecha
    return None


def cuotas_de(movimiento, hoy=None):
    """El calendario con lo pagado: los abonos cubren las cuotas en orden, capital e interés por separado."""
    cuotas = plan_cuotas(movimiento.valor, movimiento.meses, movimiento.interes_mensual, movimiento.fecha, movimiento.primera_cuota)
    if not cuotas:
        return []
    hoy = hoy or timezone.localdate()
    abonos = [a for a in _abonos(movimiento) if not a.tras_cierre]
    capital, interes = sum(a.capital for a in abonos), sum(a.extra for a in abonos)
    saldado = fecha_saldado(movimiento, abonos)
    for cuota in perdonar_meses_sin_empezar(cuotas, movimiento.fecha, saldado):
        cuota.capital_pagado = min(capital, cuota.capital)
        cuota.interes_pagado = min(interes, cuota.interes)
        capital -= cuota.capital_pagado
        interes -= cuota.interes_pagado
        cuota.dias = (cuota.fecha - hoy).days
        if not cuota.falta:
            cuota.estado = "PAGADA"
        elif movimiento.cerrado:
            continue  # ya no se cobra: lo que faltó quedó como pérdida
        elif cuota.dias < 0:
            cuota.estado = "VENCIDA"
        elif cuota.dias <= DIAS_AVISO:
            cuota.estado = "PROXIMA"
    return cuotas


def capital_pendiente(movimiento):
    """Capital sin volver; 0 si ya se cerró (lo que faltaba quedó como pérdida)."""
    if not movimiento.tiene_estado or movimiento.cerrado:
        return 0
    return max(movimiento.valor - sum(a.capital for a in _abonos(movimiento)), 0)


def por_recuperar(movimiento):
    """De un movimiento cerrado con pérdida, lo que todavía no se ha recuperado."""
    return max(movimiento.perdida - sum(a.recuperado for a in _abonos(movimiento)), 0)


def saldo_ahorro(movimiento):
    """Lo que hay hoy en el bolsillo."""
    return movimiento.valor + sum(a.agregado - a.capital for a in _abonos(movimiento))


def historia_ahorro(movimiento, abonos):
    """[(abono, total después)] en orden; el mismo día, lo agregado cuenta antes que lo sacado."""
    total, historia = movimiento.valor, []
    for abono in sorted(abonos, key=lambda a: (a.fecha, a.capital > 0, a.pk)):
        total += abono.agregado - abono.capital
        historia.append((abono, total))
    return historia


def admite_abonos(movimiento):
    """Un ahorro siempre; un préstamo que se cerró solo (ya pagado) no recibe más."""
    if movimiento.es_ahorro:
        return True
    return movimiento.tiene_estado and not (movimiento.es_prestamo and movimiento.cerrado and not movimiento.motivo_cierre)


def cuota_sugerida(movimiento):
    """(capital, interés) que propone «Registrar abono»: la primera cuota sin pagar."""
    cuota = next((c for c in cuotas_de(movimiento) if c.falta), None)
    return (cuota.falta_capital, cuota.falta_interes) if cuota else (0, 0)


# ───────── Guardar ─────────


def bloquear(movimiento_id):
    return MovimientoCaja.objects.select_for_update().get(pk=movimiento_id, activo=True)


def _guardar(objeto, usuario, motivo=None):
    objeto.registrar_autor(usuario)
    if motivo:
        objeto._change_reason = motivo
    objeto.save()
    return objeto


def _interes_sin_pagar(movimiento):
    """Con el capital ya devuelto: el interés de los meses que alcanzaron a empezar."""
    return sum(c.falta_interes for c in cuotas_de(movimiento))


def actualizar(movimiento, usuario):
    """Después de cambiar un movimiento o sus abonos: reparte las devoluciones y abre o cierra el préstamo."""
    abonos = _abonos(MovimientoCaja.objects.get(pk=movimiento.pk))
    if movimiento.es_ahorro:
        # También al corregir o eliminar: ningún día el bolsillo puede quedar en negativo (se revierte todo).
        for abono, total in historia_ahorro(movimiento, abonos):
            if total < 0:
                raise ValidationError(
                    f"El ahorro quedaría en negativo el {abono.fecha:%d/%m/%Y}: faltarían {formato_cop(-total)}."
                )
        return
    if movimiento.es_colocacion:
        capital, perdida = movimiento.valor, movimiento.perdida
        for abono in sorted(abonos, key=lambda a: (a.tras_cierre, a.fecha, a.pk)):
            monto = abono.total
            if abono.tras_cierre:
                recuperado = min(monto, perdida)
                perdida -= recuperado
                partes = (0, monto - recuperado, recuperado)
            else:
                devuelto = min(monto, capital)
                capital -= devuelto
                partes = (devuelto, monto - devuelto, 0)
            if partes != (abono.capital, abono.extra, abono.recuperado):
                abono.capital, abono.extra, abono.recuperado = partes
                _guardar(abono, usuario, "Recalculado")
        return
    # Préstamo: se cierra solo al devolver el capital sin interés vencido; se reabre si deja de estarlo.
    if not movimiento.es_prestamo or (movimiento.cerrado and movimiento.motivo_cierre):
        return
    movimiento.estado, movimiento.fecha_cierre = Estado.ABIERTO, None
    saldado = fecha_saldado(movimiento, abonos)
    if saldado:
        plan = plan_cuotas(
            movimiento.valor, movimiento.meses, movimiento.interes_mensual, movimiento.fecha, movimiento.primera_cuota
        )
        interes = sum(c.interes for c in perdonar_meses_sin_empezar(plan, movimiento.fecha, saldado))
        if sum(a.extra for a in abonos) >= interes:
            movimiento.estado, movimiento.fecha_cierre = Estado.CERRADO, abonos[-1].fecha
    _guardar(movimiento, usuario)


@transaction.atomic
def guardar_movimiento(movimiento, usuario):
    """Crea o edita. El formulario ya validó los campos; aquí, lo que depende de los abonos."""
    anterior = bloquear(movimiento.pk) if movimiento.pk else None
    if anterior:
        if anterior.cerrado and anterior.motivo_cierre:
            raise ValidationError("Está cerrado: deshaz el cierre para cambiarlo.")
        abonos = _abonos(anterior)
        if abonos:
            if movimiento.tipo != anterior.tipo:
                que = "registros" if anterior.es_ahorro else "abonos"
                raise ValidationError(f"Ya tiene {que}: no se puede cambiar el tipo.")
            if movimiento.fecha > abonos[0].fecha:
                que = "al primer registro" if anterior.es_ahorro else "a la primera devolución o abono"
                raise ValidationError(f"La fecha no puede ser posterior {que}.")
            if movimiento.es_prestamo and movimiento.valor < sum(a.capital for a in abonos):
                raise ValidationError("El valor no puede ser menor que el capital ya abonado.")
            if movimiento.empleado_id != anterior.empleado_id and any(a.pago_nomina_id for a in abonos):
                raise ValidationError("Tiene abonos de Nómina: no se puede cambiar el empleado.")
    if not movimiento.tiene_estado:
        movimiento.estado, movimiento.fecha_cierre = "", None
    elif not movimiento.estado:
        movimiento.estado = Estado.ABIERTO
    _guardar(movimiento, usuario)
    actualizar(movimiento, usuario)
    return movimiento


@transaction.atomic
def eliminar_movimiento(movimiento, usuario):
    movimiento = bloquear(movimiento.pk)
    if _abonos(movimiento):
        que = "registros" if movimiento.es_ahorro else "devoluciones o abonos"
        raise ValidationError(f"Tiene {que}: elimínalos primero.")
    if movimiento.cerrado:
        raise ValidationError("Está cerrado: deshaz el cierre antes de eliminarlo.")
    movimiento.activo = False
    return _guardar(movimiento, usuario, f"Eliminado por {usuario}")


def _validar_fecha(movimiento, fecha, tras_cierre):
    if fecha > timezone.localdate():
        raise ValidationError("La fecha no puede ser futura.")
    if fecha < movimiento.fecha:
        raise ValidationError("La fecha no puede ser anterior a la del movimiento.")
    if tras_cierre and fecha < movimiento.fecha_cierre:
        raise ValidationError("Ya está cerrado: la fecha no puede ser anterior al cierre.")


def _exigir_cambiable(abono, desde_nomina):
    if abono.pago_nomina_id and not desde_nomina:
        raise ValidationError("Este abono salió de un pago de nómina: cámbialo en Nómina.")
    movimiento = abono.movimiento
    if movimiento.cerrado and movimiento.motivo_cierre and not abono.tras_cierre:
        raise ValidationError("El movimiento está cerrado: deshaz el cierre para cambiar este abono.")


@transaction.atomic
def guardar_abono(movimiento, usuario, fecha, abono=None, monto=0, capital=0, interes=0, medio="", nota="", pago_nomina=None, sacar=False):
    """Registra o corrige. En inversión y ahorro se da `monto` (en ahorro, `sacar` dice hacia dónde va);
    en préstamos, `capital` e `interes`."""
    movimiento = bloquear(movimiento.pk)
    if abono is not None:
        abono = AbonoCaja.objects.select_related("movimiento").get(pk=abono.pk, movimiento=movimiento, activo=True)
        _exigir_cambiable(abono, pago_nomina is not None)
        tras_cierre = abono.tras_cierre
    else:
        if not admite_abonos(movimiento):
            raise ValidationError("Este movimiento no recibe más abonos.")
        tras_cierre = movimiento.cerrado
        abono = AbonoCaja(movimiento=movimiento, tras_cierre=tras_cierre)
    _validar_fecha(movimiento, fecha, tras_cierre)
    if movimiento.es_ahorro:
        if monto <= 0:
            raise ValidationError("Escribe el valor.")
        if abono.pk:
            sacar = abono.capital > 0  # al corregir no cambia si fue agregado o sacado
        abono.agregado, abono.capital = (0, monto) if sacar else (monto, 0)
        abono.extra = abono.recuperado = 0
    elif movimiento.es_colocacion:
        if monto <= 0:
            raise ValidationError("Escribe cuánto volvió.")
        # El reparto en capital, rendimiento y recuperado lo hace actualizar().
        abono.capital, abono.extra, abono.recuperado = 0, monto, 0
    else:
        if capital < 0 or interes < 0 or capital + interes <= 0:
            raise ValidationError("Escribe cuánto se abonó a capital o a interés.")
        otros = [a for a in _abonos(movimiento) if a.pk != abono.pk]
        if tras_cierre:
            maximo = max(movimiento.perdida - sum(a.recuperado for a in otros), 0)
            abono.capital, abono.recuperado = 0, capital
        else:
            maximo = max(movimiento.valor - sum(a.capital for a in otros), 0)
            abono.capital, abono.recuperado = capital, 0
        if capital > maximo:
            raise ValidationError(f"El capital no puede pasar de {formato_cop(maximo)}, lo que falta por devolver.")
        abono.extra = interes
    if abono.total > TOPE:
        raise ValidationError("El valor es demasiado grande.")
    abono.fecha, abono.medio_pago, abono.nota, abono.pago_nomina = fecha, medio, nota, pago_nomina
    _guardar(abono, usuario)
    actualizar(movimiento, usuario)
    abono.refresh_from_db()
    return abono


@transaction.atomic
def eliminar_abono(abono, usuario, desde_nomina=False):
    movimiento = bloquear(abono.movimiento_id)
    abono = AbonoCaja.objects.select_related("movimiento").get(pk=abono.pk, activo=True)
    _exigir_cambiable(abono, desde_nomina)
    abono.activo = False
    _guardar(abono, usuario, f"Eliminado por {usuario}")
    actualizar(movimiento, usuario)


@transaction.atomic
def cerrar(movimiento, fecha, motivo, usuario):
    """El capital que no volvió queda como pérdida en la fecha de cierre."""
    movimiento = bloquear(movimiento.pk)
    if not movimiento.tiene_estado or movimiento.cerrado:
        raise ValidationError("Este movimiento no se puede cerrar.")
    abonos = _abonos(movimiento)
    _validar_fecha(movimiento, fecha, False)
    if abonos and fecha < abonos[-1].fecha:
        raise ValidationError("El cierre no puede ser anterior al último abono.")
    pendiente = capital_pendiente(movimiento)
    motivo = " ".join(motivo.split())
    if movimiento.tipo == Tipo.PRESTAMO_RECIBIDO and (pendiente or _interes_sin_pagar(movimiento)):
        # TODO(decidir): qué hacer si al negocio le perdonan un préstamo recibido.
        raise ValidationError("El negocio todavía debe este préstamo: registra los abonos antes de cerrarlo.")
    if not motivo and (movimiento.es_prestamo or pendiente):
        raise ValidationError("Escribe el motivo del cierre.")
    movimiento.estado, movimiento.fecha_cierre = Estado.CERRADO, fecha
    movimiento.perdida, movimiento.motivo_cierre = pendiente, motivo or "Cerrado sin pérdida"
    return _guardar(movimiento, usuario, "Cerrado")


@transaction.atomic
def deshacer_cierre(movimiento, usuario):
    movimiento = bloquear(movimiento.pk)
    if not movimiento.cerrado or not movimiento.motivo_cierre:
        raise ValidationError("Se cerró al quedar pagado: para reabrirlo, elimina el abono.")
    if any(a.tras_cierre for a in _abonos(movimiento)):
        raise ValidationError("Ya hay pagos recibidos después del cierre: elimínalos primero.")
    movimiento.estado, movimiento.fecha_cierre, movimiento.perdida, movimiento.motivo_cierre = Estado.ABIERTO, None, 0, ""
    _guardar(movimiento, usuario, "Cierre deshecho")
    actualizar(movimiento, usuario)
    return movimiento


# ───────── Cifras ─────────


def totales_caja(desde, hasta):
    """Lo que cambia la ganancia entre dos fechas."""
    abonos = AbonoCaja.objects.filter(activo=True, movimiento__activo=True, fecha__range=(desde, hasta))

    def suma(qs, campo):
        return qs.aggregate(s=Sum(campo))["s"] or 0

    cerrados = MovimientoCaja.objects.filter(activo=True, estado=Estado.CERRADO, fecha_cierre__range=(desde, hasta))
    return {
        "rendimientos": suma(abonos.filter(movimiento__tipo__in=MovimientoCaja.COLOCACIONES), "extra"),
        "perdidas": suma(cerrados, "perdida"),
        "intereses_cobrados": suma(abonos.filter(movimiento__tipo=Tipo.PRESTAMO_OTORGADO), "extra"),
        "intereses_pagados": suma(abonos.filter(movimiento__tipo=Tipo.PRESTAMO_RECIBIDO), "extra"),
        "recuperado": suma(abonos, "recuperado"),
    }


def abiertos():
    return (
        MovimientoCaja.objects.filter(activo=True, estado=Estado.ABIERTO)
        .select_related("empleado").prefetch_related("abonos")
    )


def saldos_caja():
    """A hoy: lo invertido y prestado sin volver, lo que hay ahorrado y lo que el negocio debe (capital)."""
    saldos = {tipo: 0 for tipo in MovimientoCaja.CON_ESTADO}
    for movimiento in abiertos():
        saldos[movimiento.tipo] += capital_pendiente(movimiento)
    return {
        "invertido": saldos[Tipo.INVERSION],
        "ahorrado": sum(
            saldo_ahorro(m)
            for m in MovimientoCaja.objects.filter(activo=True, tipo=Tipo.AHORRO).prefetch_related("abonos")
        ),
        "prestado": saldos[Tipo.PRESTAMO_OTORGADO],
        "debe": saldos[Tipo.PRESTAMO_RECIBIDO],
    }


def avisos_de_cuotas(hoy):
    """Préstamos abiertos con cuotas vencidas o que vencen en ≤3 días, lo más atrasado primero."""
    avisos = []
    for movimiento in abiertos().filter(tipo__in=MovimientoCaja.PRESTAMOS, meses__isnull=False):
        cuotas = cuotas_de(movimiento, hoy)
        vencidas = [c for c in cuotas if c.estado == "VENCIDA"]
        proximas = [c for c in cuotas if c.estado == "PROXIMA"][:1]
        for urgentes in filter(None, (vencidas, proximas)):
            avisos.append({
                "movimiento": movimiento,
                "vencida": urgentes is vencidas,
                "cuotas": urgentes,
                "de": len(cuotas),
                "capital": sum(c.falta_capital for c in urgentes),
                "interes": sum(c.falta_interes for c in urgentes),
                "fecha": urgentes[0].fecha,
            })
    return sorted(avisos, key=lambda a: a["fecha"])
