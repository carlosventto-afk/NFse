"""Coleta das NFS-e emitidas e tomadas no Ambiente de Dados Nacional.

Roda ao lado das filas de emissao (ver loop_worker), nunca dentro delas: o ADN
lento ou fora do ar nao pode atrasar nota. So le do governo e so grava nas
tabelas do monitor."""
import asyncio
import base64
import gzip
import logging
from datetime import datetime, timedelta, timezone

from cryptography.fernet import InvalidToken
from lxml import etree
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings, get_settings
from app.crypto import decifrar
from app.leitura_nfse import ler_nota
from app.models import Empresa, EventoNotaNacional, MonitorNfse, NotaNacional
from nfse_core import SefinError
from nfse_core.adn import AdnClient, AdnRejeicao

logger = logging.getLogger(__name__)

INTERVALO = timedelta(hours=1)
ESPERA_FALHA_REDE = timedelta(minutes=15)
ESPERA_RECUSA = timedelta(hours=6)
# Reserva da linha durante a consulta: se o processo morrer no meio, outra
# tentativa a retoma depois disso, sem perder documento (o NSU nao avancou).
RESERVA = timedelta(minutes=10)
PAUSA_ENTRE_LOTES = 2.0

_SITUACAO_DO_EVENTO = {
    "CANCELAMENTO": "cancelada",
    "CANCELAMENTO_DEFERIDO_ANALISE_FISCAL": "cancelada",
    "CANCELAMENTO_POR_OFICIO": "cancelada",
    "CANCELAMENTO_POR_SUBSTITUICAO": "substituida",
}


def _agora() -> datetime:
    return datetime.now(timezone.utc)


async def _reservar(session: AsyncSession) -> tuple[MonitorNfse, Empresa] | None:
    """Pega a empresa com consulta vencida ha mais tempo e a reserva."""
    sem_monitor = select(Empresa.id, Empresa.cnpj).where(
        ~select(MonitorNfse.empresa_id).where(MonitorNfse.empresa_id == Empresa.id).exists()
    )
    for empresa_id, cnpj in (await session.execute(sem_monitor)).all():
        await session.execute(
            insert(MonitorNfse).values(empresa_id=empresa_id, cnpj=cnpj).on_conflict_do_nothing()
        )
    monitor = (await session.execute(
        select(MonitorNfse)
        .where(MonitorNfse.proxima_consulta_em <= _agora())
        .order_by(MonitorNfse.proxima_consulta_em)
        .limit(1)
        .with_for_update(skip_locked=True)
        .execution_options(populate_existing=True)
    )).scalar_one_or_none()
    if monitor is None:
        await session.commit()
        return None
    empresa = await session.get(Empresa, monitor.empresa_id, populate_existing=True)
    if monitor.cnpj != empresa.cnpj:
        # O NSU e contado por CNPJ: com outro CNPJ a posicao antiga nao vale.
        monitor.cnpj, monitor.ultimo_nsu = empresa.cnpj, 0
    if not monitor.em_carga:
        monitor.novas = 0
    monitor.em_carga = True
    monitor.proxima_consulta_em = _agora() + RESERVA
    await session.commit()
    return monitor, empresa


async def _encerrar_com_erro(session: AsyncSession, monitor: MonitorNfse, motivo: str, espera: timedelta) -> None:
    monitor.ultimo_erro = motivo
    monitor.em_carga = False
    monitor.ultima_consulta_em = _agora()
    monitor.proxima_consulta_em = _agora() + espera
    await session.commit()


async def _buscar_lote(monitor: MonitorNfse, empresa: Empresa, settings: Settings) -> list[dict]:
    pfx = decifrar(empresa.certificado_pfx_cifrado, settings.fernet_key)
    senha = (
        decifrar(empresa.certificado_senha_cifrada, settings.fernet_key)
        if empresa.certificado_senha_cifrada else None
    )
    # Sempre producao: nota tomada de verdade so existe la, e e so leitura.
    cliente = AdnClient("producao", pfx, senha)
    try:
        return await cliente.distribuir(monitor.ultimo_nsu, monitor.cnpj)
    finally:
        await cliente.close()


def _descompactar(arquivo: str) -> bytes | None:
    try:
        return gzip.decompress(base64.b64decode(arquivo))
    except (ValueError, OSError, EOFError):
        return None


def _chave_do_evento(xml: bytes | None, padrao: str) -> str:
    """A nota a que o evento se refere (chNFSe), ou a chave do proprio item."""
    try:
        achados = etree.fromstring(xml or b"", etree.XMLParser(resolve_entities=False, no_network=True)).xpath(
            "//*[local-name()='chNFSe']")
    except (etree.XMLSyntaxError, ValueError):
        achados = []
    return ((achados[0].text or "").strip() if achados else "") or padrao


async def _nota(session: AsyncSession, monitor: MonitorNfse, chave: str) -> NotaNacional | None:
    return (await session.execute(select(NotaNacional).where(
        NotaNacional.empresa_id == monitor.empresa_id, NotaNacional.cnpj == monitor.cnpj,
        NotaNacional.chave_acesso == chave,
    ))).scalar_one_or_none()


