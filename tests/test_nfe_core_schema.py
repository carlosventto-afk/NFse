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
    # Caso real do cliente de GLP: Simples Nacional com CST 61, botijão vendido
    # por unidade e tributado por kg, com CEST.
    "glp botijao p13 simples com cst 61": nfe_data(itens=[item(
        csosn_icms=None, cst_icms="61", base_icms=None, ncm="27111910", cest="0601100", cfop="5656",
        descricao="GLP P13", quantidade=D("2"), valor_unitario=D("116.00"), valor_total=D("232.00"),
        unidade_tributavel="KG", quantidade_tributavel=D("26"),
        codigo_anp="210203001", descricao_anp="GLP", uf_consumo="PA",
        aliquota_ad_rem_icms=D("1.47"), valor_icms_mono=D("38.22"), cst_pis="04", cst_cofins="04",
    )]),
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


@pytest.mark.parametrize("forma", ["03", "04"])
def test_cartao_leva_grupo_card_nao_integrado(forma):
    """Rejeicao 391: credito/debito sem o grupo <card> a SEFAZ recusa a nota."""
    xml = build_nfe_xml(nfe_data(forma_pagamento=forma))
    det_pag = etree.fromstring(xml).find(f".//{{{NFE_NS}}}detPag")
    assert [etree.QName(f).localname for f in det_pag] == ["tPag", "vPag", "card"]
    assert det_pag.findtext(f"{{{NFE_NS}}}card/{{{NFE_NS}}}tpIntegra") == "2"
    assert validar_nfe(sign_nfe(xml, _pfx_teste_base64(), "senha123")) == []


def _det_pag(xml: bytes):
    return etree.fromstring(xml).find(f".//{{{NFE_NS}}}detPag")


def test_cartao_cadastrado_vai_como_integrado():
    xml = build_nfe_xml(nfe_data(
        forma_pagamento="03", pag_cnpj_credenciadora="11222333000181", pag_bandeira="02",
    ))
    card = _det_pag(xml).find(f"{{{NFE_NS}}}card")
    assert [etree.QName(f).localname for f in card] == ["tpIntegra", "CNPJ", "tBand"]
    assert (card[0].text, card[1].text, card[2].text) == ("1", "11222333000181", "02")
    assert validar_nfe(sign_nfe(xml, _pfx_teste_base64(), "senha123")) == []


def test_cartao_com_so_um_dos_dados_cai_em_nao_integrado():
    xml = build_nfe_xml(nfe_data(forma_pagamento="04", pag_cnpj_credenciadora="11222333000181"))
    card = _det_pag(xml).find(f"{{{NFE_NS}}}card")
    assert [(etree.QName(f).localname, f.text) for f in card] == [("tpIntegra", "2")]


def test_pagamento_outros_usa_nome_cadastrado_como_xpag():
    xml = build_nfe_xml(nfe_data(forma_pagamento="99", pag_nome="Vale-presente São João"))
    assert _det_pag(xml).findtext(f"{{{NFE_NS}}}xPag") == "Vale-presente São João"
    assert validar_nfe(sign_nfe(xml, _pfx_teste_base64(), "senha123")) == []


def test_pagamento_outros_sem_nome_continua_outros():
    xml = build_nfe_xml(nfe_data(forma_pagamento="99"))
    assert _det_pag(xml).findtext(f"{{{NFE_NS}}}xPag") == "Outros"


@pytest.mark.parametrize("forma", ["01", "15", "17", "99"])
def test_outras_formas_nao_levam_card(forma):
    xml = build_nfe_xml(nfe_data(forma_pagamento=forma))
    assert etree.fromstring(xml).find(f".//{{{NFE_NS}}}detPag/{{{NFE_NS}}}card") is None


def _prod(xml: bytes, campo: str) -> str | None:
    return etree.fromstring(xml).findtext(f".//{{{NFE_NS}}}det/{{{NFE_NS}}}prod/{{{NFE_NS}}}{campo}")


def test_cest_sai_logo_depois_do_ncm():
    xml = build_nfe_xml(nfe_data(itens=[item(cest="06.011.00")]))
    prod = etree.fromstring(xml).find(f".//{{{NFE_NS}}}det/{{{NFE_NS}}}prod")
    tags = [etree.QName(f).localname for f in prod]
    assert tags[tags.index("NCM") + 1] == "CEST"
    assert _prod(xml, "CEST") == "0601100"


def test_sem_cest_nao_gera_a_tag():
    assert _prod(build_nfe_xml(nfe_data()), "CEST") is None


def test_cest_que_nao_tem_7_digitos_e_recusado():
    with pytest.raises(ValueError, match="CEST"):
        build_nfe_xml(nfe_data(itens=[item(cest="060110")]))


def test_sem_unidade_tributavel_a_tributacao_repete_a_comercial():
    xml = build_nfe_xml(nfe_data())
    assert (_prod(xml, "uTrib"), _prod(xml, "qTrib"), _prod(xml, "vUnTrib")) == ("UN", "2.0000", "10.0000")


def test_unidade_tributavel_converte_quantidade_e_valor_unitario():
    # 3 botijões P13 a R$ 116,00 = 39 kg; vUnTrib = 348,00 / 39
    xml = build_nfe_xml(nfe_data(itens=[item(
        quantidade=D("3"), valor_unitario=D("116.00"), valor_total=D("348.00"),
        unidade_tributavel="KG", quantidade_tributavel=D("39"),
    )]))
    assert (_prod(xml, "uCom"), _prod(xml, "qCom")) == ("UN", "3.0000")
    assert (_prod(xml, "uTrib"), _prod(xml, "qTrib")) == ("KG", "39.0000")
    assert _prod(xml, "vUnTrib") == "8.9230769231"


def test_unidade_tributavel_sem_quantidade_e_recusada():
    with pytest.raises(ValueError, match="quantidade_tributavel"):
        build_nfe_xml(nfe_data(itens=[item(unidade_tributavel="KG")]))


def test_monofasico_usa_a_quantidade_tributavel_na_base_e_no_total():
    xml = build_nfe_xml(_VARIACOES["glp botijao p13 simples com cst 61"])
    raiz = etree.fromstring(xml)
    assert raiz.findtext(f".//{{{NFE_NS}}}ICMS61/{{{NFE_NS}}}qBCMonoRet") == "26.0000"
    assert _total(xml, "qBCMonoRet") == "26.00"
    assert _total(xml, "vICMSMonoRet") == "38.22"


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
