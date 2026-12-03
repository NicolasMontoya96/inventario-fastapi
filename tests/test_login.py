"""Login: credenciales válidas, inválidas, limitación de intentos (5/min)
y que SECRET_KEY sea obligatorio (sin valor de respaldo inseguro)."""
import importlib
import os

import pytest


@pytest.fixture()
def usuario_creado(session):
    from db import models
    from auth.auth import obtener_password_hash

    usuario = models.Usuario(
        username="admin_prueba",
        password_hash=obtener_password_hash("ClaveSegura123"),
        rol="admin",
    )
    session.add(usuario)
    session.commit()
    return usuario


def test_login_correcto_devuelve_token(client, usuario_creado):
    resp = client.post(
        "/autenticacion/login",
        data={"username": "admin_prueba", "password": "ClaveSegura123"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert len(body["access_token"]) > 10


def test_password_incorrecta_da_401(client, usuario_creado):
    resp = client.post(
        "/autenticacion/login",
        data={"username": "admin_prueba", "password": "clave-equivocada"},
    )
    assert resp.status_code == 401


def test_usuario_inexistente_da_401_con_el_mismo_mensaje(client, usuario_creado):
    """No debe distinguirse de una contraseña incorrecta (ni en el mensaje,
    que es lo único verificable sin medir tiempos de respuesta)."""
    resp_sin_usuario = client.post(
        "/autenticacion/login",
        data={"username": "no_existe", "password": "lo-que-sea"},
    )
    resp_password_mala = client.post(
        "/autenticacion/login",
        data={"username": "admin_prueba", "password": "clave-equivocada"},
    )
    assert resp_sin_usuario.status_code == 401
    assert resp_password_mala.status_code == 401
    assert resp_sin_usuario.json()["detail"] == resp_password_mala.json()["detail"]


def test_rate_limit_de_cinco_por_minuto(client, usuario_creado):
    for _ in range(5):
        resp = client.post(
            "/autenticacion/login",
            data={"username": "admin_prueba", "password": "clave-equivocada"},
        )
        assert resp.status_code == 401
    # El sexto intento en el mismo minuto debe bloquearse, no seguir
    # intentando autenticar.
    sexto = client.post(
        "/autenticacion/login",
        data={"username": "admin_prueba", "password": "clave-equivocada"},
    )
    assert sexto.status_code == 429


def test_secret_key_es_obligatorio_sin_valor_de_respaldo(monkeypatch):
    """auth.auth debe reventar al importarse si falta SECRET_KEY — nunca
    debe arrancar con una clave de respaldo conocida de antemano."""
    monkeypatch.delenv("SECRET_KEY", raising=False)
    import auth.auth as auth_module

    with pytest.raises(RuntimeError):
        importlib.reload(auth_module)

    # Lo dejamos como estaba para no romper el resto de la suite.
    monkeypatch.setenv("SECRET_KEY", "clave-de-prueba-solo-para-tests-no-es-real")
    importlib.reload(auth_module)
