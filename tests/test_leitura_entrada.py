"""Leitura dos XMLs recebidos pela Distribuicao DF-e."""
from decimal import Decimal

import pytest

from app.leitura_entrada import ler_documento, ler_evento

CH_NFE = "35261211222333000181550010000001231000000019"
CH_CTE = "35261211222333000181570010000004561000000028"
NS = "http://www.portalfiscal.inf.br/nfe"
NSC = "http://www.portalfiscal.inf.br/cte"

RES_NFE = f"""<resNFe xmlns="{NS}" versao="1.01"><chNFe>{CH_NFE}</chNFe><CNPJ>11222333000181</CNPJ>
<xNome>Fornecedor X</xNome><IE>1</IE><dhEmi>2026-12-10T10:00:00-03:00</dhEmi><tpNF>1</tpNF>
<vNF>150.75</vNF><cSitNFe>{{sit}}</cSitNFe></resNFe>""".encode()

PROC_NFE = f"""<nfeProc xmlns="{NS}" versao="4.00"><NFe><infNFe Id="NFe{CH_NFE}" versao="4.00">
<ide><dhEmi>2026-12-10T10:00:00-03:00</dhEmi></ide><emit><CNPJ>11222333000181</CNPJ><xNome>Fornecedor X</xNome></emit>
<total><ICMSTot><vNF>150.75</vNF></ICMSTot></total></infNFe></NFe></nfeProc>""".encode()

PROC_CTE = f"""<cteProc xmlns="{NSC}" versao="4.00"><CTe><infCte Id="CTe{CH_CTE}" versao="4.00">
<ide><dhEmi>2026-12-11T08:00:00-03:00</dhEmi></ide><emit><CNPJ>99888777000166</CNPJ><xNome>Transp Y</xNome></emit>
<vPrest><vTPrest>320.10</vTPrest></vPrest></infCte></CTe></cteProc>""".encode()

EVENTO_CANC = f"""<procEventoNFe xmlns="{NS}" versao="1.00"><evento><infEvento Id="ID1101113{CH_NFE}01">
<chNFe>{CH_NFE}</chNFe><tpEvento>110111</tpEvento></infEvento></evento></procEventoNFe>""".encode()


def test_res_nfe_resumo_nao_completo():
    d = ler_documento("resNFe", RES_NFE.replace(b"{sit}", b"1"))
    assert (d.tipo, d.chave, d.completo, d.cancelada) == ("nfe", CH_NFE, False, False)
    assert d.emitente_cnpj == "11222333000181" and d.emitente_nome == "Fornecedor X"
    assert d.valor == Decimal("150.75") and d.emitida_em is not None


def test_res_nfe_cancelada_csitnfe_3():
    assert ler_documento("resNFe", RES_NFE.replace(b"{sit}", b"3")).cancelada is True


def test_proc_nfe_completo_com_valor_e_emitente():
    d = ler_documento("procNFe", PROC_NFE)
    assert (d.tipo, d.chave, d.completo) == ("nfe", CH_NFE, True)
    assert d.valor == Decimal("150.75") and d.emitente_nome == "Fornecedor X"


def test_proc_cte_completo_valor_prestacao():
    d = ler_documento("procCTe", PROC_CTE)
    assert (d.tipo, d.chave, d.completo) == ("cte", CH_CTE, True)
    assert d.valor == Decimal("320.10") and d.emitente_cnpj == "99888777000166"


def test_evento_cancelamento_devolve_chave_e_tipo_110111():
    assert ler_documento("procEventoNFe", EVENTO_CANC) is None
    assert ler_evento("procEventoNFe", EVENTO_CANC) == (CH_NFE, "110111")
    assert ler_evento("procNFe", PROC_NFE) is None


def test_xml_quebrado_levanta_ValueError():
    with pytest.raises(ValueError):
        ler_documento("procNFe", b"<nao fecha")
    with pytest.raises(ValueError):
        ler_documento("schemaDesconhecido", b"<x/>")
