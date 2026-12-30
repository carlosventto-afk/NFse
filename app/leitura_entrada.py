"""Extrai dos XMLs da Distribuicao DF-e (NF-e/CT-e recebidos) os campos que guardamos."""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation

from lxml import etree

from app.periodo import FUSO_BRT

_EVENTOS = ("procEventoNFe", "resEvento", "procEventoCTe")


@dataclass
class DadosEntrada:
    tipo: str  # nfe | cte
    chave: str
    emitente_cnpj: str | None
    emitente_nome: str | None
    valor: Decimal | None
    emitida_em: datetime | None
    cancelada: bool
    completo: bool


def _parse(xml: bytes) -> etree._Element:
    try:
        return etree.fromstring(xml, etree.XMLParser(resolve_entities=False, no_network=True))
    except etree.XMLSyntaxError as exc:
        raise ValueError(f"XML ilegivel: {exc}") from exc


def _t(no: etree._Element, caminho: str) -> str | None:
    """Texto do primeiro elemento do caminho 'a/b/c' (ignora namespace), ou None."""
    xp = "/".join(f"*[local-name()='{p}']" for p in caminho.split("/"))
    achados = no.xpath(f".//{xp}")
    return (achados[0].text or "").strip() or None if achados else None


def _dec(texto: str | None) -> Decimal | None:
    try:
        return Decimal(texto) if texto else None
    except InvalidOperation:
        return None


def _data(texto: str | None) -> datetime | None:
    if not texto:
        return None
    try:
        d = datetime.fromisoformat(texto)
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=FUSO_BRT)


def _id_sem_prefixo(raiz: etree._Element, elemento: str, prefixo: str) -> str:
    achados = raiz.xpath(f"//*[local-name()='{elemento}']/@Id")
    if not achados:
        raise ValueError(f"{elemento} sem Id")
    return achados[0].removeprefix(prefixo)


def ler_documento(schema: str, xml: bytes) -> DadosEntrada | None:
    """None para eventos (use `ler_evento`). ValueError se ilegivel ou schema desconhecido."""
    if schema in _EVENTOS:
        return None
    raiz = _parse(xml)
    if schema == "resNFe":
        chave = _t(raiz, "chNFe")
        if not chave:
            raise ValueError("resNFe sem chNFe")
        return DadosEntrada(
            "nfe", chave, _t(raiz, "CNPJ") or _t(raiz, "CPF"), _t(raiz, "xNome"), _dec(_t(raiz, "vNF")),
            _data(_t(raiz, "dhEmi")), _t(raiz, "cSitNFe") == "3", False,
        )
    if schema == "procNFe":
        return DadosEntrada(
            "nfe", _id_sem_prefixo(raiz, "infNFe", "NFe"), _t(raiz, "emit/CNPJ") or _t(raiz, "emit/CPF"),
            _t(raiz, "emit/xNome"), _dec(_t(raiz, "ICMSTot/vNF")), _data(_t(raiz, "ide/dhEmi")), False, True,
        )
    if schema == "procCTe":
        return DadosEntrada(
            "cte", _id_sem_prefixo(raiz, "infCte", "CTe"), _t(raiz, "emit/CNPJ"), _t(raiz, "emit/xNome"),
            _dec(_t(raiz, "vPrest/vTPrest")), _data(_t(raiz, "ide/dhEmi")), False, True,
        )
    raise ValueError(f"schema desconhecido: {schema}")


def ler_evento(schema: str, xml: bytes) -> tuple[str, str] | None:
    """(chave, tipo_evento) de um evento; None se `schema` nao e de evento."""
    if schema not in _EVENTOS:
        return None
    raiz = _parse(xml)
    chave = _t(raiz, "chNFe") or _t(raiz, "chCTe")
    tipo = _t(raiz, "tpEvento")
    if not chave or not tipo:
        raise ValueError("evento sem chave ou tpEvento")
    return chave, tipo
