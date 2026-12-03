"""Antes: una cantidad negativa en una compra hacía 'stock += cantidad'
restar stock en vez de sumarlo — una "compra" que en realidad descontaba
inventario."""
from decimal import Decimal


def test_cantidad_negativa_se_rechaza(client, proveedor_id, producto_id, session):
    payload = {
        "proveedor_id": proveedor_id,
        "numero_factura": "FAC-001",
        "items": [{"producto_id": producto_id, "cantidad": -5, "precio_compra": "50000"}],
    }
    resp = client.post("/compras/", json=payload)
    assert resp.status_code == 422

    from db import models
    producto = session.get(models.Producto, producto_id)
    assert producto.stock == 10  # intacto


def test_precio_compra_negativo_se_rechaza(client, proveedor_id, producto_id):
    payload = {
        "proveedor_id": proveedor_id,
        "numero_factura": "FAC-002",
        "items": [{"producto_id": producto_id, "cantidad": 5, "precio_compra": "-1"}],
    }
    resp = client.post("/compras/", json=payload)
    assert resp.status_code == 422


def test_compra_normal_aumenta_el_stock(client, proveedor_id, producto_id, session):
    payload = {
        "proveedor_id": proveedor_id,
        "numero_factura": "FAC-003",
        "items": [{"producto_id": producto_id, "cantidad": 5, "precio_compra": "60000"}],
    }
    resp = client.post("/compras/", json=payload)
    assert resp.status_code == 201, resp.text

    from db import models
    producto = session.get(models.Producto, producto_id)
    assert producto.stock == 15  # 10 + 5
    assert producto.precio_compra == Decimal("60000")  # costo histórico actualizado
