import csv
import io
from datetime import date, datetime
from decimal import Decimal

import openpyxl
import pytest

from app.adapters.stone_vendas import CabecalhoInvalidoError, parsear_relatorio_stone

# Layout atual do relatorio de vendas da Stone (exportacao de nov/2026),
# com a acentuacao de verdade -- o arquivo real vem assim tanto no .xlsx
# quanto no .csv (UTF-8 com BOM, separado por ponto-e-virgula).
CABECALHO_NOVO = (
    "CNPJ", "LOJA", "APELIDO DA LOJA", "IDENTIFICADOR DO PEDIDO",
    "IDENTIFICADOR DA COBRANÇA", "IDENTIFICADOR DA TRANSAÇÃO",
    "DATA DA AUTORIZAÇÃO", "CÓDIGO DE AUTORIZAÇÃO",
    "STATUS DO ANTIFRAUDE", "DATA DE CAPTURA", "MEIO DE CAPTURA",
    "NÚMERO DE SÉRIE", "NÚMERO DO CARTÃO", "FORMA DE PAGAMENTO",
    "BANDEIRA", "NÚMERO DE PARCELAS", "VALOR BRUTO", "VALOR ESTORNADO",
    "VALOR BRUTO ATUALIZADO", "DESCONTO DE VENDA", "DESCONTO DE ANTECIPAÇÃO",
    "DESCONTO UNIFICADO", "VALOR LÍQUIDO", "ADQUIRENTE",
    "ÚLTIMO STATUS", "DATA DO ÚLTIMO STATUS",
)

# Layout anterior (exportacao de jul/2026), que chegava com a acentuacao
# corrompida pela propria Stone -- ainda e aceito porque planilhas antigas
# continuam sendo reprocessadas (ver scripts/preencher_dados_stone_xlsx.py).
CABECALHO_ANTIGO = (
    "DOCUMENTO", "STONECODE", "DATA DA VENDA", "BANDEIRA", "PRODUTO", "STONE ID",
    "N DE PARCELAS", "VALOR BRUTO", "ULTIMO STATUS", "DATA DO ULTIMO STATUS",
    "C�DIGO DE AUTORIZA��O",
)

CREDITO_NOVO = (
    "49055093000140", "pp_03h9jamwt2gumddxljv1rapth", "LBLAVANDERIA", "",
    "43463925739094", "", "30/11/2026 20:34", "UL7DED", "", "30/11/2026 20:34",
    "POS", "PB09246U71859", "499817******1134", "Credito", "Visa", "1",
    "27,980000", "0,000000", "27,980000", "0,000000", "0,000000", "-0,506437",
    "27,480000", "", "Aprovada", "30/11/2026 20:34",
)

DEBITO_PRE_PAGO_NOVO = (
    "49055093000140", "pp_03h9jamwt2gumddxljv1rapth", "LBLAVANDERIA", "",
    "43562076374975", "", "30/11/2026 22:27", "VABDLZ", "", "30/11/2026 22:27",
    "POS", "PB09246U71859", "417402******9609", "Debito Pre-pago", "Visa", "1",
    "13,990000", "0,000000", "13,990000", "0,000000", "0,000000", "-0,174874",
    "13,820000", "", "Aprovada", "30/11/2026 22:27",
)

PIX_NOVO = (
    "49055093000140", "", "", "", "B43562bkEHGvxFS5LARTZfEE8ui",
    "E00360305202612010002c347dbb609a", "30/11/2026 21:02", "", "",
    "30/11/2026 21:02", "POS", "PB0921B379315", "", "Pix QRcode", "", "",
    "13,990000", "0,000000", "13,990000", "0,200000", "0,000000", "0,000000",
    "13,790000", "", "Aprovada", "30/11/2026 21:02",
)


def _xlsx(cabecalho: tuple, *linhas: tuple) -> bytes:
    planilha = openpyxl.Workbook()
    aba = planilha.active
    aba.append(cabecalho)
    for linha in linhas:
        aba.append(linha)
    buffer = io.BytesIO()
    planilha.save(buffer)
    return buffer.getvalue()


def _csv(cabecalho: tuple, *linhas: tuple, encoding: str = "utf-8-sig") -> bytes:
    texto = "\r\n".join(";".join(celulas) for celulas in (cabecalho, *linhas)) + "\r\n"
    return texto.encode(encoding)


