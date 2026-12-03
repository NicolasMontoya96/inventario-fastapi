"""Webhook de Wompi: idempotencia real (por transacción, no solo por
estado), verificación de monto, y que un pedido "pagado" quede final.
También cubre el caso de reintento: un primer intento fallido libera el
stock reservado, y una aprobación posterior (transacción distinta) debe
volver a reservarlo antes de marcar el pedido como pagado."""
import hashlib
import os
import uuid
from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from routers import pedidoWeb as pedidoWeb_module


@pytest.fixture(autouse=True)
def _sin_correos_reales(monkeypatch):
    """El webhook real envía un correo de confirmación — lo aislamos para
    que estos tests prueben la lógica de pagos, no el envío de correos."""
    llamadas = []
    monkeypatch.setattr(
        pedidoWeb_module, "enviar_correo_pago_confirmado",
        lambda pedido: llamadas.append(pedido.id),
    )
    return llamadas


def _crear_pedido_reservado(session, producto_id, cantidad=2, precio_unitario=Decimal("100000")):
    """Crea un PedidoWeb 'pendiente' con el stock ya descontado, imitando
    lo que hace crear_pedido() (reserva atómica) sin pasar por el endpoint
    completo — lo que está bajo prueba aquí es el webhook, no el checkout."""
    from db import models

    producto = session.get(models.Producto, producto_id)
    producto.stock -= cantidad
    session.add(producto)

    pedido = models.PedidoWeb(
        nombre_cliente="Cliente Web", telefono_cliente="3000000000",
        direccion_envio="Calle falsa 123", acepta_tratamiento_datos=True,
        total_pedido=precio_unitario * cantidad,
        referencia_pago=f"MA-TEST-{uuid.uuid4().hex[:8].upper()}",
        expira_en=datetime.now() + timedelta(minutes=15),
    )
    session.add(pedido)
    session.commit()
    session.refresh(pedido)

    detalle = models.DetallePedidoWeb(
        pedido_id=pedido.id, producto_id=producto_id, cantidad=cantidad,
        precio_unitario=precio_unitario, nombre_producto=producto.nombre,
    )
    session.add(detalle)
    session.commit()
    session.refresh(pedido)
    return pedido


def _payload_webhook(transaction_id, referencia, estado, amount_in_cents, timestamp=None):
    timestamp = timestamp or "1700000000"
    propiedades = ["transaction.id", "transaction.status", "transaction.amount_in_cents"]
    data = {"id": transaction_id, "status": estado, "amount_in_cents": amount_in_cents, "reference": referencia}
    cadena = "".join(str(data[p.split(".")[1]]) for p in propiedades) + str(timestamp)
    cadena += os.environ["WOMPI_EVENTS_SECRET"]
    checksum = hashlib.sha256(cadena.encode()).hexdigest().upper()

    return {
        "timestamp": timestamp,
        "signature": {"properties": propiedades, "checksum": checksum},
        "data": {"transaction": {
            "id": transaction_id, "status": estado,
            "amount_in_cents": amount_in_cents, "reference": referencia,
        }},
    }


def test_checksum_invalido_se_rechaza(client, session, producto_id):
    pedido = _crear_pedido_reservado(session, producto_id)
    payload = _payload_webhook("txn-1", pedido.referencia_pago, "APPROVED", 200000)
    payload["signature"]["checksum"] = "0" * 64  # invalida a propósito

    resp = client.post("/pedidos-web/webhook-wompi", json=payload)
    assert resp.status_code == 401

    session.expire_all()
    from db import models
    assert session.get(models.PedidoWeb, pedido.id).estado == "pendiente"


def test_aprobado_marca_pagado_y_envia_un_solo_correo(client, session, producto_id, _sin_correos_reales):
    pedido = _crear_pedido_reservado(session, producto_id, cantidad=2, precio_unitario=Decimal("100000"))
    payload = _payload_webhook("txn-aprobado", pedido.referencia_pago, "APPROVED", 20000000)

    resp = client.post("/pedidos-web/webhook-wompi", json=payload)
    assert resp.status_code == 200

    # El webhook corre en otra sesión (la del dependency override) — sin
    # esto, el 'pedido' ya cacheado en esta sesión (lo cargó/refrescó
    # _crear_pedido_reservado) devolvería su estado viejo en vez de ir a
    # buscar lo que de verdad quedó en la base de datos.
    session.expire_all()
    from db import models
    assert session.get(models.PedidoWeb, pedido.id).estado == "pagado"
    assert _sin_correos_reales == [pedido.id]


