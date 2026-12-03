"""Antes: una cantidad negativa en una devolución hacía 'stock +=
cantidad' restar stock en vez de devolverlo, y aumentaba la deuda del
cliente en vez de reducirla."""
from decimal import Decimal

from sqlmodel import select

from db import models


def _crear_venta_a_credito(client, cliente_id, producto_id, cantidad=4, precio_unitario="100000"):
    payload = {
        "cliente_id": cliente_id,
        "es_credito": True,
        "cuota_inicial": "0",
        "metodo_pago": "Efectivo",
        "items": [{"producto_id": producto_id, "cantidad": cantidad, "precio_unitario": precio_unitario}],
    }
    resp = client.post("/ventas/", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _obtener_detalle_id(session, venta_id):
    """POST /ventas/ devuelve response_model=Ventas (la tabla), que no trae
    anidado el detalle — hay que ir a buscarlo a la base de datos, igual
    que haría cualquier otro consumidor real de este endpoint."""
    detalle = session.exec(
        select(models.DetalleVenta).where(models.DetalleVenta.venta_id == venta_id)
    ).first()
    return detalle.id


def test_cantidad_negativa_se_rechaza(client, cliente_id, producto_id, session):
    venta = _crear_venta_a_credito(client, cliente_id, producto_id)
    detalle_id = _obtener_detalle_id(session, venta["id"])

    payload = {
        "venta_id": venta["id"],
        "motivo": "Prueba",
        "total_devolucion": "0",
        "items": [{"detalle_venta_id": detalle_id, "producto_id": producto_id, "cantidad": -1, "precio_unitario": "100000"}],
    }
    resp = client.post("/devoluciones/", json=payload)
    assert resp.status_code == 422

    producto = session.get(models.Producto, producto_id)
    assert producto.stock == 6  # 10 - 4, sin tocar por la devolución rechazada


def test_devolucion_normal_devuelve_stock_y_reduce_deuda(client, cliente_id, producto_id, session):
    venta = _crear_venta_a_credito(client, cliente_id, producto_id, cantidad=4, precio_unitario="100000")
    detalle_id = _obtener_detalle_id(session, venta["id"])

    cliente_antes = session.get(models.Cliente, cliente_id)
    assert cliente_antes.saldo_deuda == Decimal("400000")

    payload = {
        "venta_id": venta["id"],
        "motivo": "Producto defectuoso",
        "total_devolucion": "200000",
        "items": [{"detalle_venta_id": detalle_id, "producto_id": producto_id, "cantidad": 2, "precio_unitario": "100000"}],
    }
    resp = client.post("/devoluciones/", json=payload)
    assert resp.status_code == 201, resp.text

    # El POST se procesó en otra sesión (la del dependency override) — sin
    # esto, producto/cliente ya cacheados en esta sesión (cliente_antes, el
    # producto de la fixture) devolverían sus valores viejos en vez de ir a
    # buscar lo que de verdad quedó en la base de datos.
    session.expire_all()
    producto = session.get(models.Producto, producto_id)
    cliente = session.get(models.Cliente, cliente_id)
    assert producto.stock == 8  # 6 + 2 devueltas
    assert cliente.saldo_deuda == Decimal("200000")  # 400000 - 200000


def test_no_se_puede_devolver_mas_de_lo_vendido(client, cliente_id, producto_id, session):
    venta = _crear_venta_a_credito(client, cliente_id, producto_id, cantidad=2, precio_unitario="100000")
    detalle_id = _obtener_detalle_id(session, venta["id"])

    payload = {
        "venta_id": venta["id"],
        "motivo": "Intento invalido",
        "total_devolucion": "0",
        "items": [{"detalle_venta_id": detalle_id, "producto_id": producto_id, "cantidad": 99, "precio_unitario": "100000"}],
    }
    resp = client.post("/devoluciones/", json=payload)
    assert resp.status_code == 400
