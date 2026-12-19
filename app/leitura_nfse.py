"""Extrai do XML de uma NFS-e nacional os campos mostrados no monitor."""
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from lxml import etree

from app.conferencia_nfse import emitida_pelo_portal, texto_xml
from app.periodo import FUSO_BRT


@dataclass
class NotaLida:
    papel: str  # prestador | tomador | intermediario
    numero: str
    serie_dps: str
    numero_dps: str
    emitida_em: datetime | None
    competencia: date
    prestador_doc: str
    prestador_nome: str
    tomador_doc: str
    tomador_nome: str
    descricao: str
    valor_servico: Decimal
    valor_liquido: Decimal | None
    valor_iss: Decimal | None
    iss_retido: bool
    emitida_pelo_portal: bool


def _doc(no, grupo: str) -> str:
    return texto_xml(no, f"{grupo}/CNPJ") or texto_xml(no, f"{grupo}/CPF") or texto_xml(no, f"{grupo}/NIF")


def _decimal(texto: str) -> Decimal | None:
    return Decimal(texto) if texto else None


def ler_nota(xml: bytes, cnpj: str) -> NotaLida:
    """Levanta ValueError se o XML for ilegivel ou nao citar o `cnpj`."""
    try:
        raiz = etree.fromstring(xml, etree.XMLParser(resolve_entities=False, no_network=True))
        (nfse,) = raiz.xpath("//*[local-name()='infNFSe']")
        (dps,) = nfse.xpath(".//*[local-name()='infDPS']")
        prestador, tomador, intermediario = (_doc(dps, g) for g in ("prest", "toma", "interm"))
        papel = {intermediario: "intermediario", tomador: "tomador", prestador: "prestador"}.get(cnpj)
        if papel is None:
            raise ValueError("a nota nao cita o CNPJ consultado")
        momento = texto_xml(nfse, "dhProc") or texto_xml(dps, "dhEmi")
        emitida_em = datetime.fromisoformat(momento) if momento else None
        if emitida_em and emitida_em.tzinfo is None:
            emitida_em = emitida_em.replace(tzinfo=FUSO_BRT)
        # O emitente pode nao ser o prestador (nota emitida pelo tomador).
        nome_emitente = texto_xml(nfse, "emit/xNome") if _doc(nfse, "emit") == prestador else ""
        return NotaLida(
            papel=papel,
            numero=texto_xml(nfse, "nNFSe"),
            serie_dps=texto_xml(dps, "serie"),
            numero_dps=texto_xml(dps, "nDPS"),
            emitida_em=emitida_em,
            competencia=date.fromisoformat(texto_xml(dps, "dCompet")),
            prestador_doc=prestador,
            prestador_nome=texto_xml(dps, "prest/xNome") or nome_emitente,
            tomador_doc=tomador,
            tomador_nome=texto_xml(dps, "toma/xNome"),
            descricao=texto_xml(dps, "serv/cServ/xDescServ"),
            valor_servico=Decimal(texto_xml(dps, "valores/vServPrest/vServ")),
            valor_liquido=_decimal(texto_xml(nfse, "valores/vLiq")),
            valor_iss=_decimal(texto_xml(nfse, "valores/vISSQN")),
            # tpRetISSQN: 1 = nao retido, 2 = pelo tomador, 3 = pelo intermediario
            iss_retido=texto_xml(dps, "valores/trib/tribMun/tpRetISSQN") in ("2", "3"),
            emitida_pelo_portal=emitida_pelo_portal(texto_xml(dps, "verAplic")),
        )
    except (etree.XMLSyntaxError, InvalidOperation) as exc:
        raise ValueError("XML da nota ilegivel") from exc
