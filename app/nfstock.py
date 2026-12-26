"""Fila de envio das notas autorizadas ao NFstock (Alterdata).

Roda no worker, uma nota por vez, em duas fases independentes:
  1. envio: sobe o XML e guarda o id do arquivo (nfstock_status = "enviado");
  2. confirmacao: consulta o processamento ("confirmado" ou "erro").
Falha de rede/HTTP agenda nova tentativa com backoff ate o limite; erro de
processamento do NFstock (XML recusado) nao repete -- reenviar o mesmo XML
daria o mesmo resultado, entao fica "erro" ate alguem pedir o reenvio."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from cryptography.fernet import InvalidToken
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.nfstock_client import NfstockClient, NfstockError
from app.config import Settings, get_settings
from app.crypto import decifrar
from app.models import Emissao, EmissaoNfe, Empresa, StatusEmissao

logger = logging.getLogger(__name__)

MAX_TENTATIVAS = 6
_BACKOFF = [timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=30), timedelta(hours=2), timedelta(hours=6)]
_INTERVALO_CONSULTA = timedelta(seconds=30)

_XML = {Emissao: "xml_nfse", EmissaoNfe: "xml_nfe"}
_CRIACAO = {Emissao: "criada_em", EmissaoNfe: "criado_em"}


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _falhar(nota, motivo: str) -> None:
    """Falha transitoria: nova tentativa com backoff, ou desiste no limite."""
    nota.nfstock_tentativas += 1
    nota.nfstock_erro = motivo[:2000]
    if nota.nfstock_tentativas >= MAX_TENTATIVAS:
        nota.nfstock_status = "erro"
        nota.nfstock_proxima_tentativa_em = None
    else:
        nota.nfstock_proxima_tentativa_em = _agora() + _BACKOFF[min(nota.nfstock_tentativas - 1, len(_BACKOFF) - 1)]


def _token(empresa: Empresa, settings: Settings) -> str | None:
    try:
        return decifrar(empresa.nfstock_token_cifrado, settings.fernet_key)
    except InvalidToken:
        return None


def _vencida(modelo):
    return or_(modelo.nfstock_proxima_tentativa_em.is_(None), modelo.nfstock_proxima_tentativa_em <= _agora())


async def _proxima(session: AsyncSession, modelo, *, enviar: bool):
    xml = getattr(modelo, _XML[modelo])
    condicoes = [
        modelo.status == StatusEmissao.autorizada,
        Empresa.nfstock_token_cifrado.is_not(None),
        _vencida(modelo),
    ]
    if enviar:
        condicoes += [
            xml.is_not(None), modelo.nfstock_status.is_(None),
            getattr(modelo, _CRIACAO[modelo]) >= Empresa.nfstock_ativo_desde,
        ]
    else:
        condicoes.append(modelo.nfstock_status == "enviado")
    stmt = (
        select(modelo, Empresa)
        .join(Empresa, Empresa.id == modelo.empresa_id)
        .where(and_(*condicoes))
        .order_by(getattr(modelo, _CRIACAO[modelo]))
        .limit(1)
        .with_for_update(skip_locked=True, of=modelo)
    )
    return (await session.execute(stmt)).first()


async def processar_um_envio_nfstock(
    session: AsyncSession, modelo, settings: Settings | None = None, base_url: str | None = None, transport=None,
) -> bool:
    """Envia uma nota autorizada ainda nao enviada. True se mexeu em alguma."""
    settings = settings or get_settings()
    achado = await _proxima(session, modelo, enviar=True)
    if achado is None:
        return False
    nota, empresa = achado
    token = _token(empresa, settings)
    if token is None:
        nota.nfstock_status = "erro"
        nota.nfstock_erro = "token do NFstock cifrado com outra FERNET_KEY (cadastre o token de novo)"
        await session.commit()
        return True
    kwargs = {"transport": transport, **({"base_url": base_url} if base_url else {})}
    cliente = NfstockClient(token, **kwargs)
    try:
        nota.nfstock_arquivo_id = await cliente.enviar_xml(bytes(getattr(nota, _XML[modelo])))
        nota.nfstock_status = "enviado"
        nota.nfstock_erro = None
        nota.nfstock_tentativas = 0
        nota.nfstock_proxima_tentativa_em = _agora() + _INTERVALO_CONSULTA
    except NfstockError as exc:
        logger.warning("envio ao NFstock da nota %s falhou: %s %s", nota.id, exc, exc.body or "")
        _falhar(nota, f"{exc} {exc.body or ''}".strip())
    finally:
        await cliente.close()
    await session.commit()
    return True


async def processar_uma_confirmacao_nfstock(
    session: AsyncSession, modelo, settings: Settings | None = None, base_url: str | None = None, transport=None,
) -> bool:
    """Consulta o processamento de uma nota ja enviada. True se mexeu em alguma."""
    settings = settings or get_settings()
    achado = await _proxima(session, modelo, enviar=False)
    if achado is None:
        return False
    nota, empresa = achado
    token = _token(empresa, settings)
    if token is None:
        nota.nfstock_status = "erro"
        nota.nfstock_erro = "token do NFstock cifrado com outra FERNET_KEY (cadastre o token de novo)"
        await session.commit()
        return True
    kwargs = {"transport": transport, **({"base_url": base_url} if base_url else {})}
    cliente = NfstockClient(token, **kwargs)
    try:
        resposta = await cliente.consultar(nota.nfstock_arquivo_id)
        situacao = (resposta.get("status") or "").strip()
        if situacao == "Uploaded":
            nota.nfstock_status = "confirmado"
            nota.nfstock_erro = None
            nota.nfstock_proxima_tentativa_em = None
        elif situacao == "Com Erro":
            nota.nfstock_status = "erro"
            nota.nfstock_erro = (resposta.get("log") or "NFstock recusou o arquivo").strip()[:2000]
            nota.nfstock_proxima_tentativa_em = None
        else:
            _falhar(nota, f"NFstock ainda sem resultado (status '{situacao}')")
    except NfstockError as exc:
        logger.warning("consulta ao NFstock da nota %s falhou: %s %s", nota.id, exc, exc.body or "")
        _falhar(nota, f"{exc} {exc.body or ''}".strip())
    finally:
        await cliente.close()
    await session.commit()
    return True


async def processar_envio_e_confirmacao_nfstock(session: AsyncSession) -> bool:
    """Um passo da fila para NFS-e e NF-e/NFC-e (usado pelo loop do worker)."""
    mexeu = False
    for modelo in (EmissaoNfe, Emissao):
        mexeu |= await processar_um_envio_nfstock(session, modelo)
        mexeu |= await processar_uma_confirmacao_nfstock(session, modelo)
    return mexeu
