"""Distribuicao DF-e: NF-e e CT-e em que a empresa e parte (recebidos).

Consulta por NSU no Ambiente Nacional. A coleta e sempre em PRODUCAO e so leitura.

ATENCAO: enderecos, nomes de operacao SOAP e versoes abaixo vem da especificacao
publica da SEFAZ (Manual de Orientacao do Contribuinte, Distribuicao DF-e), NAO
foram validados contra o servico real neste repositorio. Conferir na primeira
coleta em producao.
"""
from __future__ import annotations

import base64
import gzip
import zlib
from dataclasses import dataclass, field
from typing import Literal

import httpx
from lxml import etree

from nfe_core.client import (
    SOAP12_NS, SefazTransporteError, _TIMEOUT_SEGUNDOS, _contexto_tls, _sem_declaracao,
)

Tipo = Literal["nfe", "cte"]

# tipo -> (url, namespace do WSDL, operacao SOAP, elemento do corpo, namespace do XML, versao)
_SERVICOS = {
    "nfe": (
        "https://www1.nfe.fazenda.gov.br/NFeDistribuicaoDFe/NFeDistribuicaoDFe.asmx",
        "http://www.portalfiscal.inf.br/nfe/wsdl/NFeDistribuicaoDFe",
        "nfeDistDFeInteresse", "nfeDadosMsg", "http://www.portalfiscal.inf.br/nfe", "1.01",
    ),
    "cte": (
        "https://www1.cte.fazenda.gov.br/CTeDistribuicaoDFe/CTeDistribuicaoDFe.asmx",
        "http://www.portalfiscal.inf.br/cte/wsdl/CTeDistribuicaoDFe",
        "cteDistDFeInteresse", "cteDadosMsg", "http://www.portalfiscal.inf.br/cte", "1.00",
    ),
}

# Descompressao: nao confiar no tamanho que o servidor declara.
_LIMITE_DOC_BYTES = 20 * 1024 * 1024


@dataclass
class DocumentoDistribuido:
    nsu: int
    schema: str  # prefixo do atributo schema do docZip: resNFe, procNFe, procEventoNFe, procCTe...
    xml: bytes


@dataclass
class RespostaDistribuicao:
    c_stat: str
    x_motivo: str
    ult_nsu: int
    max_nsu: int
    documentos: list[DocumentoDistribuido] = field(default_factory=list)


def _local(no: etree._Element, nome: str) -> etree._Element | None:
    for filho in no:
        if isinstance(filho.tag, str) and etree.QName(filho).localname == nome:
            return filho
    return None


def _txt(no: etree._Element, nome: str) -> str:
    filho = _local(no, nome)
    return (filho.text or "").strip() if filho is not None else ""


def _descompactar(b64: str) -> bytes:
    try:
        bruto = base64.b64decode(b64)
        d = zlib.decompressobj(16 + zlib.MAX_WBITS)
        xml = d.decompress(bruto, _LIMITE_DOC_BYTES)
        if d.unconsumed_tail:
            raise ValueError("documento maior que o limite")
        return xml
    except Exception as exc:
        raise SefazTransporteError(f"docZip ilegivel na Distribuicao DF-e: {exc}") from exc


