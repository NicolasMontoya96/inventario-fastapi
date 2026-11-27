from fastapi import APIRouter, Depends, HTTPException, Request, status
from db.database import get_session
from fastapi.security import OAuth2PasswordRequestForm
from sqlmodel import Session, select
from datetime import timedelta
from db.models import Usuario
from db.schemas.userSchema import UsuarioCreate, Token, UsuarioResponse
from auth.auth import obtener_password_hash, verificar_password, crear_token_acceso, ACCESS_TOKEN_EXPIRE_MINUTES
from limiter import limiter

router = APIRouter(
    prefix="/autenticacion",
    tags=["autenticacion"]
)

# Hash "señuelo" sin contraseña real detrás, solo para que verificar_password
# tenga algo contra qué comparar cuando el usuario no existe (ver abajo).
_HASH_SEÑUELO = obtener_password_hash("este_usuario_no_existe_de_verdad")


'''
@router.post("/registro", response_model=UsuarioResponse, status_code=status.HTTP_201_CREATED)
def registrar_usuario(usuario: UsuarioCreate, session: Session = Depends(get_session)):
    
    # Verificamos que el nombre de usuario no exista ya
    usuario_db = session.exec(select(Usuario).where(Usuario.username == usuario.username)).first()
    if usuario_db:
        raise HTTPException(status_code=400, detail="El nombre de usuario ya está en uso")
    
   
    password_encriptada = obtener_password_hash(usuario.password)
    
    
    nuevo_usuario = Usuario(
        username=usuario.username,
        password_hash=password_encriptada,
        rol=usuario.rol 
    )
    
    session.add(nuevo_usuario)
    session.commit()
    session.refresh(nuevo_usuario)
    return nuevo_usuario
'''


@router.post("/login", response_model=Token)
@limiter.limit("5/minute")
def login_para_obtener_token(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    session: Session = Depends(get_session)
):
    # 1. Buscamos al usuario en la base de datos
    usuario = session.exec(select(Usuario).where(Usuario.username == form_data.username)).first()

    # 2. Si no existe o la contraseña no coincide, lanzamos error genérico.
    # Antes, cuando el usuario no existía, "not usuario" cortaba por
    # cortocircuito y nunca se llegaba a calcular el hash bcrypt — lo que en
    # teoría permite distinguir "usuario no existe" de "contraseña
    # incorrecta" por el tiempo de respuesta (más rápido cuando no existe).
    # Comparamos siempre contra un hash, real o señuelo, para que ambos
    # casos tomen aproximadamente el mismo tiempo.
    hash_a_comparar = usuario.password_hash if usuario else _HASH_SEÑUELO
    contraseña_valida = verificar_password(form_data.password, hash_a_comparar)
    if not usuario or not contraseña_valida:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario o contraseña incorrectos",
            headers={"WWW-Authenticate": "Bearer"},
        )
        
    # 3. Si todo está perfecto, "imprimimos" el Token (el gafete)
    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    token_generado = crear_token_acceso(
        data={"sub": usuario.username, "rol": usuario.rol},
        expires_delta=access_token_expires
    )
    
    # 4. El estándar exige devolver exactamente este JSON
    return {"access_token": token_generado, "token_type": "bearer"}