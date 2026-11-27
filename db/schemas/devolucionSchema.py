from sqlmodel import SQLModel, Field
from typing import List, Optional
from decimal import Decimal
from datetime import datetime


class DetalleDevolucionCreate(SQLModel):
    detalle_venta_id: int
    producto_id: int
    # gt=0: una cantidad negativa hacía que "stock += cantidad" restara
    # stock en vez de devolverlo, y que la reducción de deuda calculada
    # a partir de ella la aumentara en vez de bajarla.
    cantidad: int = Field(gt=0)
    precio_unitario: Decimal = Field(ge=Decimal("0.0"))


class DevolucionCreate(SQLModel):
    venta_id: int
    motivo: str
    total_devolucion: Decimal
    items: List[DetalleDevolucionCreate]


class DetalleDevolucionResponse(SQLModel):
    id: int
    producto_id: int
    nombre_producto: str
    cantidad: int
    precio_unitario: Decimal


class DevolucionResponse(SQLModel):
    id: int
    fecha: datetime
    venta_id: int
    motivo: str
    total_devolucion: Decimal
    detalles: List[DetalleDevolucionResponse] = []

    class Config:
        from_attributes = True