"""Documentos de entrada (NF-e/CT-e recebidos): configuracao, destinatarios dos XMLs e acompanhamento."""
import secrets
import uuid
from datetime import datetime, timezone

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db
from app.email import enviar_confirmacao_destinatario
from app.models import DestinatarioEntrada, DistribuicaoDfe, DocumentoEntrada, Empresa
from app.schemas import (
    ConfirmarDestinatarioIn, DestinatarioEntradaIn, DestinatarioEntradaOut, DocumentoEntradaOut,
    ColetaEntradaOut, DocumentoEntradaPaginaOut, EntradaConfigIn, EntradaConfigOut, EntradaResumoOut,
)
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
        empresa = await session.get(Empresa, contexto.empresa_id)
        await enviar_confirmacao_destinatario(email, link, empresa.razao_social or empresa.cnpj)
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


@router.get("/config", response_model=EntradaConfigOut)
async def obter_config(
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa), session: AsyncSession = Depends(get_db),
) -> EntradaConfigOut:
    e = await session.get(Empresa, contexto.empresa_id)
    return EntradaConfigOut(ativa=e.entrada_ativa, dias_guarda=e.entrada_dias_guarda, dias_pos_envio=e.entrada_dias_pos_envio)


@router.put("/config", response_model=EntradaConfigOut)
async def salvar_config(
    corpo: EntradaConfigIn,
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa), session: AsyncSession = Depends(get_db),
) -> EntradaConfigOut:
    if corpo.ativa:
        confirmados = (await session.execute(select(func.count()).select_from(DestinatarioEntrada).where(
            DestinatarioEntrada.empresa_id == contexto.empresa_id, DestinatarioEntrada.confirmado_em.is_not(None),
        ))).scalar_one()
        if confirmados == 0:
            raise HTTPException(
                status_code=422,
                detail="Cadastre e confirme ao menos um e-mail destinatário antes de ativar: sem ele os XMLs não têm para onde ir.")
    e = await session.get(Empresa, contexto.empresa_id)
    # Mudar X/Y so vale dali em diante: o excluir_em de quem ja foi enviado nao e recalculado.
    e.entrada_ativa, e.entrada_dias_guarda, e.entrada_dias_pos_envio = corpo.ativa, corpo.dias_guarda, corpo.dias_pos_envio
    await session.commit()
    return EntradaConfigOut(ativa=e.entrada_ativa, dias_guarda=e.entrada_dias_guarda, dias_pos_envio=e.entrada_dias_pos_envio)


@router.get("/resumo", response_model=EntradaResumoOut)
async def resumo(
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa), session: AsyncSession = Depends(get_db),
) -> EntradaResumoOut:
    D = DocumentoEntrada
    contar = lambda *cond: func.count().filter(*cond)  # noqa: E731
    linha = (await session.execute(select(
        func.count(),
        contar(D.situacao_xml == "completo", D.enviado_em.is_(None), D.excluido_em.is_(None), D.envio_erro.is_(None)),
        contar(D.enviado_em.is_not(None), D.excluido_em.is_(None)),
        contar(D.excluido_em.is_not(None)),
        contar(or_(D.envio_erro.is_not(None), D.ciencia_erro.is_not(None))),
        contar(D.situacao_xml == "sem_xml_completo"),
    ).where(D.empresa_id == contexto.empresa_id))).one()
    return EntradaResumoOut(
        coletados=linha[0], aguardando_prazo=linha[1], enviados=linha[2], excluidos=linha[3],
        com_erro=linha[4], sem_xml_completo=linha[5])


_POR_PAGINA = 50


@router.get("", response_model=DocumentoEntradaPaginaOut)
async def listar(
    tipo: Literal["nfe", "cte"] | None = None,
    situacao: Literal["resumo", "completo", "sem_xml_completo", "enviado", "excluido", "com_erro"] | None = None,
    pagina: int = Query(1, ge=1),
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa), session: AsyncSession = Depends(get_db),
) -> DocumentoEntradaPaginaOut:
    D = DocumentoEntrada
    filtros = [D.empresa_id == contexto.empresa_id]
    if tipo:
        filtros.append(D.tipo == tipo)
    if situacao == "enviado":
        filtros += [D.enviado_em.is_not(None), D.excluido_em.is_(None)]
    elif situacao == "excluido":
        filtros.append(D.excluido_em.is_not(None))
    elif situacao == "com_erro":
        filtros.append(or_(D.envio_erro.is_not(None), D.ciencia_erro.is_not(None)))
    elif situacao:
        filtros.append(D.situacao_xml == situacao)
    total = (await session.execute(select(func.count()).select_from(D).where(*filtros))).scalar_one()
    # O XML nunca sai por aqui: so os campos de acompanhamento.
    itens = (await session.execute(
        select(D).where(*filtros).order_by(D.recebido_em.desc(), D.nsu.desc())
        .limit(_POR_PAGINA).offset((pagina - 1) * _POR_PAGINA)
    )).scalars().all()
    return DocumentoEntradaPaginaOut(total=total, pagina=pagina, itens=list(itens))


@router.post("/{documento_id}/reenviar", status_code=204)
async def reenviar(
    documento_id: uuid.UUID,
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa), session: AsyncSession = Depends(get_db),
) -> Response:
    d = await session.get(DocumentoEntrada, documento_id)
    if d is None or d.empresa_id != contexto.empresa_id:
        raise HTTPException(status_code=404, detail="Documento não encontrado.")
    # UPDATE condicionado: se o worker apagar o XML entre a leitura e aqui, nada e alterado e o
    # historico de envio nao se perde.
    resultado = await session.execute(
        update(DocumentoEntrada)
        .where(DocumentoEntrada.id == documento_id, DocumentoEntrada.xml.is_not(None), DocumentoEntrada.excluido_em.is_(None))
        .values(enviado_em=None, excluir_em=None, envio_proxima_em=None, envio_erro=None, envio_tentativas=0)
        .execution_options(synchronize_session=False)
    )
    if resultado.rowcount == 0:
        await session.rollback()
        raise HTTPException(
            status_code=409,
            detail="Este documento não tem XML guardado (ainda não chegou completo ou já foi apagado): não há o que reenviar.")
    await session.commit()
    return Response(status_code=204)


@router.get("/coleta", response_model=list[ColetaEntradaOut])
async def situacao_da_coleta(
    contexto: ContextoAutenticado = Depends(exigir_admin_empresa), session: AsyncSession = Depends(get_db),
) -> list[DistribuicaoDfe]:
    """Ultima consulta e ultimo erro de cada cursor (NF-e e CT-e): sem isso, certificado vencido
    ou recusa da SEFAZ ficam invisiveis."""
    return list((await session.execute(
        select(DistribuicaoDfe).where(DistribuicaoDfe.empresa_id == contexto.empresa_id).order_by(DistribuicaoDfe.tipo)
    )).scalars())