def test_parseia_xlsx_do_layout_novo_e_deriva_tipo_produto():
    conteudo = _xlsx(CABECALHO_NOVO, CREDITO_NOVO, DEBITO_PRE_PAGO_NOVO, PIX_NOVO)

    resultado = parsear_relatorio_stone(conteudo)

    assert resultado.ignoradas == {
        "status_nao_aprovado": 0, "totalmente_estornada": 0, "linha_invalida": 0,
    }
    assert len(resultado.notas) == 3

    credito, debito, pix = resultado.notas
    assert credito.stone_charge_id == "43463925739094"
    assert credito.produto == "Credito"
    assert credito.tipo_produto == "Credito"
    assert credito.bandeira == "Visa"
    assert credito.codigo_autorizacao == "UL7DED"
    assert credito.data_da_venda == datetime(2026, 11, 30, 20, 34)
    assert credito.data_vencimento == date(2026, 11, 30)
    assert credito.data_ultimo_status == datetime(2026, 11, 30, 20, 34)
    assert credito.valor == Decimal("27.98")

    assert debito.produto == "Debito Pre-pago"
    assert debito.tipo_produto == "Debito"

    assert pix.stone_charge_id == "B43562bkEHGvxFS5LARTZfEE8ui"
    assert pix.produto == "Pix QRcode"
    assert pix.tipo_produto == "PIX"
    assert pix.bandeira is None
    assert pix.codigo_autorizacao is None


def test_parseia_csv_do_layout_novo_igual_ao_xlsx():
    notas_csv = parsear_relatorio_stone(
        _csv(CABECALHO_NOVO, CREDITO_NOVO, DEBITO_PRE_PAGO_NOVO, PIX_NOVO)
    ).notas
    notas_xlsx = parsear_relatorio_stone(
        _xlsx(CABECALHO_NOVO, CREDITO_NOVO, DEBITO_PRE_PAGO_NOVO, PIX_NOVO)
    ).notas

    assert notas_csv == notas_xlsx


def test_parseia_csv_sem_bom_em_cp1252():
    conteudo = _csv(CABECALHO_NOVO, CREDITO_NOVO, encoding="cp1252")

    resultado = parsear_relatorio_stone(conteudo)

    assert len(resultado.notas) == 1
    assert resultado.notas[0].codigo_autorizacao == "UL7DED"


def test_codigo_autorizacao_nao_e_confundido_com_data_da_autorizacao():
    # Os dois cabecalhos contem "AUTORIZA" depois de normalizados; pegar o
    # primeiro que casa gravaria a data no campo do codigo.
    resultado = parsear_relatorio_stone(_csv(CABECALHO_NOVO, CREDITO_NOVO))

    assert resultado.notas[0].codigo_autorizacao == "UL7DED"


def test_parseia_xlsx_do_layout_antigo():
    conteudo = _xlsx(
        CABECALHO_ANTIGO,
        ("49055093000140", "477557478", "30/07/2026 20:30", "Visa", "Credito",
         "31263373356039", "1", "27,980000", "Aprovada", "30/07/2026 20:30", "QS9B9I"),
        ("49055093000140", "", "30/07/2026 21:10", "", "Pix QRcode",
         "E20855875202608010010JRP9QI2JJDR", "", "13,990000", "Aprovada",
         "30/07/2026 21:10", ""),
    )

    resultado = parsear_relatorio_stone(conteudo)

    assert len(resultado.notas) == 2
    credito, pix = resultado.notas
    assert credito.stone_charge_id == "31263373356039"
    assert credito.codigo_autorizacao == "QS9B9I"
    assert credito.data_da_venda == datetime(2026, 7, 30, 20, 30)
    assert pix.tipo_produto == "PIX"
    assert pix.codigo_autorizacao is None


def test_ignora_linha_com_status_diferente_de_aprovada():
    negada = (*CREDITO_NOVO[:24], "Negada", CREDITO_NOVO[25])
    conteudo = _csv(CABECALHO_NOVO, negada)

    resultado = parsear_relatorio_stone(conteudo)

    assert resultado.notas == []
    assert resultado.ignoradas["status_nao_aprovado"] == 1


def test_ignora_linha_invalida_sem_travar_o_arquivo_inteiro():
    sem_data = (*CREDITO_NOVO[:6], "data-invalida", *CREDITO_NOVO[7:])
    conteudo = _csv(CABECALHO_NOVO, sem_data, DEBITO_PRE_PAGO_NOVO)

    resultado = parsear_relatorio_stone(conteudo)

    assert len(resultado.notas) == 1
    assert resultado.ignoradas["linha_invalida"] == 1


def test_ignora_linha_em_branco_no_fim_do_csv():
    conteudo = _csv(CABECALHO_NOVO, CREDITO_NOVO) + b";;;\r\n"

    resultado = parsear_relatorio_stone(conteudo)

    assert len(resultado.notas) == 1
    assert resultado.ignoradas == {
        "status_nao_aprovado": 0, "totalmente_estornada": 0, "linha_invalida": 0,
    }


def test_parseia_xlsx_com_celulas_de_data_tipadas():
    # Dependendo de como a planilha e salva, o openpyxl devolve datetime em
    # vez da string "30/11/2026 20:34".
    linha = (
        *CREDITO_NOVO[:6], datetime(2026, 11, 30, 20, 34), *CREDITO_NOVO[7:25],
        datetime(2026, 11, 30, 20, 34),
    )
    conteudo = _xlsx(CABECALHO_NOVO, linha)

    resultado = parsear_relatorio_stone(conteudo)

    assert resultado.notas[0].data_da_venda == datetime(2026, 11, 30, 20, 34)
    assert resultado.notas[0].data_ultimo_status == datetime(2026, 11, 30, 20, 34)


