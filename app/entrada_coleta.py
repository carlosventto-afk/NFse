"""Coleta de NF-e e CT-e recebidos (Distribuicao DF-e, SEFAZ Ambiente Nacional).

Mesmo desenho do monitor de NFS-e: um cursor de NSU por empresa e tipo, reservado com
FOR UPDATE SKIP LOCKED, erro gravado na propria linha. Roda ao lado das filas de emissao,
nunca dentro delas. So le da SEFAZ e so grava nas tabelas de entrada."""
import logging
from datetime import datetime, timedelta, timezone

from cryptography.fernet import InvalidToken
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.crypto import decifrar
from app.leitura_entrada import ler_documento, ler_evento
from app.models import DistribuicaoDfe, DocumentoEntrada, Empresa
from nfe_core.client import SefazTransporteError
from nfe_core.distribuicao import DistribuicaoClient, DocumentoDistribuido

logger = logging.getLogger(__name__)

TIPOS = ("nfe", "cte")
# Mesmo valor de INTERVALO em app/monitor_nfse.py. Vale para "sem novidade" (137) e
# para consumo indevido (656): insistir antes disso so prolonga o bloqueio.
INTERVALO = timedelta(hours=1)
ESPERA_FALHA_REDE = timedelta(minutes=15)
ESPERA_RECUSA = timedelta(hours=6)
# Reserva durante a consulta: se o processo morrer no meio, outra tentativa retoma
# depois disso, sem perder documento (o NSU nao avancou).
RESERVA = timedelta(minutes=10)
_CANCELAMENTO = "110111"


def _agora() -> datetime:
    return datetime.now(timezone.utc)


async def _reservar(session: AsyncSession) -> tuple[DistribuicaoDfe, Empresa] | None:
    for tipo in TIPOS:
        sem_cursor = select(Empresa.id, Empresa.cnpj).where(
            Empresa.entrada_ativa.is_(True),
            ~select(DistribuicaoDfe.id).where(
                DistribuicaoDfe.empresa_id == Empresa.id, DistribuicaoDfe.tipo == tipo
            ).exists(),
        )
        for empresa_id, cnpj in (await session.execute(sem_cursor)).all():
            await session.execute(insert(DistribuicaoDfe).values(
                empresa_id=empresa_id, tipo=tipo, cnpj=cnpj,
            ).on_conflict_do_nothing())
    cursor = (await session.execute(
        select(DistribuicaoDfe)
        .join(Empresa, Empresa.id == DistribuicaoDfe.empresa_id)
        .where(Empresa.entrada_ativa.is_(True), DistribuicaoDfe.proxima_consulta_em <= _agora())
        .order_by(DistribuicaoDfe.proxima_consulta_em)
        .limit(1)
        .with_for_update(skip_locked=True, of=DistribuicaoDfe)
        .execution_options(populate_existing=True)
    )).scalar_one_or_none()
    if cursor is None:
        await session.commit()
        return None
    empresa = await session.get(Empresa, cursor.empresa_id, populate_existing=True)
    if cursor.cnpj != empresa.cnpj:
        # O NSU e contado por CNPJ: com outro CNPJ a posicao antiga nao vale.
        cursor.cnpj, cursor.ultimo_nsu, cursor.max_nsu = empresa.cnpj, 0, 0
    cursor.em_carga = True
    cursor.proxima_consulta_em = _agora() + RESERVA
    await session.commit()
    return cursor, empresa


async def _encerrar(
    session: AsyncSession, cursor: DistribuicaoDfe, erro: str | None, espera: timedelta,
) -> None:
    cursor.ultimo_erro = erro
    cursor.em_carga = False
    cursor.ultima_consulta_em = _agora()
    cursor.proxima_consulta_em = _agora() + espera
    await session.commit()


async def _existente(session: AsyncSession, empresa_id, tipo: str, chave: str) -> DocumentoEntrada | None:
    return (await session.execute(select(DocumentoEntrada).where(
        DocumentoEntrada.empresa_id == empresa_id, DocumentoEntrada.tipo == tipo,
        DocumentoEntrada.chave_acesso == chave,
    ))).scalar_one_or_none()


async def _gravar_documento(session: AsyncSession, empresa_id, item: DocumentoDistribuido) -> None:
    dados = ler_documento(item.schema, item.xml)
    atual = await _existente(session, empresa_id, dados.tipo, dados.chave)
    if atual is None:
        session.add(DocumentoEntrada(
            empresa_id=empresa_id, tipo=dados.tipo, chave_acesso=dados.chave, nsu=item.nsu,
            emitente_cnpj=dados.emitente_cnpj, emitente_nome=(dados.emitente_nome or None) and dados.emitente_nome[:300],
            valor=dados.valor, emitida_em=dados.emitida_em, cancelada=dados.cancelada,
            situacao_xml="completo" if dados.completo else "resumo",
            xml=item.xml if dados.completo else None, recebido_em=_agora(),
        ))
    else:
        atual.cancelada = atual.cancelada or dados.cancelada
        if dados.completo and atual.situacao_xml != "completo":
            # O XML completo chegou depois do resumo: o prazo de guarda conta daqui.
            atual.situacao_xml, atual.xml, atual.nsu = "completo", item.xml, item.nsu
            atual.emitente_cnpj, atual.valor = dados.emitente_cnpj or atual.emitente_cnpj, dados.valor or atual.valor
            atual.emitente_nome = dados.emitente_nome or atual.emitente_nome
            atual.emitida_em = dados.emitida_em or atual.emitida_em
            atual.recebido_em = _agora()
    await session.flush()


