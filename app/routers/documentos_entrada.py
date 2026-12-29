"""Documentos de entrada (NF-e/CT-e recebidos): destinatarios dos XMLs e, adiante, configuracao."""
import secrets
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db
from app.email import enviar_confirmacao_destinatario
from app.models import DestinatarioEntrada, Empresa
from app.schemas import ConfirmarDestinatarioIn, DestinatarioEntradaIn, DestinatarioEntradaOut
from app.security import ContextoAutenticado, exigir_admin_empresa

router = APIRouter(prefix="/documentos-entrada", tags=["documentos-entrada"])


def _saida(d: DestinatarioEntrada) -> DestinatarioEntradaOut:
    return DestinatarioEntradaOut(id=d.id, email=d.email, confirmado=d.confirmado_em is not None)


@router.get("/destinatarios", response_model=list[DestinatarioEntradaOut])
async def listar_destinatarios(
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa), session: AsyncSession = Depends(get_db),
) -> list[DestinatarioEntradaOut]:
    linhas = (await session.execute(
        select(DestinatarioEntrada).where(DestinatarioEntrada.empresa_id == contexto.empresa_id)
        .order_by(DestinatarioEntrada.criado_em)
    )).scalars()
    return [_saida(d) for d in linhas]


@router.post("/destinatarios", response_model=DestinatarioEntradaOut, status_code=201)
async def criar_destinatario(
    corpo: DestinatarioEntradaIn,
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa), session: AsyncSession = Depends(get_db),
) -> DestinatarioEntradaOut:
    email = corpo.email.strip().lower()
    ja_existe = (await session.execute(select(DestinatarioEntrada.id).where(
        DestinatarioEntrada.empresa_id == contexto.empresa_id, func.lower(DestinatarioEntrada.email) == email,
    ))).first()
    if ja_existe:
        raise HTTPException(status_code=422, detail="Este e-mail já está na lista de destinatários.")
    d = DestinatarioEntrada(
        empresa_id=contexto.empresa_id, email=email, token_confirmacao=secrets.token_urlsafe(32))
    session.add(d)
    await session.commit()
    link = f"{get_settings().app_base_url}/confirmar-destinatario?token={d.token_confirmacao}"
    try:
        await enviar_confirmacao_destinatario(email, link)
    except Exception as exc:
        # O cadastro fica; o admin remove e cadastra de novo se o e-mail nao chegou.
        raise HTTPException(
            status_code=502, detail="Destinatário salvo, mas o e-mail de confirmação não pôde ser enviado. "
            "Remova e cadastre de novo para reenviar.") from exc
    return _saida(d)


@router.delete("/destinatarios/{destinatario_id}", status_code=204)
async def remover_destinatario(
    destinatario_id: uuid.UUID,
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa), session: AsyncSession = Depends(get_db),
) -> Response:
    d = await session.get(DestinatarioEntrada, destinatario_id)
    if d is None or d.empresa_id != contexto.empresa_id:
        raise HTTPException(status_code=404, detail="Destinatário não encontrado.")
    empresa = await session.get(Empresa, contexto.empresa_id)
    if empresa.entrada_ativa and d.confirmado_em is not None:
        restantes = (await session.execute(select(func.count()).select_from(DestinatarioEntrada).where(
            DestinatarioEntrada.empresa_id == contexto.empresa_id, DestinatarioEntrada.id != d.id,
            DestinatarioEntrada.confirmado_em.is_not(None),
        ))).scalar_one()
        if restantes == 0:
            raise HTTPException(
                status_code=422,
                detail="Com os documentos de entrada ativos é preciso manter ao menos um destinatário confirmado. "
                "Desative antes ou confirme outro e-mail.")
    await session.delete(d)
    await session.commit()
    return Response(status_code=204)


@router.post("/destinatarios/confirmar")
async def confirmar_destinatario(corpo: ConfirmarDestinatarioIn, session: AsyncSession = Depends(get_db)) -> dict:
    """Publica de proposito: quem confirma e o dono do e-mail, sem login no sistema."""
    d = (await session.execute(
        select(DestinatarioEntrada).where(DestinatarioEntrada.token_confirmacao == corpo.token))).scalar_one_or_none()
    if d is None:
        raise HTTPException(status_code=404, detail="Link de confirmação inválido ou já removido.")
    if d.confirmado_em is None:
        d.confirmado_em = datetime.now(timezone.utc)
        await session.commit()
    return {"confirmado": True}
