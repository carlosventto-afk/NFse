"""Rascunhos das telas Emitir NF-e/NFC-e (salvar e continuar depois).

O conteudo (`dados`) e opaco: quem valida e a emissao. Toda rota filtra pela
empresa ativa; rascunho de outra empresa responde 404.
"""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models import RascunhoNfe, Usuario
from app.schemas import RascunhoNfeIn, RascunhoNfeOut, RascunhoNfeResumoOut
from app.security import ContextoAutenticado, get_empresa_ativa

router = APIRouter(prefix="/rascunhos-nfe", tags=["rascunhos-nfe"])


async def _buscar(session: AsyncSession, rascunho_id: uuid.UUID, empresa_id) -> RascunhoNfe:
    rascunho = await session.get(RascunhoNfe, rascunho_id)
    if rascunho is None or rascunho.empresa_id != empresa_id:
        raise HTTPException(status_code=404, detail="Rascunho não encontrado")
    return rascunho


async def _saida(session: AsyncSession, rascunho: RascunhoNfe) -> RascunhoNfeOut:
    usuario = await session.get(Usuario, rascunho.atualizado_por_id)
    return RascunhoNfeOut(
        id=rascunho.id, modelo=rascunho.modelo, resumo=rascunho.resumo,
        atualizado_em=rascunho.atualizado_em,
        atualizado_por_email=usuario.email if usuario else "",
        dados=rascunho.dados,
    )


@router.get("", response_model=list[RascunhoNfeResumoOut])
async def listar_rascunhos(
    modelo: int | None = None,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> list[RascunhoNfeResumoOut]:
    stmt = (
        select(RascunhoNfe, Usuario.email)
        .join(Usuario, Usuario.id == RascunhoNfe.atualizado_por_id)
        .where(RascunhoNfe.empresa_id == contexto.empresa_id)
        .order_by(RascunhoNfe.atualizado_em.desc())
    )
    if modelo is not None:
        stmt = stmt.where(RascunhoNfe.modelo == modelo)
    linhas = (await session.execute(stmt)).all()
    return [
        RascunhoNfeResumoOut(
            id=r.id, modelo=r.modelo, resumo=r.resumo, atualizado_em=r.atualizado_em,
            atualizado_por_email=email,
        )
        for r, email in linhas
    ]


@router.get("/{rascunho_id}", response_model=RascunhoNfeOut)
async def obter_rascunho(
    rascunho_id: uuid.UUID,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> RascunhoNfeOut:
    return await _saida(session, await _buscar(session, rascunho_id, contexto.empresa_id))


@router.post("", response_model=RascunhoNfeOut, status_code=201)
async def criar_rascunho(
    entrada: RascunhoNfeIn,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> RascunhoNfeOut:
    agora = datetime.now(timezone.utc)
    rascunho = RascunhoNfe(
        empresa_id=contexto.empresa_id, modelo=entrada.modelo, dados=entrada.dados,
        resumo=entrada.resumo, criado_por_id=contexto.usuario.id,
        atualizado_por_id=contexto.usuario.id, criado_em=agora, atualizado_em=agora,
    )
    session.add(rascunho)
    await session.commit()
    await session.refresh(rascunho)
    return await _saida(session, rascunho)


@router.put("/{rascunho_id}", response_model=RascunhoNfeOut)
async def atualizar_rascunho(
    rascunho_id: uuid.UUID,
    entrada: RascunhoNfeIn,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> RascunhoNfeOut:
    rascunho = await _buscar(session, rascunho_id, contexto.empresa_id)
    # O modelo nao muda: um rascunho de NFC-e continua sendo de NFC-e.
    rascunho.dados = entrada.dados
    rascunho.resumo = entrada.resumo
    rascunho.atualizado_por_id = contexto.usuario.id
    rascunho.atualizado_em = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(rascunho)
    return await _saida(session, rascunho)


@router.delete("/{rascunho_id}", status_code=204)
async def excluir_rascunho(
    rascunho_id: uuid.UUID,
    contexto: ContextoAutenticado = Depends(get_empresa_ativa),
    session: AsyncSession = Depends(get_db),
) -> Response:
    rascunho = await _buscar(session, rascunho_id, contexto.empresa_id)
    await session.delete(rascunho)
    await session.commit()
    return Response(status_code=204)
