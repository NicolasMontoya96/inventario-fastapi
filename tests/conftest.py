"""
Configuración común de pytest para el backend.

IMPORTANTE: las variables de entorno se fijan ANTES de importar cualquier
módulo de la app (auth.auth y db.database leen os.getenv(...) apenas se
importan, y auth.auth directamente revienta con RuntimeError si falta
SECRET_KEY) — por eso están a nivel de módulo, arriba de todo, y no dentro
de un fixture.
"""
import os
import tempfile
from pathlib import Path

_TMP_DIR = tempfile.mkdtemp(prefix="inventario_test_")
_DB_PATH = Path(_TMP_DIR) / "test.db"

os.environ["SECRET_KEY"] = "clave-de-prueba-solo-para-tests-no-es-real"
os.environ["DATABASE_URL"] = f"sqlite:///{_DB_PATH}"
os.environ["WOMPI_EVENTS_SECRET"] = "secreto-de-prueba-wompi"
os.environ.setdefault("WOMPI_PUBLIC_KEY", "pub_test_dummy")
os.environ.setdefault("WOMPI_INTEGRITY_SECRET", "integridad-de-prueba")

import pytest
from decimal import Decimal
from fastapi import FastAPI
from fastapi.testclient import TestClient
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlmodel import Session, SQLModel, select

# --- Shim: JSONB (solo-Postgres) no se puede crear en SQLite. Producto usa
# JSONB en `especificaciones`; sin esto, create_all() revienta al armar la
# base de datos de pruebas. Esto NO toca el modelo de producción — solo le
# enseña a SQLAlchemy cómo compilar ese tipo cuando el dialecto es sqlite,
# que es el único que usan estos tests.
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB


@compiles(JSONB, "sqlite")
def _compilar_jsonb_como_json_en_sqlite(type_, compiler, **kw):
    return "JSON"


from db.database import engine, get_session
from db import models  # noqa: F401 — necesario para que SQLModel.metadata conozca las tablas
from limiter import limiter
from auth.auth import obtener_usuario_actual
from routers import producto, categoria, cliente, venta, compra, devolucion, usuario, pedidoWeb


@pytest.fixture(scope="session", autouse=True)
def _preparar_base_de_datos():
    SQLModel.metadata.create_all(engine)
    yield
    SQLModel.metadata.drop_all(engine)


@pytest.fixture(autouse=True)
def _limpiar_tablas_y_limiter():
    """Cada test arranca con tablas vacías y el contador del rate limiter en
    cero — si no, un test que dispara 5 logins puede heredar intentos de
    otro test corrido segundos antes y fallar por una razón que no es la
    que se está probando."""
    limiter.reset()
    yield
    with Session(engine) as session:
        for tabla in reversed(SQLModel.metadata.sorted_tables):
            session.exec(tabla.delete())
        session.commit()
    limiter.reset()


@pytest.fixture()
def app():
    test_app = FastAPI()
    test_app.state.limiter = limiter
    test_app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    # producto.py y categoria.py ponen el candado directamente en cada ruta
    # de escritura (no a nivel de router), así que aunque no se agregue
    # dependencies=[...] al incluirlos aquí, esas rutas igual piden login.
    # Lo sobreescribimos: estos tests ejercitan la lógica de negocio de
    # cada endpoint, no la capa de autenticación (esa se prueba aparte en
    # test_login.py contra /autenticacion/login, que es público de por sí).
    test_app.include_router(producto.router)
    test_app.include_router(categoria.router)
    test_app.include_router(cliente.router)
    test_app.include_router(venta.router)
    test_app.include_router(compra.router)
    test_app.include_router(devolucion.router)
    test_app.include_router(usuario.router)
    test_app.include_router(pedidoWeb.router)

    def _get_session_override():
        with Session(engine) as session:
            yield session

    test_app.dependency_overrides[get_session] = _get_session_override
    test_app.dependency_overrides[obtener_usuario_actual] = lambda: {"sub": "test"}
    return test_app


@pytest.fixture()
def client(app):
    return TestClient(app)


@pytest.fixture()
def session():
    with Session(engine) as session:
        yield session


# --- Fixtures de datos base ---------------------------------------------

@pytest.fixture()
def categoria_id(session):
    cat = models.Categoria(nombre="Perfumes", descripcion="Fragancias")
    session.add(cat)
    session.commit()
    session.refresh(cat)
    return cat.id


@pytest.fixture()
def proveedor_id(session):
    prov = models.Proveedor(nombre_empresa="Proveedor de Prueba", nit="900123456-1")
    session.add(prov)
    session.commit()
    session.refresh(prov)
    return prov.id


@pytest.fixture()
def producto_id(session, categoria_id, proveedor_id):
    """Producto activo con stock, listo para vender/comprar/devolver."""
    prod = models.Producto(
        nombre="Perfume de Prueba",
        precio_compra=Decimal("50000"),
        precio_venta=Decimal("100000"),
        stock=10,
        categoria_id=categoria_id,
        proveedor_id=proveedor_id,
        activo=True,
    )
    session.add(prod)
    session.commit()
    session.refresh(prod)
    return prod.id


@pytest.fixture()
def cliente_id(session):
    cli = models.Cliente(nombre="Cliente de Prueba", apellido="Apellido")
    session.add(cli)
    session.commit()
    session.refresh(cli)
    return cli.id


def fijar_saldo_deuda(session, cliente_id, monto):
    """Ajusta la deuda del cliente directo en la BD (no hay endpoint para
    fijar una deuda inicial a propósito — ver hallazgo del campo "Saldo Base
    Deuda" que el backend ignora)."""
    cli = session.get(models.Cliente, cliente_id)
    cli.saldo_deuda = Decimal(str(monto))
    session.add(cli)
    session.commit()
