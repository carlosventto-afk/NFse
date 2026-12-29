"""Fila de envio das notas autorizadas ao NFstock (Alterdata).

Roda no worker, uma nota por vez, em duas fases independentes:
  1. envio: sobe o XML e guarda o id do arquivo (nfstock_status = "enviado");
  2. confirmacao: consulta o processamento ("confirmado" ou "erro").
Falha de rede/HTTP agenda nova tentativa com backoff ate o limite; erro de
processamento do NFstock (XML recusado) nao repete -- reenviar o mesmo XML
daria o mesmo resultado, entao fica "erro" ate alguem pedir o reenvio."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import NamedTuple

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
PAUSA_ENTRE_ENVIOS = 0.5  # segundos

_CRIACAO = {Emissao: "criada_em", EmissaoNfe: "criado_em"}


class Alvo(NamedTuple):
    """Um documento a enviar: a nota autorizada, ou o evento de cancelamento dela
    (NFS-e so no provedor direto/nacional: a Spedy nao devolve o XML do evento)."""

    modelo: type
    prefixo: str  # prefixo das colunas de controle (nfstock_ / nfstock_cancel_)
    xml: str
    status_nota: str


NOTA_NFSE = Alvo(Emissao, "nfstock", "xml_nfse", StatusEmissao.autorizada)
NOTA_NFE = Alvo(EmissaoNfe, "nfstock", "xml_nfe", StatusEmissao.autorizada)
CANCELAMENTO_NFE = Alvo(EmissaoNfe, "nfstock_cancel", "xml_cancelamento", StatusEmissao.cancelada)
CANCELAMENTO_NFSE = Alvo(Emissao, "nfstock_cancel", "xml_cancelamento", StatusEmissao.cancelada)
ALVOS = (NOTA_NFE, NOTA_NFSE, CANCELAMENTO_NFE, CANCELAMENTO_NFSE)


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _falhar(nota, alvo: Alvo, motivo: str) -> None:
    """Falha transitoria: nova tentativa com backoff, ou desiste no limite."""
    p = alvo.prefixo
    tentativas = getattr(nota, f"{p}_tentativas") + 1
    setattr(nota, f"{p}_tentativas", tentativas)
    setattr(nota, f"{p}_erro", motivo[:2000])
    if tentativas >= MAX_TENTATIVAS:
        setattr(nota, f"{p}_status", "erro")
        setattr(nota, f"{p}_proxima_tentativa_em", None)
    else:
        setattr(nota, f"{p}_proxima_tentativa_em", _agora() + _BACKOFF[min(tentativas - 1, len(_BACKOFF) - 1)])


def _token(empresa: Empresa, settings: Settings) -> str | None:
    try:
        return decifrar(empresa.nfstock_token_cifrado, settings.fernet_key)
    except InvalidToken:
        return None


async def _proxima(session: AsyncSession, alvo: Alvo, *, enviar: bool):
    modelo, p = alvo.modelo, alvo.prefixo
    cancelado = modelo.status == StatusEmissao.cancelada
    if p == "nfstock":
        # A nota original tambem vai quando ja foi cancelada (historico), desde que o
        # evento esteja guardado: o NFstock recebe a nota e depois o cancelamento.
        status_ok = or_(
            modelo.status == StatusEmissao.autorizada,
            and_(cancelado, modelo.xml_cancelamento.is_not(None)),
        )
    else:
        status_ok = modelo.status == alvo.status_nota
    status = getattr(modelo, f"{p}_status")
    proxima = getattr(modelo, f"{p}_proxima_tentativa_em")
    condicoes = [
        status_ok,
        Empresa.nfstock_token_cifrado.is_not(None),
        or_(proxima.is_(None), proxima <= _agora()),
    ]
    if enviar:
        condicoes += [
            getattr(modelo, alvo.xml).is_not(None), status.is_(None),
            getattr(modelo, _CRIACAO[modelo]) >= Empresa.nfstock_ativo_desde,
        ]
        if p != "nfstock":
            # O cancelamento so segue depois que a propria nota foi aceita la.
            condicoes.append(modelo.nfstock_status == "confirmado")
    else:
        condicoes.append(status == "enviado")
    stmt = (
        select(modelo, Empresa)
        .join(Empresa, Empresa.id == modelo.empresa_id)
        .where(and_(*condicoes))
        .order_by(getattr(modelo, _CRIACAO[modelo]))
        .limit(1)
        .with_for_update(skip_locked=True, of=modelo)
    )
    return (await session.execute(stmt)).first()


def _cliente(token: str, base_url: str | None, transport) -> NfstockClient:
    return NfstockClient(token, transport=transport, **({"base_url": base_url} if base_url else {}))


async def processar_um_envio_nfstock(
    session: AsyncSession, alvo: Alvo, settings: Settings | None = None, base_url: str | None = None, transport=None,
) -> bool:
    """Envia um documento ainda nao enviado. True se mexeu em algum."""
    settings = settings or get_settings()
    achado = await _proxima(session, alvo, enviar=True)
    if achado is None:
        return False
    nota, empresa = achado
    p = alvo.prefixo
    token = _token(empresa, settings)
    if token is None:
        setattr(nota, f"{p}_status", "erro")
        setattr(nota, f"{p}_erro", "token do NFstock cifrado com outra FERNET_KEY (cadastre o token de novo)")
        await session.commit()
        return True
    cliente = _cliente(token, base_url, transport)
    try:
        setattr(nota, f"{p}_arquivo_id", await cliente.enviar_xml(bytes(getattr(nota, alvo.xml))))
        setattr(nota, f"{p}_status", "enviado")
        setattr(nota, f"{p}_erro", None)
        setattr(nota, f"{p}_tentativas", 0)
        setattr(nota, f"{p}_proxima_tentativa_em", _agora() + _INTERVALO_CONSULTA)
    except NfstockError as exc:
        logger.warning("envio ao NFstock da nota %s (%s) falhou: %s %s", nota.id, p, exc, exc.body or "")
        _falhar(nota, alvo, f"{exc} {exc.body or ''}".strip())
    finally:
        await cliente.close()
    await session.commit()
    return True


async def processar_uma_confirmacao_nfstock(
    session: AsyncSession, alvo: Alvo, settings: Settings | None = None, base_url: str | None = None, transport=None,
) -> bool:
    """Consulta o processamento de um documento ja enviado. True se mexeu em algum."""
    settings = settings or get_settings()
    achado = await _proxima(session, alvo, enviar=False)
    if achado is None:
        return False
    nota, empresa = achado
    p = alvo.prefixo
    token = _token(empresa, settings)
    if token is None:
        setattr(nota, f"{p}_status", "erro")
        setattr(nota, f"{p}_erro", "token do NFstock cifrado com outra FERNET_KEY (cadastre o token de novo)")
        await session.commit()
        return True
    cliente = _cliente(token, base_url, transport)
    try:
        resposta = await cliente.consultar(getattr(nota, f"{p}_arquivo_id"))
        situacao = (resposta.get("status") or "").strip()
        if situacao == "Uploaded":
            setattr(nota, f"{p}_status", "confirmado")
            setattr(nota, f"{p}_erro", None)
            setattr(nota, f"{p}_proxima_tentativa_em", None)
        elif situacao == "Com Erro":
            setattr(nota, f"{p}_status", "erro")
            setattr(nota, f"{p}_erro", (resposta.get("log") or "NFstock recusou o arquivo").strip()[:2000])
            setattr(nota, f"{p}_proxima_tentativa_em", None)
        else:
            _falhar(nota, alvo, f"NFstock ainda sem resultado (status '{situacao}')")
    except NfstockError as exc:
        logger.warning("consulta ao NFstock da nota %s (%s) falhou: %s %s", nota.id, p, exc, exc.body or "")
        _falhar(nota, alvo, f"{exc} {exc.body or ''}".strip())
    finally:
        await cliente.close()
    await session.commit()
    return True


async def processar_envio_e_confirmacao_nfstock(session: AsyncSession) -> bool:
    """Um passo da fila para todos os documentos (usado pelo loop do worker)."""
    mexeu = False
    for alvo in ALVOS:
        mexeu |= await processar_um_envio_nfstock(session, alvo)
        mexeu |= await processar_uma_confirmacao_nfstock(session, alvo)
    if mexeu:
        # Backlog grande (historico): nao martela o NFstock, que nao documenta limite de taxa.
        await asyncio.sleep(PAUSA_ENTRE_ENVIOS)
    return mexeu
