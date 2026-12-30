"""Cliente da Distribuicao DF-e (NF-e e CT-e recebidos)."""
import base64
import gzip

import httpx
import pytest

from nfe_core.client import SefazTransporteError
from nfe_core.distribuicao import DistribuicaoClient, DocumentoDistribuido

CNPJ = "11222333000181"
NS = {"nfe": "http://www.portalfiscal.inf.br/nfe", "cte": "http://www.portalfiscal.inf.br/cte"}


def _doczip(nsu: int, schema: str, xml: bytes) -> str:
    b64 = base64.b64encode(gzip.compress(xml)).decode()
    return f'<docZip NSU="{nsu:015d}" schema="{schema}">{b64}</docZip>'


def _resposta(tipo: str, c_stat: str, motivo: str, ult: int, max_: int, docs: str = "") -> bytes:
    ns = NS[tipo]
    lote = f"<loteDistDFeInt>{docs}</loteDistDFeInt>" if docs else ""
    return (
        '<?xml version="1.0"?><soap:Envelope xmlns:soap="http://www.w3.org/2003/05/soap-envelope"><soap:Body>'
        '<nfeDistDFeInteresseResponse><nfeDistDFeInteresseResult>'
        f'<retDistDFeInt xmlns="{ns}" versao="1.01"><tpAmb>1</tpAmb><verAplic>1</verAplic>'
        f"<cStat>{c_stat}</cStat><xMotivo>{motivo}</xMotivo><dhResp>2026-12-29T10:00:00-03:00</dhResp>"
        f"<ultNSU>{ult:015d}</ultNSU><maxNSU>{max_:015d}</maxNSU>{lote}</retDistDFeInt>"
        "</nfeDistDFeInteresseResult></nfeDistDFeInteresseResponse></soap:Body></soap:Envelope>"
    ).encode()


def _cliente(tipo, resposta, capturadas=None, status=200):
    def handler(req: httpx.Request) -> httpx.Response:
        if capturadas is not None:
            capturadas.append(req)
        return httpx.Response(status, content=resposta)
    return DistribuicaoClient(tipo, transport=httpx.MockTransport(handler))


async def test_distribuir_envia_distNSU_com_cnpj_uf_e_ultnsu():
    reqs = []
    c = _cliente("nfe", _resposta("nfe", "137", "Nenhum documento", 12, 12), reqs)
    await c.distribuir(CNPJ, "15", 12)
    corpo = reqs[0].content.decode()
    assert "<distNSU><ultNSU>000000000000012</ultNSU></distNSU>" in corpo
    assert f"<CNPJ>{CNPJ}</CNPJ>" in corpo
    assert "<cUFAutor>15</cUFAutor>" in corpo
    assert "<tpAmb>1</tpAmb>" in corpo  # coleta sempre em producao
    assert "NFeDistribuicaoDFe" in str(reqs[0].url)


async def test_cte_usa_endereco_e_namespace_proprios():
    reqs = []
    c = _cliente("cte", _resposta("cte", "137", "Nenhum", 0, 0), reqs)
    await c.distribuir(CNPJ, "15", 0)
    assert "CTeDistribuicaoDFe" in str(reqs[0].url)
    assert "http://www.portalfiscal.inf.br/cte" in reqs[0].content.decode()


async def test_le_doczip_gzip_base64_e_nsu():
    docs = _doczip(13, "procNFe_v1.01.xsd", b"<nfeProc>a</nfeProc>") + _doczip(14, "resNFe_v1.01.xsd", b"<resNFe/>")
    c = _cliente("nfe", _resposta("nfe", "138", "Documento localizado", 14, 20, docs))
    r = await c.distribuir(CNPJ, "15", 12)
    assert r.c_stat == "138" and r.ult_nsu == 14 and r.max_nsu == 20
    assert r.documentos == [
        DocumentoDistribuido(13, "procNFe", b"<nfeProc>a</nfeProc>"),
        DocumentoDistribuido(14, "resNFe", b"<resNFe/>"),
    ]


async def test_c_stat_137_sem_documentos():
    r = await _cliente("nfe", _resposta("nfe", "137", "Nenhum documento localizado", 5, 5)).distribuir(CNPJ, "15", 5)
    assert r.c_stat == "137" and r.documentos == []


async def test_c_stat_656_devolve_resposta_sem_levantar():
    r = await _cliente("nfe", _resposta("nfe", "656", "Consumo Indevido", 0, 0)).distribuir(CNPJ, "15", 0)
    assert r.c_stat == "656"


async def test_http_500_sem_fault_levanta_transporte_error():
    c = _cliente("nfe", b"erro interno", status=500)
    with pytest.raises(SefazTransporteError):
        await c.distribuir(CNPJ, "15", 0)


async def test_doczip_corrompido_nao_derruba_o_lote():
    ruim = '<docZip NSU="000000000000013" schema="procNFe_v1.01.xsd">naoebase64gzip</docZip>'
    docs = ruim + _doczip(14, "procNFe_v1.01.xsd", b"<ok/>")
    r = await _cliente("nfe", _resposta("nfe", "138", "ok", 14, 14, docs)).distribuir(CNPJ, "15", 12)
    assert [(d.nsu, d.schema) for d in r.documentos] == [(13, "procNFe"), (14, "procNFe")]
    assert r.documentos[0].xml == b"naoebase64gzip" and r.documentos[1].xml == b"<ok/>"