class DistribuicaoClient:
    """Cliente da Distribuicao DF-e autenticado com o A1 da empresa.
    `transport` existe para os testes (`httpx.MockTransport`)."""

    def __init__(
        self, tipo: Tipo, pfx_base64: str | None = None, senha: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self._tipo = tipo
        self._transport = transport
        self._tls = None
        if transport is None:
            if not pfx_base64:
                raise ValueError("certificado A1 da empresa é obrigatório para a Distribuição DF-e")
            self._tls = _contexto_tls(pfx_base64, senha)

    async def distribuir(self, cnpj: str, uf_ibge: str, ult_nsu: int) -> RespostaDistribuicao:
        url, wsdl, operacao, elemento, ns_xml, versao = _SERVICOS[self._tipo]
        consulta = (
            f'<distDFeInt xmlns="{ns_xml}" versao="{versao}"><tpAmb>1</tpAmb>'
            f"<cUFAutor>{uf_ibge}</cUFAutor><CNPJ>{cnpj}</CNPJ>"
            f"<distNSU><ultNSU>{ult_nsu:015d}</ultNSU></distNSU></distDFeInt>"
        ).encode()
        envelope = (
            b'<?xml version="1.0" encoding="utf-8"?>'
            b'<soap12:Envelope xmlns:soap12="' + SOAP12_NS.encode() + b'"><soap12:Body>'
            b"<" + operacao.encode() + b' xmlns="' + wsdl.encode() + b'">'
            b"<" + elemento.encode() + b">" + _sem_declaracao(consulta)
            + b"</" + elemento.encode() + b"></" + operacao.encode() + b">"
            b"</soap12:Body></soap12:Envelope>"
        )
        if self._transport is not None:
            http = httpx.AsyncClient(transport=self._transport, timeout=_TIMEOUT_SEGUNDOS)
        else:
            http = httpx.AsyncClient(verify=self._tls, timeout=_TIMEOUT_SEGUNDOS)
        try:
            async with http:
                resp = await http.post(url, content=envelope, headers={
                    "Content-Type": f'application/soap+xml; charset=utf-8; action="{wsdl}/{operacao}"',
                })
        except httpx.HTTPError as exc:
            raise SefazTransporteError(f"falha de comunicação com a Distribuição DF-e ({url}): {exc}") from exc
        if resp.status_code != 200 and b"Fault" not in resp.content:
            raise SefazTransporteError(f"Distribuição DF-e respondeu HTTP {resp.status_code}: {resp.text[:300]}")
        return self._ler(resp.content)

    @staticmethod
    def _ler(conteudo: bytes) -> RespostaDistribuicao:
        try:
            raiz = etree.fromstring(conteudo, etree.XMLParser(resolve_entities=False, no_network=True))
        except etree.XMLSyntaxError as exc:
            raise SefazTransporteError(f"resposta da Distribuição DF-e não é XML: {conteudo[:300]!r}") from exc
        fault = next((e for e in raiz.iter() if isinstance(e.tag, str) and etree.QName(e).localname == "Fault"), None)
        if fault is not None:
            motivo = " ".join(t.strip() for t in fault.itertext() if t.strip())
            raise SefazTransporteError(f"SOAP Fault da Distribuição DF-e: {motivo[:500]}")
        ret = next((e for e in raiz.iter() if isinstance(e.tag, str) and etree.QName(e).localname == "retDistDFeInt"), None)
        if ret is None:
            raise SefazTransporteError(f"resposta sem retDistDFeInt: {conteudo[:300]!r}")
        documentos: list[DocumentoDistribuido] = []
        lote = _local(ret, "loteDistDFeInt")
        if lote is not None:
            for dz in lote:
                if not isinstance(dz.tag, str) or etree.QName(dz).localname != "docZip":
                    continue
                schema = (dz.get("schema") or "").split("_")[0]
                texto = (dz.text or "").strip()
                try:
                    xml = _descompactar(texto)
                except SefazTransporteError:
                    # docZip ilegivel nao pode travar o NSU: segue o texto bruto, que a coleta guarda
                    # como documento ilegivel.
                    xml = texto.encode()
                documentos.append(DocumentoDistribuido(nsu=int(dz.get("NSU") or 0), schema=schema, xml=xml))
        return RespostaDistribuicao(
            c_stat=_txt(ret, "cStat"), x_motivo=_txt(ret, "xMotivo"),
            ult_nsu=int(_txt(ret, "ultNSU") or 0), max_nsu=int(_txt(ret, "maxNSU") or 0),
            documentos=documentos,
        )
