"""Busca de municípios do IBGE para os campos de endereço das telas."""
from fastapi import APIRouter, Depends, Query

from app.municipios import buscar, municipio
from app.security import ContextoAutenticado, get_contexto_autenticado

router = APIRouter(prefix="/municipios", tags=["municipios"])


@router.get("")
async def buscar_municipios(
    busca: str = Query("", max_length=60),
    uf: str | None = Query(None, max_length=2),
    codigo: str | None = Query(None, max_length=7),
    _usuario: ContextoAutenticado = Depends(get_contexto_autenticado),
) -> list[dict]:
    """Por nome (parcial, sem acento) ou, com `codigo`, o município exato."""
    if codigo:
        achado = municipio(codigo)
        return [{"codigo": codigo, "nome": achado[0], "uf": achado[1]}] if achado else []
    return buscar(busca, uf=uf)
