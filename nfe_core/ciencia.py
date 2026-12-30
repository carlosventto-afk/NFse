"""Ciencia da Operacao (evento 210210) da NF-e recebida.

E o ato que libera o XML completo na Distribuicao DF-e. E um ato REAL do destinatario,
sempre em producao, enviado ao Ambiente Nacional (cOrgao 91).

ATENCAO: endereco, codigos de retorno e leiaute vem da especificacao da SEFAZ (Manual de
Orientacao do Contribuinte, Manifestacao do Destinatario), NAO validados no repositorio.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import httpx
from lxml import etree

from nfe_core.client import AmbienteEnum, SefazClient
from nfe_core.evento import _FUSO_BRASILIA, VER_EVENTO, _el, envelopar_evento, sign_evento_nfe
from nfe_core.nfe import NFE_NS, _digits

TP_EVENTO_CIENCIA = "210210"
URL_EVENTO_AN = "https://www.nfe.fazenda.gov.br/NFeRecepcaoEvento4/NFeRecepcaoEvento4.asmx"
COD_ORGAO_AN = "91"
# 135/136: registrado; 573: duplicidade de evento (a ciencia ja existia) -- tudo isso e sucesso.
_SUCESSO = ("135", "136", "573")


@dataclass
class RespostaCiencia:
    registrada: bool
    c_stat: str
    x_motivo: str


def build_evento_ciencia_xml(chave: str, cnpj: str, tp_amb: int, dh_evento: datetime) -> bytes:
    chave, cnpj = _digits(chave), _digits(cnpj)
    if len(chave) != 44:
        raise ValueError(f"chave de acesso inválida: tem {len(chave)} dígitos, precisa ter 44")
    if len(cnpj) != 14:
        raise ValueError(f"CNPJ do destinatário inválido: '{cnpj}'")
    dh = dh_evento.astimezone(_FUSO_BRASILIA) if dh_evento.tzinfo else dh_evento.replace(tzinfo=_FUSO_BRASILIA)
    evento = etree.Element(f"{{{NFE_NS}}}evento", versao=VER_EVENTO, nsmap={None: NFE_NS})
    inf = _el(evento, "infEvento")
    inf.set("Id", f"ID{TP_EVENTO_CIENCIA}{chave}01")
    _el(inf, "cOrgao", COD_ORGAO_AN)
    _el(inf, "tpAmb", str(tp_amb))
    _el(inf, "CNPJ", cnpj)
    _el(inf, "chNFe", chave)
    _el(inf, "dhEvento", dh.isoformat(timespec="seconds"))
    _el(inf, "tpEvento", TP_EVENTO_CIENCIA)
    _el(inf, "nSeqEvento", "1")
    _el(inf, "verEvento", VER_EVENTO)
    det = _el(inf, "detEvento")
    det.set("versao", VER_EVENTO)
    _el(det, "descEvento", "Ciencia da Operacao")
    return etree.tostring(evento, xml_declaration=True, encoding="UTF-8")


async def registrar_ciencia(
    pfx_base64: str, senha: str | None, chave: str, cnpj: str,
    transport: httpx.AsyncBaseTransport | None = None,
) -> RespostaCiencia:
    """Assina e envia a Ciencia. Levanta SefazTransporteError/CertificateError em falha tecnica."""
    agora = datetime.now(_FUSO_BRASILIA)
    assinado = sign_evento_nfe(build_evento_ciencia_xml(chave, cnpj, 1, agora), pfx_base64, senha)
    cliente = SefazClient(pfx_base64, senha, transport=transport)
    resposta = await cliente.registrar_evento(
        envelopar_evento(assinado, str(int(agora.timestamp() * 1000))), "AN", AmbienteEnum.producao,
        url=URL_EVENTO_AN,
    )
    return RespostaCiencia(resposta.c_stat in _SUCESSO, resposta.c_stat or "", resposta.x_motivo or "")
