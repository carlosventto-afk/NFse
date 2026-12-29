"""Evento de Ciencia da Operacao (210210) da NF-e recebida."""
from datetime import datetime

import httpx
from lxml import etree

from nfe_core.ciencia import RespostaCiencia, build_evento_ciencia_xml, registrar_ciencia
from nfe_core.nfe import NFE_NS
from tests.test_nfse_core_signer import _pfx_teste_base64

CHAVE = "3" * 44
CNPJ = "12345678000199"


def _retorno(c_stat_lote="128", c_stat_evento="135") -> bytes:
    return (
        '<soap:Envelope xmlns:soap="http://www.w3.org/2003/05/soap-envelope"><soap:Body><nfeResultMsg>'
        f'<retEnvEvento xmlns="{NFE_NS}" versao="1.00"><idLote>1</idLote><tpAmb>1</tpAmb><cStat>{c_stat_lote}</cStat>'
        f"<xMotivo>Lote processado</xMotivo><retEvento versao=\"1.00\"><infEvento><cStat>{c_stat_evento}</cStat>"
        "<xMotivo>Evento registrado</xMotivo></infEvento></retEvento></retEnvEvento></nfeResultMsg></soap:Body></soap:Envelope>"
    ).encode()


def test_evento_ciencia_tem_tpevento_210210_e_id_ID210210_chave_01():
    xml = build_evento_ciencia_xml(CHAVE, CNPJ, 1, datetime(2026, 12, 29, 10, 0))
    ev = etree.fromstring(xml)
    inf = ev.find(f"{{{NFE_NS}}}infEvento")
    assert inf.get("Id") == f"ID210210{CHAVE}01"
    assert inf.findtext(f"{{{NFE_NS}}}tpEvento") == "210210"
    assert inf.findtext(f"{{{NFE_NS}}}cOrgao") == "91"
    assert inf.findtext(f"{{{NFE_NS}}}nSeqEvento") == "1"
    assert inf.findtext(f"{{{NFE_NS}}}chNFe") == CHAVE
    assert inf.findtext(f"{{{NFE_NS}}}CNPJ") == CNPJ
    assert inf.findtext(f"{{{NFE_NS}}}tpAmb") == "1"
    assert inf.find(f"{{{NFE_NS}}}detEvento/{{{NFE_NS}}}descEvento").text == "Ciencia da Operacao"
    assert inf.find(f"{{{NFE_NS}}}detEvento/{{{NFE_NS}}}nProt") is None


async def _registrar(c_stat_evento, reqs=None):
    def handler(req):
        if reqs is not None:
            reqs.append(req)
        return httpx.Response(200, content=_retorno(c_stat_evento=c_stat_evento))
    return await registrar_ciencia(
        _pfx_teste_base64(), "senha123", CHAVE, CNPJ, transport=httpx.MockTransport(handler))


async def test_registrar_ciencia_135_e_sucesso():
    reqs = []
    r = await _registrar("135", reqs)
    assert r == RespostaCiencia(True, "135", "Evento registrado")
    assert "NFeRecepcaoEvento4" in str(reqs[0].url) and "www.nfe.fazenda.gov.br" in str(reqs[0].url)
    assert b"<tpEvento>210210</tpEvento>" in reqs[0].content and b"Signature" in reqs[0].content


async def test_registrar_ciencia_573_duplicidade_conta_como_sucesso():
    assert (await _registrar("573")).registrada is True


async def test_registrar_ciencia_rejeicao_nao_e_sucesso():
    assert (await _registrar("494")).registrada is False
