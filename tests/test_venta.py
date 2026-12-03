"""
Cubre el bug más serio encontrado en la revisión: una cantidad o cuota
inicial negativa en una venta invertía la lógica de stock y de deuda en
vez de bloquearse.
"""
from decimal import Decimal


def _payload_venta(cliente_id, producto_id, cantidad=2, precio_unitario="100000",
                    es_credito=False, cuota_inicial=None, metodo_pago="Efectivo"):
    total_estimado = Decimal(precio_unitario) * cantidad
    if cuota_inicial is None:
        cuota_inicial = str(total_estimado) if not es_credito else "0"
    return {
        "cliente_id": cliente_id,
        "es_credito": es_credito,
        "cuota_inicial": cuota_inicial,
        "metodo_pago": metodo_pago,
        "items": [
            {"producto_id": producto_id, "cantidad": cantidad, "precio_unitario": precio_unitario}
        ],
    }


def test_cantidad_negativa_se_rechaza_antes_de_tocar_stock(client, cliente_id, producto_id, session):
    """Antes: una cantidad negativa pasaba 'stock < cantidad' sin problema
    y 'stock -= cantidad' en realidad SUMABA stock. Ahora debe rechazarse
    con 422 (validación de Pydantic) antes de llegar a la base de datos."""
    payload = _payload_venta(cliente_id, producto_id, cantidad=-3)
    resp = client.post("/ventas/", json=payload)
    assert resp.status_code == 422

    from db import models
    producto = session.get(models.Producto, producto_id)
    assert producto.stock == 10  # intacto, no se infló


def test_precio_unitario_negativo_se_rechaza(client, cliente_id, producto_id):
    payload = _payload_venta(cliente_id, producto_id, cantidad=1, precio_unitario="-50000")
    resp = client.post("/ventas/", json=payload)
    assert resp.status_code == 422


def test_cuota_inicial_negativa_en_credito_se_rechaza(client, cliente_id, producto_id):
    """Antes: cuota_inicial negativa no activaba la validación de
    'deuda_generada < 0' (al contrario, la aumentaba), inflando la deuda
    del cliente por encima del total real de la venta."""
    payload = _payload_venta(
        cliente_id, producto_id, cantidad=1, precio_unitario="100000",
        es_credito=True, cuota_inicial="-50000",
    )
    resp = client.post("/ventas/", json=payload)
    assert resp.status_code == 422


def test_venta_de_contado_normal_descuenta_stock_y_no_genera_deuda(client, cliente_id, producto_id, session):
    payload = _payload_venta(cliente_id, producto_id, cantidad=3, precio_unitario="100000")
    resp = client.post("/ventas/", json=payload)
    assert resp.status_code == 201, resp.text

    from db import models
    producto = session.get(models.Producto, producto_id)
    cliente = session.get(models.Cliente, cliente_id)
    assert producto.stock == 7  # 10 - 3
    assert cliente.saldo_deuda == Decimal("0.0")


def test_venta_a_credito_genera_la_deuda_correcta(client, cliente_id, producto_id, session):
    # Total = 2 * 100000 = 200000, abona 50000 de una vez -> queda debiendo 150000
    payload = _payload_venta(
        cliente_id, producto_id, cantidad=2, precio_unitario="100000",
        es_credito=True, cuota_inicial="50000",
    )
    resp = client.post("/ventas/", json=payload)
    assert resp.status_code == 201, resp.text

    from db import models
    cliente = session.get(models.Cliente, cliente_id)
    assert cliente.saldo_deuda == Decimal("150000")


def test_stock_insuficiente_se_rechaza_con_400(client, cliente_id, producto_id):
    payload = _payload_venta(cliente_id, producto_id, cantidad=999, precio_unitario="100000")
    resp = client.post("/ventas/", json=payload)
    assert resp.status_code == 400
