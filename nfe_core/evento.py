"""Evento de cancelamento da NF-e modelo 55 (tpEvento 110111).

Leiaute de eventos da NF-e (versão 1.00), namespace
http://www.portalfiscal.inf.br/nfe. O fluxo é:

1. `build_evento_cancelamento_nfe_xml` monta o `<evento>` (sem assinatura);
2. o chamador assina o `infEvento` (`sign_evento_nfe`) -- a assinatura fica
   dentro de `<evento>`, irmã de `infEvento`;
3. `envelopar_evento` põe o evento assinado no lote `<envEvento>` enviado à
   SEFAZ, sem re-serializar o conteúdo assinado.

O `<evento>` assinado + o `<retEvento>` da SEFAZ formam o `procEventoNFe`, o
comprovante do cancelamento (`nfe_core.client.montar_proc`).

Regra do Id: "ID" + tpEvento(6) + chave(44) + nSeqEvento(2, com zeros).
A SEFAZ aceita o cancelamento em até 24 horas da autorização; depois disso
devolve a rejeição 501 (algumas UFs aceitam cancelamento extemporâneo com
outro código de retorno, 155).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from lxml import etree

from nfe_core.nfe import NFE_NS, _digits
from nfse_core.signer import sign_root_element

# dhEvento no horário de Brasília: alguns autorizadores comparam com o
# relógio local e recusam evento "no futuro" quando o fuso diverge.
_FUSO_BRASILIA = timezone(timedelta(hours=-3))
TP_EVENTO_CANCELAMENTO = "110111"
N_SEQ_EVENTO = "1"  # primeiro e único evento deste tipo por NF-e, neste MVP
VER_EVENTO = "1.00"
DESC_EVENTO_CANCELAMENTO = "Cancelamento"


@dataclass
class EventoCancelamentoNfeData:
    chave_acesso: str
    protocolo_autorizacao: str
    justificativa: str
    cnpj_autor: str = ""
    tp_amb: int = 2                 # 1=produção, 2=homologação -- o da NF-e cancelada
    dh_evento: datetime | None = None

    @property
    def id_evento(self) -> str:
        chave = _digits(self.chave_acesso).zfill(44)
        return f"ID{TP_EVENTO_CANCELAMENTO}{chave}{N_SEQ_EVENTO.zfill(2)}"


def _el(parent: etree._Element, tag: str, text: str | None = None) -> etree._Element:
    node = etree.SubElement(parent, f"{{{NFE_NS}}}{tag}")
    if text is not None:
        node.text = text
    return node


def build_evento_cancelamento_nfe_xml(data: EventoCancelamentoNfeData) -> bytes:
    """Monta o `<evento>` de cancelamento (sem assinatura). Retorna bytes UTF-8."""
    chave = _digits(data.chave_acesso)
    if len(chave) != 44:
        raise ValueError(
            f"chave de acesso inválida: '{data.chave_acesso}' tem {len(chave)} "
            "dígitos, precisa ter exatamente 44"
        )
    protocolo = data.protocolo_autorizacao.strip()
    if not protocolo:
        raise ValueError("protocolo de autorização (nProt) é obrigatório")
    justificativa = data.justificativa.strip()
    if len(justificativa) < 15:
        raise ValueError(
            f"justificativa do cancelamento precisa ter ao menos 15 caracteres "
            f"(tem {len(justificativa)})"
        )
    cnpj = _digits(data.cnpj_autor)
    if len(cnpj) != 14:
        raise ValueError(f"CNPJ do autor do evento inválido: '{data.cnpj_autor}'")
    if data.tp_amb not in (1, 2):
        raise ValueError(f"tpAmb inválido: {data.tp_amb}")

    dh_evento = (data.dh_evento or datetime.now(_FUSO_BRASILIA)).astimezone(_FUSO_BRASILIA)

    evento = etree.Element(f"{{{NFE_NS}}}evento", versao=VER_EVENTO, nsmap={None: NFE_NS})
    inf = _el(evento, "infEvento")
    inf.set("Id", data.id_evento)
    _el(inf, "cOrgao", chave[:2])              # UF da chave = órgão autorizador
    _el(inf, "tpAmb", str(data.tp_amb))
    _el(inf, "CNPJ", cnpj)
    _el(inf, "chNFe", chave)
    _el(inf, "dhEvento", dh_evento.isoformat(timespec="seconds"))
    _el(inf, "tpEvento", TP_EVENTO_CANCELAMENTO)
    _el(inf, "nSeqEvento", N_SEQ_EVENTO)
    _el(inf, "verEvento", VER_EVENTO)

    det = _el(inf, "detEvento")
    det.set("versao", VER_EVENTO)
    _el(det, "descEvento", DESC_EVENTO_CANCELAMENTO)
    _el(det, "nProt", protocolo)
    _el(det, "xJust", justificativa[:255])

    return etree.tostring(evento, xml_declaration=True, encoding="UTF-8")


def sign_evento_nfe(evento_xml: bytes, pfx_base64: str, senha: str | None) -> bytes:
    """Assina o infEvento; a Signature fica dentro de <evento>."""
    return sign_root_element(evento_xml, f"{{{NFE_NS}}}infEvento", pfx_base64, senha)


def envelopar_evento(evento_assinado: bytes, id_lote: str) -> bytes:
    """Lote <envEvento> com um evento assinado, sem re-serializar o evento."""
    corpo = evento_assinado.lstrip()
    if corpo.startswith(b"<?xml"):
        corpo = corpo[corpo.index(b"?>") + 2:].lstrip()
    return (
        f'<envEvento xmlns="{NFE_NS}" versao="{VER_EVENTO}"><idLote>{id_lote}</idLote>'.encode()
        + corpo + b"</envEvento>"
    )
