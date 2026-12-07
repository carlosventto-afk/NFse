"""O XML montado passa no schema oficial da NF-e 4.00 (PL_010i v1.02).

É a mesma validação que a SEFAZ faz na entrada (rejeição 225): cada variação
fiscal suportada é montada, assinada e conferida contra o XSD.
"""
from decimal import Decimal as D

import pytest
from lxml import etree

from nfe_core import build_nfe_xml, sign_nfe
from nfe_core.nfe import NFE_NS, validar_nfe
from tests.nfe_dados import ENDERECO_SP, item, nfe_data
from tests.test_nfse_core_signer import _pfx_teste_base64

_RN = dict(emit_crt=3)
_VARIACOES = {
    "simples 102 venda interna": nfe_data(),
    "simples 101 com credito": nfe_data(itens=[item(csosn_icms="101", aliquota_credito_sn=D("2.5"), valor_credito_sn=D("0.50"))]),
    "simples 900 com icms": nfe_data(itens=[item(csosn_icms="900", aliquota_icms=D("19"), valor_icms=D("3.80"))]),
    "simples 500": nfe_data(itens=[item(csosn_icms="500")]),
    "normal 00 com pis/cofins": nfe_data(**_RN, itens=[item(
        csosn_icms=None, cst_icms="00", aliquota_icms=D("19"), valor_icms=D("3.80"),
        cst_pis="01", aliquota_pis=D("1.65"), valor_pis=D("0.33"),
        cst_cofins="01", aliquota_cofins=D("7.6"), valor_cofins=D("1.52"),
    )]),
    "normal 40 isenta": nfe_data(**_RN, itens=[item(csosn_icms=None, cst_icms="40", cst_pis="07", cst_cofins="07")]),
    "normal difal para nao contribuinte em SP": nfe_data(**_RN, dest_uf="SP", dest_endereco=ENDERECO_SP, itens=[item(
        cfop="6102", csosn_icms=None, cst_icms="00", aliquota_icms=D("12"), valor_icms=D("2.40"),
        aliquota_interestadual=D("12"), aliquota_interna_destino=D("18"), valor_icms_uf_destino=D("1.20"),
        valor_icms_uf_remetente=D("0.00"), valor_fcp=D("0.00"),
    )]),
    "contribuinte presencial com informacoes": nfe_data(
        dest_ie="151111111", dest_cpf_cnpj="11222333000181", ind_pres=1,
        informacoes_complementares="Pedido 123", dest_email="compras@cliente.com.br",
    ),
    "combustivel monofasico 61": nfe_data(**_RN, itens=[item(
        csosn_icms=None, cst_icms="61", base_icms=None, ncm="27101921", codigo_anp="820101034",
        descricao_anp="OLEO DIESEL B S10 - COMUM", uf_consumo="PA",
        aliquota_ad_rem_icms=D("1.1200"), valor_icms_mono=D("2.24"),
    )]),
    "dois itens com gtin e origem estrangeira": nfe_data(itens=[
        item(), item(n_item=2, c_prod="SKU2", gtin="7891234567895", origem=2),
    ]),
    "pagamento outros sem responsavel tecnico": nfe_data(forma_pagamento="99", responsavel_tecnico=None),
}


@pytest.mark.parametrize("nome", list(_VARIACOES))
def test_variacao_assinada_passa_no_schema_oficial(nome):
    assinado = sign_nfe(build_nfe_xml(_VARIACOES[nome]), _pfx_teste_base64(), "senha123")
    assert validar_nfe(assinado) == []


def test_validacao_aponta_o_campo_errado():
    assinado = sign_nfe(build_nfe_xml(nfe_data(itens=[item(ncm="3402200")])), _pfx_teste_base64(), "senha123")
    erros = validar_nfe(assinado)
    assert erros and any("NCM" in e for e in erros)


def _total(xml: bytes, campo: str) -> str:
    return etree.fromstring(xml).findtext(f".//{{{NFE_NS}}}ICMSTot/{{{NFE_NS}}}{campo}")


def test_totais_somam_os_itens_e_o_pagamento_bate_com_a_nota():
    xml = build_nfe_xml(nfe_data(**_RN, itens=[
        item(csosn_icms=None, cst_icms="00", aliquota_icms=D("19"), valor_icms=D("3.80"),
             cst_pis="01", aliquota_pis=D("1.65"), valor_pis=D("0.33"),
             cst_cofins="01", aliquota_cofins=D("7.6"), valor_cofins=D("1.52")),
        item(n_item=2, csosn_icms=None, cst_icms="40", valor_total=D("5.00"), cst_pis="07", cst_cofins="07"),
    ]))
    assert _total(xml, "vProd") == "25.00"
    assert _total(xml, "vNF") == "25.00"
    # o item 40 (isento) nao destaca ICMS, entao nao entra em vBC/vICMS
    assert (_total(xml, "vBC"), _total(xml, "vICMS")) == ("20.00", "3.80")
    assert (_total(xml, "vPIS"), _total(xml, "vCOFINS")) == ("0.33", "1.52")
    assert etree.fromstring(xml).findtext(f".//{{{NFE_NS}}}detPag/{{{NFE_NS}}}vPag") == "25.00"


def test_homologacao_usa_o_nome_de_destinatario_exigido_pela_sefaz():
    xml = build_nfe_xml(nfe_data(tp_amb=2))
    assert "HOMOLOGACAO" in etree.fromstring(xml).findtext(f".//{{{NFE_NS}}}dest/{{{NFE_NS}}}xNome")
    xml_prod = build_nfe_xml(nfe_data(tp_amb=1))
    assert etree.fromstring(xml_prod).findtext(f".//{{{NFE_NS}}}dest/{{{NFE_NS}}}xNome") == "Cliente Teste"


def test_venda_nao_presencial_informa_que_nao_ha_intermediador():
    xml = build_nfe_xml(nfe_data(ind_pres=2))
    assert etree.fromstring(xml).findtext(f".//{{{NFE_NS}}}ide/{{{NFE_NS}}}indIntermed") == "0"
    xml_presencial = build_nfe_xml(nfe_data(ind_pres=1))
    assert etree.fromstring(xml_presencial).find(f".//{{{NFE_NS}}}ide/{{{NFE_NS}}}indIntermed") is None


@pytest.mark.parametrize("campo,erro", [
    (dict(emit_endereco=None), "endereço completo do emitente"),
    (dict(dest_endereco=None), "endereço completo do destinatário"),
    (dict(emit_ie=""), "inscrição estadual do emitente"),
])
def test_dados_obrigatorios_faltando_recusam_com_mensagem(campo, erro):
    with pytest.raises(ValueError, match=erro):
        build_nfe_xml(nfe_data(**campo))