async def _gravar_evento(session: AsyncSession, empresa_id, item: DocumentoDistribuido) -> None:
    chave, tipo_evento = ler_evento(item.schema, item.xml)
    if tipo_evento != _CANCELAMENTO:
        return
    tipo = "cte" if item.schema.endswith("CTE") or item.schema.endswith("CTe") else "nfe"
    atual = await _existente(session, empresa_id, tipo, chave)
    if atual is not None:
        atual.cancelada = True
    await session.flush()


async def _guardar_ilegivel(session: AsyncSession, empresa_id, tipo: str, item: DocumentoDistribuido) -> None:
    """Documento fora do esperado nao trava os seguintes nem some: fica guardado (e segue a
    mesma rota de envio) com a chave sintetica NSU<n>."""
    chave = f"NSU{item.nsu}"
    if await _existente(session, empresa_id, tipo, chave) is None:
        session.add(DocumentoEntrada(
            empresa_id=empresa_id, tipo=tipo, chave_acesso=chave, nsu=item.nsu, situacao_xml="completo",
            xml=item.xml, recebido_em=_agora(),
        ))
        await session.flush()


async def _processar(session: AsyncSession, cursor: DistribuicaoDfe, item: DocumentoDistribuido) -> None:
    try:
        async with session.begin_nested():
            if ler_evento(item.schema, item.xml) is not None:
                await _gravar_evento(session, cursor.empresa_id, item)
            else:
                await _gravar_documento(session, cursor.empresa_id, item)
    except Exception:
        logger.warning("entrada %s: documento NSU %s (%s) ilegivel", cursor.tipo, item.nsu, item.schema, exc_info=True)
        if item.schema.startswith("procEvento") or item.schema == "resEvento":
            return
        async with session.begin_nested():
            await _guardar_ilegivel(session, cursor.empresa_id, cursor.tipo, item)


async def consultar_um_cursor(
    session: AsyncSession, settings: Settings | None = None, transport=None,
) -> bool:
    """Busca um lote do cursor vencido ha mais tempo. False se nao ha nenhum."""
    settings = settings or get_settings()
    reserva = await _reservar(session)
    if reserva is None:
        return False
    cursor, empresa = reserva

    if empresa.certificado_valido_ate < _agora():
        await _encerrar(session, cursor, "Certificado digital vencido. Envie o novo em Configurações.", ESPERA_RECUSA)
        return True
    try:
        pfx = decifrar(empresa.certificado_pfx_cifrado, settings.fernet_key)
        senha = (
            decifrar(empresa.certificado_senha_cifrada, settings.fernet_key)
            if empresa.certificado_senha_cifrada else None
        )
        # Sempre producao: documento de verdade so existe la, e a coleta e so leitura.
        cliente = DistribuicaoClient(cursor.tipo, pfx, senha, transport=transport)
        resposta = await cliente.distribuir(cursor.cnpj, empresa.municipio_ibge[:2], cursor.ultimo_nsu)
    except SefazTransporteError as exc:
        await _encerrar(session, cursor, f"Não foi possível consultar a SEFAZ: {exc}", ESPERA_FALHA_REDE)
        return True
    except (InvalidToken, ValueError) as exc:
        await _encerrar(
            session, cursor,
            f"Não foi possível usar o certificado digital. Reenvie-o em Configurações. {exc}".strip(), ESPERA_RECUSA)
        return True

    if resposta.c_stat == "656":
        await _encerrar(
            session, cursor, f"656: consumo indevido da SEFAZ; nova tentativa em 1 hora. {resposta.x_motivo}", INTERVALO)
        return True
    if resposta.c_stat == "137":
        cursor.ultimo_nsu = max(cursor.ultimo_nsu, resposta.ult_nsu)
        cursor.max_nsu = resposta.max_nsu
        await _encerrar(session, cursor, None, INTERVALO)
        return True
    if resposta.c_stat != "138":
        await _encerrar(
            session, cursor, f"A SEFAZ recusou a consulta ({resposta.c_stat}): {resposta.x_motivo}", ESPERA_RECUSA)
        return True

    anterior = cursor.ultimo_nsu
    novos = sorted((d for d in resposta.documentos if d.nsu > anterior), key=lambda d: d.nsu)
    for item in novos:
        await _processar(session, cursor, item)
    # NSU e documentos no mesmo commit: queda no meio refaz o lote inteiro.
    cursor.ultimo_nsu = max([anterior, resposta.ult_nsu] + [d.nsu for d in novos])
    cursor.max_nsu = resposta.max_nsu
    # Sem avanco nao ha laco: espera a proxima hora em vez de repetir a mesma consulta.
    mais = cursor.ultimo_nsu > anterior and cursor.ultimo_nsu < resposta.max_nsu
    cursor.em_carga = mais
    cursor.ultimo_erro = None
    cursor.ultima_consulta_em = _agora()
    cursor.proxima_consulta_em = _agora() if mais else _agora() + INTERVALO
    await session.commit()
    return True
