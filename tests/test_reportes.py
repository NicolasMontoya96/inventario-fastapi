"""Antes: el reporte de valorización de inventario (Excel) incluía
productos inactivos (soft-deleted) en el total — el número que ve el
dueño del negocio quedaba inflado por productos que ya 'no existen'."""
from decimal import Decimal
from io import BytesIO

import openpyxl


def test_producto_inactivo_no_cuenta_en_la_valorizacion(client, categoria_id, proveedor_id, session):
    from db import models

    activo = models.Producto(
        nombre="Producto Activo", precio_compra=Decimal("1000"), precio_venta=Decimal("2000"),
        stock=10, categoria_id=categoria_id, proveedor_id=proveedor_id, activo=True,
    )
    inactivo = models.Producto(
        nombre="Producto Eliminado", precio_compra=Decimal("999999"), precio_venta=Decimal("1999999"),
        stock=50, categoria_id=categoria_id, proveedor_id=proveedor_id, activo=False,
    )
    session.add(activo)
    session.add(inactivo)
    session.commit()

    resp = client.get("/clientes/global/inventario-excel")
    assert resp.status_code == 200

    wb = openpyxl.load_workbook(BytesIO(resp.content))
    ws = wb.active

    nombres_en_hoja = {ws.cell(row=r, column=3).value for r in range(6, ws.max_row + 1)}
    assert "Producto Activo" in nombres_en_hoja
    assert "Producto Eliminado" not in nombres_en_hoja

    # Con 1 solo producto activo, la fila de total es la 7 (6 + 1 fila de datos)
    total_capital = ws.cell(row=7, column=7).value
    assert total_capital == 10 * 1000.0  # NO 10*1000 + 50*999999
