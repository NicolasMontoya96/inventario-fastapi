"""Antes: un monto_pagado negativo pasaba la única validación existente
('monto_pagado > saldo_deuda') y 'saldo_deuda -= monto_pagado' en realidad
AUMENTABA la deuda del cliente en vez de reducirla."""
from decimal import Decimal
from tests.conftest import fijar_saldo_deuda


def test_monto_negativo_se_rechaza(client, cliente_id, session):
    fijar_saldo_deuda(session, cliente_id, "100000")
    resp = client.post("/clientes/abonos", json={"cliente_id": cliente_id, "monto_pagado": "-50000"})
    assert resp.status_code == 422

    from db import models
    cliente = session.get(models.Cliente, cliente_id)
    assert cliente.saldo_deuda == Decimal("100000")  # intacta


def test_monto_cero_se_rechaza(client, cliente_id, session):
    fijar_saldo_deuda(session, cliente_id, "100000")
    resp = client.post("/clientes/abonos", json={"cliente_id": cliente_id, "monto_pagado": "0"})
    assert resp.status_code == 422


def test_abono_normal_reduce_la_deuda(client, cliente_id, session):
    fijar_saldo_deuda(session, cliente_id, "100000")
    resp = client.post("/clientes/abonos", json={"cliente_id": cliente_id, "monto_pagado": "30000"})
    assert resp.status_code == 201, resp.text

    from db import models
    cliente = session.get(models.Cliente, cliente_id)
    assert cliente.saldo_deuda == Decimal("70000")


def test_no_se_puede_abonar_mas_de_lo_que_se_debe(client, cliente_id, session):
    fijar_saldo_deuda(session, cliente_id, "50000")
    resp = client.post("/clientes/abonos", json={"cliente_id": cliente_id, "monto_pagado": "999999"})
    assert resp.status_code == 400