def test_reenvio_del_mismo_evento_no_duplica_el_correo(client, session, producto_id, _sin_correos_reales):
    """Idempotencia real: Wompi puede reenviar el MISMO evento (p. ej. si no
    respondemos 200 a tiempo). Antes esto se detectaba con
    'estado != pendiente', que también es cierto aquí, así que ya
    funcionaba para este caso puntual — lo que falla es el de abajo."""
    pedido = _crear_pedido_reservado(session, producto_id)
    payload = _payload_webhook("txn-repetido", pedido.referencia_pago, "APPROVED", 20000000)

    assert client.post("/pedidos-web/webhook-wompi", json=payload).status_code == 200
    assert client.post("/pedidos-web/webhook-wompi", json=payload).status_code == 200  # reenvío

    assert _sin_correos_reales == [pedido.id]  # un solo correo, no dos


def test_monto_distinto_al_facturado_no_marca_pagado(client, session, producto_id, _sin_correos_reales):
    pedido = _crear_pedido_reservado(session, producto_id, cantidad=2, precio_unitario=Decimal("100000"))
    # Pedido factura 200000 (20000000 centavos) pero el webhook reporta la mitad
    payload = _payload_webhook("txn-monto-raro", pedido.referencia_pago, "APPROVED", 10000000)

    resp = client.post("/pedidos-web/webhook-wompi", json=payload)
    assert resp.status_code == 200  # se ignora, no se rechaza con error

    session.expire_all()
    from db import models
    assert session.get(models.PedidoWeb, pedido.id).estado == "pendiente"
    assert _sin_correos_reales == []


def test_pedido_ya_pagado_no_se_vuelve_a_tocar(client, session, producto_id, _sin_correos_reales):
    pedido = _crear_pedido_reservado(session, producto_id)
    aprobado = _payload_webhook("txn-aprobado-1", pedido.referencia_pago, "APPROVED", 20000000)
    client.post("/pedidos-web/webhook-wompi", json=aprobado)

    # Un evento posterior y distinto que dijera "DECLINED" para la misma
    # referencia no debe revertir un pedido que ya está pagado.
    declinado_tardio = _payload_webhook("txn-declinado-tardio", pedido.referencia_pago, "DECLINED", 200000)
    resp = client.post("/pedidos-web/webhook-wompi", json=declinado_tardio)
    assert resp.status_code == 200

    session.expire_all()
    from db import models
    assert session.get(models.PedidoWeb, pedido.id).estado == "pagado"
    assert _sin_correos_reales == [pedido.id]  # sigue siendo un solo correo


def test_reintento_tras_fallo_reaparta_stock_y_marca_pagado(client, session, producto_id, _sin_correos_reales):
    """Antes: tras un primer intento fallido (que libera el stock), un
    segundo intento con la MISMA referencia pero otra transacción que sí
    se aprueba se ignoraba en silencio porque 'estado != pendiente' ya no
    era cierto. Ahora debe procesarse: re-reservar el stock y marcar
    pagado."""
    from db import models

    pedido = _crear_pedido_reservado(session, producto_id, cantidad=3, precio_unitario=Decimal("100000"))
    stock_tras_reserva = session.get(models.Producto, producto_id).stock

    fallido = _payload_webhook("txn-fallido", pedido.referencia_pago, "DECLINED", 300000)
    assert client.post("/pedidos-web/webhook-wompi", json=fallido).status_code == 200
    session.expire_all()

    producto = session.get(models.Producto, producto_id)
    assert producto.stock == stock_tras_reserva + 3  # el stock se devolvió
    assert session.get(models.PedidoWeb, pedido.id).estado == "fallido"

    aprobado_en_reintento = _payload_webhook("txn-aprobado-reintento", pedido.referencia_pago, "APPROVED", 30000000)
    resp = client.post("/pedidos-web/webhook-wompi", json=aprobado_en_reintento)
    assert resp.status_code == 200
    session.expire_all()

    assert session.get(models.PedidoWeb, pedido.id).estado == "pagado"
    assert session.get(models.Producto, producto_id).stock == stock_tras_reserva  # vuelto a reservar
    assert _sin_correos_reales == [pedido.id]