async def _gravar_evento(session: AsyncSession, monitor: MonitorNfse, item: dict, xml: bytes | None) -> None:
    chave = _chave_do_evento(xml, item.get("ChaveAcesso") or "")[:50]
    tipo = item.get("TipoEvento") or "DESCONHECIDO"
    await session.execute(insert(EventoNotaNacional).values(
        empresa_id=monitor.empresa_id, cnpj=monitor.cnpj, chave_acesso=chave, nsu=item["NSU"], tipo=tipo[:60],
        xml=xml if xml is not None else (item.get("ArquivoXml") or "").encode(),
    ).on_conflict_do_nothing())
    nota = await _nota(session, monitor, chave)
    if nota is not None and tipo in _SITUACAO_DO_EVENTO:
        nota.situacao = _SITUACAO_DO_EVENTO[tipo]


async def _gravar_nota(session: AsyncSession, monitor: MonitorNfse, item: dict, xml: bytes | None) -> bool:
    """Grava a nota se ainda nao existir. Devolve True quando e nova."""
    chave = (item.get("ChaveAcesso") or f"NSU{item['NSU']}")[:50]
    if await _nota(session, monitor, chave) is not None:
        return False
    # O evento pode ter chegado antes da nota.
    tipos = (await session.execute(
        select(EventoNotaNacional.tipo).where(
            EventoNotaNacional.empresa_id == monitor.empresa_id, EventoNotaNacional.cnpj == monitor.cnpj,
            EventoNotaNacional.chave_acesso == chave,
        ).order_by(EventoNotaNacional.nsu)
    )).scalars()
    situacao = "autorizada"
    for tipo in tipos:
        situacao = _SITUACAO_DO_EVENTO.get(tipo, situacao)

    base = dict(
        empresa_id=monitor.empresa_id, cnpj=monitor.cnpj, chave_acesso=chave, nsu=item["NSU"], situacao=situacao,
        xml=xml if xml is not None else (item.get("ArquivoXml") or "").encode(),
    )
    try:
        lida = ler_nota(xml or b"", monitor.cnpj)
        async with session.begin_nested():
            session.add(NotaNacional(**base, **vars(lida)))
    except Exception:
        # Um documento fora do esperado (leiaute novo, campo maior que a
        # coluna) nao pode travar a leitura dos seguintes nem sumir: fica
        # guardado e e contado na tela.
        logger.warning("monitor NFS-e: documento NSU %s (%s) ilegivel", item["NSU"], chave, exc_info=True)
        session.add(NotaNacional(**base, papel="ilegivel"))
    await session.flush()
    return True


async def consultar_uma_empresa(session: AsyncSession, settings: Settings | None = None) -> bool:
    """Busca um lote da empresa com consulta vencida. False se nao ha nenhuma."""
    settings = settings or get_settings()
    reserva = await _reservar(session)
    if reserva is None:
        return False
    monitor, empresa = reserva

    if empresa.certificado_valido_ate < _agora():
        await _encerrar_com_erro(
            session, monitor, "Certificado digital vencido. Envie o novo em Configurações.", ESPERA_RECUSA)
        return True
    try:
        itens = await _buscar_lote(monitor, empresa, settings)
    except AdnRejeicao as exc:
        motivo = (
            "O certificado cadastrado não é desta empresa: o governo exige um certificado do mesmo CNPJ "
            f"(ou procuração). Confira em Configurações. {exc}"
            if exc.codigo in ("E2243", "E2245") else f"O governo recusou a consulta: {exc}"
        )
        await _encerrar_com_erro(session, monitor, motivo, ESPERA_RECUSA)
        return True
    except SefinError as exc:
        await _encerrar_com_erro(session, monitor, f"Não foi possível consultar o governo: {exc}", ESPERA_FALHA_REDE)
        return True
    except (InvalidToken, ValueError) as exc:
        await _encerrar_com_erro(
            session, monitor,
            f"Não foi possível usar o certificado digital. Reenvie-o em Configurações. {exc}".strip(), ESPERA_RECUSA)
        return True

    anterior = monitor.ultimo_nsu
    itens = sorted((i for i in itens if (i.get("NSU") or 0) > anterior), key=lambda i: i["NSU"])
    for item in itens:
        xml = _descompactar(item.get("ArquivoXml") or "")
        if item.get("TipoDocumento") == "NFSE":
            monitor.novas += int(await _gravar_nota(session, monitor, item, xml))
        elif item.get("TipoDocumento") == "EVENTO":
            await _gravar_evento(session, monitor, item, xml)
        monitor.ultimo_nsu = item["NSU"]
    # NSU e documentos no mesmo commit: queda no meio refaz o lote inteiro.
    monitor.em_carga = bool(itens)
    monitor.ultimo_erro = None
    monitor.ultima_consulta_em = _agora()
    monitor.proxima_consulta_em = _agora() if itens else _agora() + INTERVALO
    await session.commit()
    return True


async def loop_monitor(session_factory: async_sessionmaker, intervalo_segundos: float = 15.0) -> None:
    while True:
        consultou = False
        try:
            async with session_factory() as session:
                consultou = await consultar_uma_empresa(session)
        except Exception:
            logger.exception("falha no monitor de NFS-e; o loop continua")
        await asyncio.sleep(min(PAUSA_ENTRE_LOTES, intervalo_segundos) if consultou else intervalo_segundos)