def test_parseia_valor_com_separador_de_milhar():
    linha = (*CREDITO_NOVO[:16], "1.234,56", "0,000000", "1.234,56", *CREDITO_NOVO[19:])
    conteudo = _csv(CABECALHO_NOVO, linha)

    resultado = parsear_relatorio_stone(conteudo)

    assert resultado.notas[0].valor == Decimal("1234.56")


def test_parseia_csv_separado_por_virgula():
    # A Stone exporta com ponto-e-virgula, mas o separador e detectado pelo
    # cabecalho -- uma exportacao com virgula (valores entre aspas, porque o
    # decimal brasileiro usa virgula) tambem e lida.
    buffer = io.StringIO()
    escritor = csv.writer(buffer, delimiter=",", quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    escritor.writerow(CABECALHO_NOVO)
    escritor.writerow(CREDITO_NOVO)
    conteudo = buffer.getvalue().encode("utf-8-sig")

    resultado = parsear_relatorio_stone(conteudo)

    assert len(resultado.notas) == 1
    assert resultado.notas[0].stone_charge_id == "43463925739094"


def test_xlsx_sem_coluna_obrigatoria_levanta_erro():
    conteudo = _xlsx(("DOCUMENTO", "OUTRA COLUNA"), ("x", "y"))

    with pytest.raises(CabecalhoInvalidoError):
        parsear_relatorio_stone(conteudo)


def test_csv_sem_coluna_obrigatoria_levanta_erro():
    conteudo = _csv(("CNPJ", "OUTRA COLUNA"), ("x", "y"))

    with pytest.raises(CabecalhoInvalidoError):
        parsear_relatorio_stone(conteudo)


def test_csv_vazio_levanta_erro():
    with pytest.raises(CabecalhoInvalidoError):
        parsear_relatorio_stone(b"")


def test_arquivo_de_outro_tipo_diz_que_nao_e_planilha():
    with pytest.raises(CabecalhoInvalidoError, match="nao e um .xlsx nem um .csv"):
        parsear_relatorio_stone(b"%PDF-1.4\n%\xc7\xec\x8f\xa2\nisso nao e planilha")


def test_guarda_o_identificador_da_transacao_quando_existe():
    # O Pix traz, alem do IDENTIFICADOR DA COBRANCA, o E2E na coluna
    # IDENTIFICADOR DA TRANSACAO -- que era o que o layout antigo gravava
    # como STONE ID. Guardar os dois e o que permite nao duplicar uma venda
    # ja importada pelo layout antigo (ver _processar_csv).
    resultado = parsear_relatorio_stone(_csv(CABECALHO_NOVO, PIX_NOVO, CREDITO_NOVO))

    pix, credito = resultado.notas
    assert pix.stone_transacao_id == "E00360305202612010002c347dbb609a"
    assert credito.stone_transacao_id is None


def test_layout_antigo_nao_tem_identificador_da_transacao():
    conteudo = _xlsx(
        CABECALHO_ANTIGO,
        ("49055093000140", "", "30/07/2026 21:10", "", "Pix QRcode",
         "E20855875202608010010JRP9QI2JJDR", "", "13,990000", "Aprovada",
         "30/07/2026 21:10", ""),
    )

    resultado = parsear_relatorio_stone(conteudo)

    assert resultado.notas[0].stone_transacao_id is None


def test_usa_valor_bruto_atualizado_quando_houve_estorno_parcial():
    # VALOR BRUTO 27,98 com 10,00 estornados -> a nota tem que sair pelo que
    # sobrou (17,98), senao o faturamento declarado fica maior que o recebido.
    linha = (*CREDITO_NOVO[:17], "10,000000", "17,980000", *CREDITO_NOVO[19:])
    conteudo = _csv(CABECALHO_NOVO, linha)

    resultado = parsear_relatorio_stone(conteudo)

    assert resultado.notas[0].valor == Decimal("17.98")


def test_ignora_venda_totalmente_estornada():
    linha = (*CREDITO_NOVO[:17], "27,980000", "0,000000", *CREDITO_NOVO[19:])
    conteudo = _csv(CABECALHO_NOVO, linha, DEBITO_PRE_PAGO_NOVO)

    resultado = parsear_relatorio_stone(conteudo)

    assert len(resultado.notas) == 1
    assert resultado.notas[0].stone_charge_id == DEBITO_PRE_PAGO_NOVO[4]
    assert resultado.ignoradas["totalmente_estornada"] == 1
    assert resultado.ignoradas["linha_invalida"] == 0


def test_layout_antigo_usa_valor_bruto_por_nao_ter_valor_atualizado():
    conteudo = _xlsx(
        CABECALHO_ANTIGO,
        ("49055093000140", "477557478", "30/07/2026 20:30", "Visa", "Credito",
         "31263373356039", "1", "27,980000", "Aprovada", "30/07/2026 20:30", "QS9B9I"),
    )

    resultado = parsear_relatorio_stone(conteudo)

    assert resultado.notas[0].valor == Decimal("27.98")
