"""Guarda temporaria dos XMLs de entrada: envio por e-mail depois de X dias (e exclusao Y
dias depois do envio, em `excluir_vencidos`).

O sistema e deposito temporario, nao o guardiao legal (5 anos): quem recebe o e-mail
guarda. Por isso o XML so e apagado depois de enviado, e so se o envio de fato foi aceito
pelo servidor de e-mail para TODOS os destinatarios confirmados."""
import io
import logging
import zipfile
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, func, literal, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.email import enviar_zip_entrada
from app.models import DestinatarioEntrada, DocumentoEntrada, Empresa

logger = logging.getLogger(__name__)

LIMITE_ANEXO = 15 * 1024 * 1024
LOTE_MAXIMO = 500
MAX_TENTATIVAS = 6  # depois disso so o botao Reenviar tenta de novo
INTERVALO_ENVIO = timedelta(hours=23)  # no maximo um envio por dia por empresa
BACKOFF = [timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=30), timedelta(hours=2), timedelta(hours=6)]


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _confirmado_da(empresa_id):
    return select(DestinatarioEntrada.id).where(
        DestinatarioEntrada.empresa_id == empresa_id, DestinatarioEntrada.confirmado_em.is_not(None)
    ).exists()


def _elegiveis(agora: datetime):
    """Documento pronto para envio, fora o prazo X (que varia por empresa)."""
    return and_(
        DocumentoEntrada.situacao_xml == "completo", DocumentoEntrada.xml.is_not(None),
        DocumentoEntrada.enviado_em.is_(None), DocumentoEntrada.excluido_em.is_(None),
        or_(DocumentoEntrada.envio_proxima_em.is_(None), DocumentoEntrada.envio_proxima_em <= agora),
        DocumentoEntrada.envio_tentativas < MAX_TENTATIVAS,
    )


def _enviou_hoje(empresa_id, agora: datetime):
    # Alias: sem ele a subconsulta se correlaciona com o DocumentoEntrada da consulta externa.
    outro = aliased(DocumentoEntrada)
    return select(outro.id).where(outro.empresa_id == empresa_id, outro.enviado_em > agora - INTERVALO_ENVIO).exists()


def _grupos(docs: list[DocumentoEntrada]) -> list[list[DocumentoEntrada]]:
    grupos, atual, tamanho = [], [], 0
    for d in docs:
        if atual and tamanho + len(d.xml) > LIMITE_ANEXO:
            grupos.append(atual)
            atual, tamanho = [], 0
        atual.append(d)
        tamanho += len(d.xml)
    if atual:
        grupos.append(atual)
    return grupos


def _zip(docs: list[DocumentoEntrada]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for d in docs:
            z.writestr(f"{d.tipo}-{d.chave_acesso}.xml", bytes(d.xml))
    return buffer.getvalue()


async def enviar_vencidos_da_empresa(
    session: AsyncSession, empresa: Empresa, agora: datetime | None = None,
) -> bool:
    """Envia os XMLs da empresa cujo prazo X venceu. True se tentou enviar algo."""
    agora = agora or _agora()
    if not empresa.entrada_ativa:
        return False
    if (await session.execute(select(literal(1)).where(_enviou_hoje(empresa.id, agora)))).first():
        return False
    emails = list((await session.execute(
        select(DestinatarioEntrada.email).where(
            DestinatarioEntrada.empresa_id == empresa.id, DestinatarioEntrada.confirmado_em.is_not(None)
        ).order_by(DestinatarioEntrada.criado_em)
    )).scalars())
    if not emails:
        return False
    docs = list((await session.execute(
        select(DocumentoEntrada).where(
            DocumentoEntrada.empresa_id == empresa.id, _elegiveis(agora),
            DocumentoEntrada.recebido_em <= agora - timedelta(days=empresa.entrada_dias_guarda),
        ).order_by(DocumentoEntrada.recebido_em).limit(LOTE_MAXIMO)
        .with_for_update(skip_locked=True).execution_options(populate_existing=True)
    )).scalars())
    if not docs:
        await session.commit()
        return False

    razao = empresa.razao_social or empresa.cnpj
    dias_y = empresa.entrada_dias_pos_envio
    for numero, grupo in enumerate(_grupos(docs), start=1):
        try:
            await enviar_zip_entrada(
                emails,
                f"XMLs de notas de entrada - {razao}",
                f"Seguem em anexo {len(grupo)} XML(s) de NF-e/CT-e recebidos por {razao}.\n\n"
                "ATENÇÃO: o sistema guarda estes arquivos só temporariamente e os apagará "
                f"{dias_y} dia(s) após este envio. Guarde-os: a guarda legal é de 5 anos e é sua.",
                f"entrada-{agora:%Y-%m-%d}-{numero}.zip",
                _zip(grupo),
            )
        except Exception as exc:
            logger.warning("envio de XMLs de entrada da empresa %s falhou", empresa.id, exc_info=True)
            for d in grupo:
                espera = BACKOFF[min(d.envio_tentativas, len(BACKOFF) - 1)]
                d.envio_tentativas += 1
                d.envio_erro = f"Não foi possível enviar por e-mail: {exc}"[:1000]
                d.envio_proxima_em = agora + espera
            await session.commit()
            return True
        for d in grupo:
            d.enviado_em = agora
            d.excluir_em = agora + timedelta(days=dias_y)
            d.envio_erro = None
            d.envio_proxima_em = None
        await session.commit()
    return True


async def processar_envio_entrada(session: AsyncSession) -> bool:
    """Uma empresa com XML vencido e destinatario confirmado por chamada. False se nenhuma."""
    agora = _agora()
    empresa_id = (await session.execute(
        select(DocumentoEntrada.empresa_id)
        .join(Empresa, Empresa.id == DocumentoEntrada.empresa_id)
        .where(
            Empresa.entrada_ativa.is_(True), _elegiveis(agora), _confirmado_da(Empresa.id), ~_enviou_hoje(Empresa.id, agora),
            DocumentoEntrada.recebido_em <= agora - func.make_interval(0, 0, 0, Empresa.entrada_dias_guarda),
        ).limit(1)
    )).scalar_one_or_none()
    if empresa_id is None:
        await session.commit()
        return False
    empresa = await session.get(Empresa, empresa_id, populate_existing=True)
    return await enviar_vencidos_da_empresa(session, empresa, agora)


async def excluir_vencidos(session: AsyncSession, agora: datetime | None = None) -> bool:
    """Apaga o XML dos documentos ja enviados cujo `excluir_em` chegou. A linha fica, como
    historico. Exige `enviado_em`: nunca apaga o que nao saiu por e-mail."""
    agora = agora or _agora()
    resultado = await session.execute(
        update(DocumentoEntrada)
        .where(
            DocumentoEntrada.enviado_em.is_not(None), DocumentoEntrada.excluir_em <= agora,
            DocumentoEntrada.xml.is_not(None),
            # Empresa desativada ou sem destinatario confirmado: nada e apagado (o admin pode ter
            # percebido que os e-mails foram para o lugar errado).
            DocumentoEntrada.empresa_id.in_(
                select(Empresa.id).where(Empresa.entrada_ativa.is_(True), _confirmado_da(Empresa.id))
            ),
        )
        .values(xml=None, excluido_em=agora)
        .execution_options(synchronize_session=False)
    )
    await session.commit()
    return resultado.rowcount > 0
