"""Ciencia da Operacao automatica das NF-e de entrada que chegaram so como resumo.

A Ciencia e um ato real do destinatario, em producao: so e enviada para empresa com a
entrada ativada, so para NF-e (CT-e nao tem) e nunca para resumo de nota cancelada.
Enquanto o XML completo nao chega, repete uma vez por dia por ate 7 dias; depois disso o
documento vira `sem_xml_completo` e a tela avisa."""
import logging
from datetime import datetime, timedelta, timezone

from cryptography.fernet import InvalidToken
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.crypto import decifrar
from app.models import DocumentoEntrada, Empresa
from nfe_core.ciencia import registrar_ciencia
from nfe_core.client import SefazTransporteError
from nfse_core.signer import CertificateError

logger = logging.getLogger(__name__)

REPETICAO = timedelta(hours=24)
MAX_TENTATIVAS = 7
# Reserva durante a chamada: queda do processo no meio nao deixa o documento preso nem
# faz duas filas registrarem a mesma Ciencia.
RESERVA = timedelta(minutes=10)


def _agora() -> datetime:
    return datetime.now(timezone.utc)


async def registrar_ciencias_pendentes(
    session: AsyncSession, settings: Settings | None = None, transport=None,
) -> bool:
    """Registra a Ciencia de um resumo pendente. False se nao ha nenhum."""
    settings = settings or get_settings()
    doc = (await session.execute(
        select(DocumentoEntrada)
        .join(Empresa, Empresa.id == DocumentoEntrada.empresa_id)
        .where(
            Empresa.entrada_ativa.is_(True), DocumentoEntrada.tipo == "nfe",
            DocumentoEntrada.situacao_xml == "resumo", DocumentoEntrada.cancelada.is_(False),
            or_(DocumentoEntrada.ciencia_proxima_em.is_(None), DocumentoEntrada.ciencia_proxima_em <= _agora()),
        )
        .order_by(DocumentoEntrada.recebido_em)
        .limit(1)
        .with_for_update(skip_locked=True, of=DocumentoEntrada)
        .execution_options(populate_existing=True)
    )).scalar_one_or_none()
    if doc is None:
        await session.commit()
        return False
    empresa = await session.get(Empresa, doc.empresa_id, populate_existing=True)
    doc.ciencia_proxima_em = _agora() + RESERVA
    await session.commit()

    sucesso, erro, resposta_da_sefaz = False, None, False
    if empresa.certificado_valido_ate < _agora():
        erro = "Certificado digital vencido. Envie o novo em Configurações."
    else:
        try:
            pfx = decifrar(empresa.certificado_pfx_cifrado, settings.fernet_key)
            senha = (
                decifrar(empresa.certificado_senha_cifrada, settings.fernet_key)
                if empresa.certificado_senha_cifrada else None
            )
            resposta = await registrar_ciencia(pfx, senha, doc.chave_acesso, empresa.cnpj, transport=transport)
            resposta_da_sefaz, sucesso = True, resposta.registrada
            if not sucesso:
                erro = f"A SEFAZ recusou a Ciência ({resposta.c_stat}): {resposta.x_motivo}"
        except SefazTransporteError as exc:
            erro = f"Não foi possível falar com a SEFAZ: {exc}"
        except (CertificateError, InvalidToken, ValueError) as exc:
            erro = f"Não foi possível usar o certificado digital. Reenvie-o em Configurações. {exc}".strip()

    # So resposta da SEFAZ gasta tentativa: certificado vencido ou rede fora do ar nao podem
    # esgotar os 7 dias sem que nenhuma Ciencia tenha sido enviada.
    if resposta_da_sefaz:
        doc.ciencia_tentativas += 1
    doc.ciencia_status = "registrada" if sucesso else "erro"
    doc.ciencia_erro = None if sucesso else erro
    doc.ciencia_proxima_em = _agora() + REPETICAO
    if resposta_da_sefaz and doc.ciencia_tentativas >= MAX_TENTATIVAS:
        # Ciencia registrada ha uma semana e o XML completo nao veio (ou ela nunca passou).
        doc.situacao_xml = "sem_xml_completo"
    await session.commit()
    return True
