"""Antes: una categoria_id inválida pasaba de largo hasta el INSERT y
reventaba con un IntegrityError crudo (500) en vez de un 404 limpio (ya se
validaba proveedor_id, pero no categoria_id). También cubre que la
validación de negativos en ProductoBase/ProductoUpdate (corregida en una
pasada anterior de esta misma revisión) sigue intacta."""


def _payload_producto(categoria_id, proveedor_id, **overrides):
    base = {
        "nombre": "Producto de prueba",
        "precio_compra": "50000",
        "precio_venta": "100000",
        "stock": 5,
        "categoria_id": categoria_id,
        "proveedor_id": proveedor_id,
    }
    base.update(overrides)
    return base


def test_categoria_id_inexistente_da_404_no_500(client, categoria_id, proveedor_id):
    payload = _payload_producto(categoria_id=99999, proveedor_id=proveedor_id)
    resp = client.post("/productos/", json=payload)
    assert resp.status_code == 404
    assert "categor" in resp.json()["detail"].lower()


def test_proveedor_id_inexistente_da_404(client, categoria_id, proveedor_id):
    payload = _payload_producto(categoria_id=categoria_id, proveedor_id=99999)
    resp = client.post("/productos/", json=payload)
    assert resp.status_code == 404


def test_producto_valido_se_crea_bien(client, categoria_id, proveedor_id):
    payload = _payload_producto(categoria_id=categoria_id, proveedor_id=proveedor_id)
    resp = client.post("/productos/", json=payload)
    assert resp.status_code == 201, resp.text
    assert resp.json()["nombre"] == "Producto de prueba"


def test_precio_venta_negativo_se_rechaza_al_crear(client, categoria_id, proveedor_id):
    payload = _payload_producto(categoria_id=categoria_id, proveedor_id=proveedor_id, precio_venta="-1")
    resp = client.post("/productos/", json=payload)
    assert resp.status_code == 422


def test_stock_negativo_se_rechaza_al_editar(client, categoria_id, proveedor_id):
    payload = _payload_producto(categoria_id=categoria_id, proveedor_id=proveedor_id)
    creado = client.post("/productos/", json=payload).json()
    resp = client.patch(f"/productos/{creado['id']}", json={"stock": -5})
    assert resp.status_code == 422


def test_catalogo_publico_no_incluye_productos_no_publicados(client, categoria_id, proveedor_id):
    payload = _payload_producto(categoria_id=categoria_id, proveedor_id=proveedor_id)
    client.post("/productos/", json=payload)  # publicado_en_tienda=False por defecto
    resp = client.get("/productos/tienda")
    assert resp.status_code == 200
    assert resp.json() == []
