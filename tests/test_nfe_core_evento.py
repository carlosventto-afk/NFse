"""Testes de nfe_core.evento: evento de cancelamento da NF-e."""
import pytest
from lxml import etree

from nfe_core.evento import (
    NFE_NS,
    EventoCancelamentoNfeData,
    build_evento_cancelamento_nfe_xml,
)


def _data(**overrides) -> EventoCancelamentoNfeData:
    kwargs = {
        "chave_acesso": "4" * 44,
        "protocolo_autorizacao": "135260000000001",
        "justificativa": "Erro de digitação no valor da nota fiscal",
        "cnpj_autor": "12345678000199",
    }
    kwargs.update(overrides)
    return EventoCancelamentoNfeData(**kwargs)


def test_justificativa_curta_levanta_erro():
    with pytest.raises(ValueError, match="15 caracteres"):
        build_evento_cancelamento_nfe_xml(EventoCancelamentoNfeData(
            chave_acesso="4" * 44, protocolo_autorizacao="123", justificativa="curta"))


def test_chave_acesso_invalida_levanta_erro():
    with pytest.raises(ValueError, match="44"):
        build_evento_cancelamento_nfe_xml(_data(chave_acesso="123"))


def test_protocolo_vazio_levanta_erro():
    with pytest.raises(ValueError, match="protocolo"):
        build_evento_cancelamento_nfe_xml(_data(protocolo_autorizacao="   "))


def test_xml_contem_tags_esperadas_com_valores_corretos():
    data = _data()
    xml = build_evento_cancelamento_nfe_xml(data)
    root = etree.fromstring(xml)

    def find(tag):
        return root.find(f".//{{{NFE_NS}}}{tag}")

    assert find("chNFe").text == "4" * 44
    assert find("nProt").text == data.protocolo_autorizacao
    assert find("xJust").text == data.justificativa
    assert find("tpEvento").text == "110111"
    assert find("nSeqEvento").text == "1"
    assert find("descEvento").text == "Cancelamento"

    inf_evento = root.find(f".//{{{NFE_NS}}}infEvento")
    assert inf_evento.get("Id") == data.id_evento
    assert inf_evento.get("Id").startswith("ID110111")


def test_id_evento_tem_formato_esperado():
    data = _data()
    assert data.id_evento == f"ID110111{'4' * 44}01"


def test_evento_leva_cnpj_do_autor_ambiente_da_nota_e_horario_de_brasilia():
    xml = build_evento_cancelamento_nfe_xml(_data(tp_amb=1))
    inf = etree.fromstring(xml).find(f"{{{NFE_NS}}}infEvento")
    assert etree.fromstring(xml).tag == f"{{{NFE_NS}}}evento"
    assert inf.findtext(f"{{{NFE_NS}}}CNPJ") == "12345678000199"
    assert inf.findtext(f"{{{NFE_NS}}}tpAmb") == "1"
    assert inf.findtext(f"{{{NFE_NS}}}cOrgao") == "44"
    assert inf.findtext(f"{{{NFE_NS}}}dhEvento").endswith("-03:00")
    ordem = [etree.QName(f).localname for f in inf]
    assert ordem == ["cOrgao", "tpAmb", "CNPJ", "chNFe", "dhEvento", "tpEvento", "nSeqEvento", "verEvento", "detEvento"]


def test_evento_sem_cnpj_do_autor_recusa():
    with pytest.raises(ValueError, match="CNPJ do autor"):
        build_evento_cancelamento_nfe_xml(_data(cnpj_autor=""))


def test_evento_assinado_e_envelopado_no_lote():
    from nfe_core.evento import envelopar_evento, sign_evento_nfe
    from nfse_core.signer import DS_NS
    from tests.test_nfse_core_signer import _pfx_teste_base64

    assinado = sign_evento_nfe(build_evento_cancelamento_nfe_xml(_data()), _pfx_teste_base64(), "senha123")
    evento = etree.fromstring(assinado)
    assert evento.find(f"{{{DS_NS}}}Signature") is not None  # irma de infEvento, dentro de <evento>

    lote = etree.fromstring(envelopar_evento(assinado, "123"))
    assert lote.tag == f"{{{NFE_NS}}}envEvento"
    assert lote.findtext(f"{{{NFE_NS}}}idLote") == "123"
    assert lote.find(f"{{{NFE_NS}}}evento/{{{DS_NS}}}Signature") is not None
