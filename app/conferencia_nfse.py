"""Confere se uma NFS-e achada na SEFIN e a mesma que foi lancada aqui.

O id da DPS e so municipio + CNPJ + serie + numero. Se outro emissor (o portal
do governo, por exemplo) usar a mesma serie, a consulta por esse id devolve a
nota DELE -- por isso o conteudo tem que ser conferido antes de adota-la."""
import re
from decimal import Decimal, InvalidOperation

from lxml import etree

from nfse_core import DpsData


def _texto(no: etree._Element, caminho: str) -> str:
    """Texto do primeiro no do caminho, ignorando namespace ('' se nao houver)."""
    xpath = "./" + "/".join(f"*[local-name()='{tag}']" for tag in caminho.split("/"))
    achados = no.xpath(xpath)
    return (achados[0].text or "").strip() if achados else ""


def divergencias_da_nota(xml_nfse: bytes, dps: DpsData) -> list[str]:
    """Diferencas entre a nota da SEFIN e a lancada aqui (vazia = mesma nota).

    Levanta ValueError quando o XML nao permite conferir."""
    try:
        raiz = etree.fromstring(xml_nfse, etree.XMLParser(resolve_entities=False, no_network=True))
        (inf,) = raiz.xpath("//*[local-name()='infDPS']")
        valor = Decimal(_texto(inf, "valores/vServPrest/vServ"))
    except (etree.XMLSyntaxError, InvalidOperation, ValueError) as exc:
        raise ValueError("o XML da nota veio ilegivel ou sem os dados da DPS") from exc

    divergencias = []
    # Recusa o portal em vez de exigir o verAplic do sistema: nao ha garantia
    # de que todo municipio com endpoint proprio devolva o verAplic enviado.
    if _texto(inf, "verAplic").lower().startswith("emissorweb"):
        divergencias.append("foi emitida pelo portal do governo")
    if valor != dps.v_serv:
        divergencias.append(f"valor {valor:.2f} (aqui: {dps.v_serv:.2f})")
    doc_nota = _texto(inf, "toma/CPF") or _texto(inf, "toma/CNPJ")
    if doc_nota != re.sub(r"\D", "", dps.toma_cpf_cnpj or ""):
        divergencias.append("cliente diferente")
    competencia = _texto(inf, "dCompet")
    if competencia != dps.competencia.isoformat():
        divergencias.append(f"competência {competencia} (aqui: {dps.competencia.isoformat()})")
    return divergencias
