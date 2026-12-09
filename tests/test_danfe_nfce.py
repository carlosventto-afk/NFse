"""DANFE NFC-e em bobina de 80 mm, montado a partir do XML autorizado (nfeProc)."""
from decimal import Decimal as D
from io import BytesIO

from pypdf import PdfReader
from reportlab.lib.units import mm

from app.danfe_nfce import gerar_danfe_nfce
from nfe_core import build_nfe_xml, montar_proc, sign_nfe
from tests.nfe_dados import item
from tests.test_nfce_core import _nfce
from tests.test_nfse_core_signer import _pfx_teste_base64

_PROT = (
    '<protNFe xmlns="http://www.portalfiscal.inf.br/nfe" versao="4.00"><infProt><tpAmb>{amb}</tpAmb>'
    "<verAplic>SVRS</verAplic><chNFe>{chave}</chNFe><dhRecbto>2026-12-08T10:15:30-03:00</dhRecbto>"
    "<nProt>316260000024085</nProt><digVal>x</digVal><cStat>100</cStat>"
    "<xMotivo>Autorizado o uso da NF-e</xMotivo></infProt></protNFe>"
)


def _proc(**sobrescritos) -> bytes:
    dados = _nfce(**sobrescritos)
    assinado = sign_nfe(build_nfe_xml(dados), _pfx_teste_base64(), "senha123")
    chave = assinado.split(b'Id="NFe')[1][:44].decode()
    return montar_proc("nfeProc", assinado, _PROT.format(amb=dados.tp_amb, chave=chave).encode(), "4.00")


def _ler(pdf: bytes) -> tuple[PdfReader, str]:
    leitor = PdfReader(BytesIO(pdf))
    texto = "\n".join(p.extract_text() for p in leitor.pages)
    return leitor, " ".join(texto.split())


def test_cupom_tem_80_mm_de_largura_e_uma_unica_pagina():
    leitor, _ = _ler(gerar_danfe_nfce(_proc()))
    assert len(leitor.pages) == 1
    assert abs(float(leitor.pages[0].mediabox.width) - 80 * mm) < 0.5


def test_cupom_traz_as_divisoes_do_manual_do_danfe_nfce():
    proc = _proc(tp_amb=2, informacoes_complementares="ICMS monofasico cobrado anteriormente")
    _, texto = _ler(gerar_danfe_nfce(proc))
    for esperado in (
        "Lavanderia Exemplo Ltda", "CNPJ 12.345.678/0001-99",
        "Documento Auxiliar da Nota Fiscal de Consumidor Eletrônica",
        "Qtde. total de itens", "Valor total R$", "Valor a pagar R$", "Dinheiro",
        "Consulte pela Chave de Acesso em", "CONSUMIDOR NÃO IDENTIFICADO",
        "Protocolo de autorização: 316260000024085", "Data de autorização: 08/12/2026 10:15:30",
        "EMITIDA EM AMBIENTE DE HOMOLOGAÇÃO - SEM VALOR FISCAL",
        "ICMS monofasico cobrado anteriormente",
    ):
        assert esperado in texto, esperado


def test_chave_sai_em_blocos_de_4_digitos_e_numero_com_9_digitos():
    proc = _proc()
    chave = proc.split(b'Id="NFe')[1][:44].decode()
    _, texto = _ler(gerar_danfe_nfce(proc))
    assert " ".join(chave[i:i + 4] for i in range(0, 44, 4)) in texto
    assert "NFC-e nº 000000042 Série 001" in texto


def test_producao_nao_tem_aviso_de_homologacao():
    _, texto = _ler(gerar_danfe_nfce(_proc(tp_amb=1)))
    assert "HOMOLOGAÇÃO" not in texto


def test_consumidor_identificado_mostra_cpf_mascarado_e_nome():
    _, texto = _ler(gerar_danfe_nfce(_proc(tp_amb=1, dest_cpf_cnpj="52998224725", dest_nome="Fulano de Tal")))
    assert "CONSUMIDOR CPF: 529.982.247-25 Fulano de Tal" in texto


def test_cupom_cresce_com_a_quantidade_de_itens():
    um = PdfReader(BytesIO(gerar_danfe_nfce(_proc()))).pages[0].mediabox.height
    itens = [item(n_item=n, c_prod=f"SKU{n}", descricao=f"Produto {n}") for n in range(1, 11)]
    dez = PdfReader(BytesIO(gerar_danfe_nfce(_proc(itens=itens)))).pages[0].mediabox.height
    assert dez > um


def test_descricao_longa_quebra_linha_em_vez_de_vazar():
    longa = "GLP GAS LIQUEFEITO DE PETROLEO BOTIJAO P13 COM VASILHAME DE TROCA ENTREGA"
    # produção: em homologação a SEFAZ exige outro texto no 1º item
    _, texto = _ler(gerar_danfe_nfce(_proc(tp_amb=1, itens=[item(descricao=longa)])))
    assert "VASILHAME" in texto
