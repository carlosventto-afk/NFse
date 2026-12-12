"""NFC-e (modelo 65): XML, QR Code versão 2 e endereços por UF."""
import hashlib
from decimal import Decimal as D

import pytest
from lxml import etree

from nfe_core import build_nfe_xml, sign_nfe
from nfe_core.nfe import NFE_NS, validar_nfe
from nfe_core.qrcode import montar_qrcode_nfce
from nfe_core.webservices import url_servico, urls_qrcode_nfce
from tests.nfe_dados import ENDERECO_SP, item, nfe_data
from tests.test_nfse_core_signer import _pfx_teste_base64

_CSC = "0123456789ABCDEF0123456789ABCDEF"  # fictício


def _nfce(**sobrescritos):
    base = dict(
        modelo=65, emit_uf="AP", c_uf_emit="16", dest_cpf_cnpj="", dest_nome="", dest_uf="AP",
        dest_endereco=None, ind_pres=1, id_csc="000001", csc=_CSC, forma_pagamento="01",
    )
    return nfe_data(**{**base, **sobrescritos})


def _raiz(xml: bytes) -> etree._Element:
    return etree.fromstring(xml)


def test_qrcode_versao_2_tem_chave_versao_ambiente_id_e_hash_sha1():
    chave = "16261153508309000153650010000000221656239164"
    url = montar_qrcode_nfce("https://exemplo/nfce.php", chave, tp_amb=1, id_csc="000001", csc=_CSC)
    esperado = hashlib.sha1(f"{chave}|2|1|1{_CSC}".encode()).hexdigest().upper()
    assert url == f"https://exemplo/nfce.php?p={chave}|2|1|1|{esperado}"


def test_qrcode_recusa_sem_csc():
    with pytest.raises(ValueError, match="CSC"):
        montar_qrcode_nfce("https://x", "1" * 44, tp_amb=2, id_csc="000001", csc="")


def test_nfce_consumidor_nao_identificado_passa_no_schema():
    assinado = sign_nfe(build_nfe_xml(_nfce()), _pfx_teste_base64(), "senha123")
    assert validar_nfe(assinado) == []
    raiz = _raiz(assinado)
    assert raiz.find(f".//{{{NFE_NS}}}dest") is None
    # infNFeSupl vem entre infNFe e a assinatura
    filhos = [etree.QName(f).localname for f in raiz]
    assert filhos == ["infNFe", "infNFeSupl", "Signature"]


def test_nfce_com_cpf_e_glp_passa_no_schema():
    dados = _nfce(dest_cpf_cnpj="52998224725", dest_nome="Fulano", itens=[item(
        csosn_icms=None, cst_icms="61", base_icms=None, ncm="27111910", cest="0601100", cfop="5656",
        quantidade=D("1"), valor_unitario=D("116.00"), valor_total=D("116.00"),
        unidade_tributavel="KG", quantidade_tributavel=D("13"),
        codigo_anp="210203001", descricao_anp="GLP", uf_consumo="AP",
        aliquota_ad_rem_icms=D("1.47"), valor_icms_mono=D("19.11"), cst_pis="04", cst_cofins="04",
    )])
    assinado = sign_nfe(build_nfe_xml(dados), _pfx_teste_base64(), "senha123")
    assert validar_nfe(assinado) == []
    dest = _raiz(assinado).find(f".//{{{NFE_NS}}}dest")
    assert dest.findtext(f"{{{NFE_NS}}}CPF") == "52998224725"
    assert dest.find(f"{{{NFE_NS}}}enderDest") is None


def test_ide_da_nfce():
    xml = build_nfe_xml(_nfce())
    ide = _raiz(xml).find(f".//{{{NFE_NS}}}ide")
    valores = {etree.QName(f).localname: f.text for f in ide}
    assert (valores["mod"], valores["tpImp"], valores["indFinal"], valores["idDest"]) == ("65", "4", "1", "1")
    assert _raiz(xml).find(f".//{{{NFE_NS}}}infNFe").get("Id")[23:25] == "65"


def test_homologacao_troca_a_descricao_do_primeiro_item():
    xml = build_nfe_xml(_nfce(tp_amb=2))
    descricoes = [e.text for e in _raiz(xml).iter(f"{{{NFE_NS}}}xProd")]
    assert descricoes[0] == "NOTA FISCAL EMITIDA EM AMBIENTE DE HOMOLOGACAO - SEM VALOR FISCAL"


def test_qrcode_e_url_de_consulta_do_amapa():
    xml = build_nfe_xml(_nfce(tp_amb=1))
    supl = _raiz(xml).find(f"{{{NFE_NS}}}infNFeSupl")
    assert supl.findtext(f"{{{NFE_NS}}}qrCode").startswith("https://www.sefaz.ap.gov.br/nfce/nfcep.php?p=")
    assert supl.findtext(f"{{{NFE_NS}}}urlChave") == "http://www.sefaz.ap.gov.br/nfce/consulta"


def test_nfce_interestadual_e_recusada():
    with pytest.raises(ValueError, match="NFC-e"):
        build_nfe_xml(_nfce(dest_cpf_cnpj="52998224725", dest_uf="SP", dest_endereco=ENDERECO_SP))


def test_nfce_sem_csc_e_recusada():
    with pytest.raises(ValueError, match="CSC"):
        build_nfe_xml(_nfce(csc=None))


def test_nfe_modelo_55_continua_sem_infnfesupl():
    assert _raiz(build_nfe_xml(nfe_data())).find(f"{{{NFE_NS}}}infNFeSupl") is None


@pytest.mark.parametrize("ambiente,host", [
    ("homologacao", "nfce-homologacao.svrs.rs.gov.br"), ("producao", "nfce.svrs.rs.gov.br"),
])
def test_amapa_usa_o_svrs_da_nfce(ambiente, host):
    assert host in url_servico("AP", ambiente, "autorizacao", modelo=65)
    assert host in url_servico("AP", ambiente, "recepcao_evento", modelo=65)
    assert "nfce" not in url_servico("AP", ambiente, "autorizacao")  # modelo 55 inalterado


@pytest.mark.parametrize("ambiente,host", [
    ("homologacao", "nfce-homologacao.svrs.rs.gov.br"), ("producao", "nfce.svrs.rs.gov.br"),
])
def test_para_usa_o_svrs_da_nfce(ambiente, host):
    assert host in url_servico("PA", ambiente, "autorizacao", modelo=65)
    assert host in url_servico("PA", ambiente, "consulta_protocolo", modelo=65)


def test_para_tem_qrcode_e_url_de_consulta_da_sefa():
    # ENCAT (nfce.encat.org/desenvolvedor/qrcode) e consulta por chave no
    # padrao www.<sefaz>.<uf>.gov.br/nfce/consulta (sped-nfe).
    assert urls_qrcode_nfce("PA", "producao") == (
        "https://appnfc.sefa.pa.gov.br/portal/view/consultas/nfce/nfceForm.seam",
        "http://www.sefa.pa.gov.br/nfce/consulta",
    )
    qrcode_hml, chave_hml = urls_qrcode_nfce("PA", "homologacao")
    assert qrcode_hml == "https://appnfc.sefa.pa.gov.br/portal-homologacao/view/consultas/nfce/nfceForm.seam"
    assert len(chave_hml) <= 85  # limite do campo urlChave


def test_uf_sem_nfce_configurada_e_recusada_com_mensagem():
    with pytest.raises(ValueError, match="NFC-e"):
        url_servico("MG", "producao", "autorizacao", modelo=65)
    with pytest.raises(ValueError, match="NFC-e"):
        urls_qrcode_nfce("MG", "producao")
