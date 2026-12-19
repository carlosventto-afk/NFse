"""Confere se uma NFS-e achada na SEFIN e a mesma que foi lancada aqui.

O id da DPS e so municipio + CNPJ + serie + numero. Se outro emissor (o portal
do governo, por exemplo) usar a mesma serie, a consulta por esse id devolve a
nota DELE -- por isso o conteudo tem que ser conferido antes de adota-la."""
import re
from datetime import date
from decimal import Decimal, InvalidOperation

from lxml import etree

from nfse_core import DpsData


def texto_xml(no: etree._Element, caminho: str) -> str:
    """Texto do primeiro no do caminho, ignorando namespace ('' se nao houver)."""
    xpath = "./" + "/".join(f"*[local-name()='{tag}']" for tag in caminho.split("/"))
    achados = no.xpath(xpath)
    return (achados[0].text or "").strip() if achados else ""


def emitida_pelo_portal(ver_aplic: str) -> bool:
    return ver_aplic.lower().startswith("emissorweb")


def _reais(valor: Decimal) -> str:
    return "R$ " + f"{valor:,.2f}".translate(str.maketrans(",.", ".,"))


def comparar_nota(
    *, portal: bool, valor: Decimal, doc_cliente: str, competencia: str,
    valor_aqui: Decimal, doc_cliente_aqui: str | None, competencia_aqui: date,
) -> list[str]:
    """Diferencas entre a nota do governo e a lancada aqui (vazia = a mesma)."""
    divergencias = []
    if portal:
        divergencias.append("foi emitida pelo portal do governo")
    if valor != valor_aqui:
        divergencias.append(f"valor {_reais(valor)} (aqui: {_reais(valor_aqui)})")
    if doc_cliente != re.sub(r"\D", "", doc_cliente_aqui or ""):
        divergencias.append("cliente diferente")
    if competencia != competencia_aqui.isoformat():
        divergencias.append(f"competência {competencia} (aqui: {competencia_aqui.isoformat()})")
    return divergencias


def divergencias_da_nota(xml_nfse: bytes, dps: DpsData) -> list[str]:
    """Diferencas entre a nota da SEFIN e a lancada aqui (vazia = mesma nota).

    Levanta ValueError quando o XML nao permite conferir."""
    try:
        raiz = etree.fromstring(xml_nfse, etree.XMLParser(resolve_entities=False, no_network=True))
        (inf,) = raiz.xpath("//*[local-name()='infDPS']")
        valor = Decimal(texto_xml(inf, "valores/vServPrest/vServ"))
    except (etree.XMLSyntaxError, InvalidOperation, ValueError) as exc:
        raise ValueError("o XML da nota veio ilegivel ou sem os dados da DPS") from exc
    # Recusa o portal em vez de exigir o verAplic do sistema: nao ha garantia
    # de que todo municipio com endpoint proprio devolva o verAplic enviado.
    return comparar_nota(
        portal=emitida_pelo_portal(texto_xml(inf, "verAplic")), valor=valor,
        doc_cliente=texto_xml(inf, "toma/CPF") or texto_xml(inf, "toma/CNPJ"),
        competencia=texto_xml(inf, "dCompet"),
        valor_aqui=dps.v_serv, doc_cliente_aqui=dps.toma_cpf_cnpj, competencia_aqui=dps.competencia,
    )
