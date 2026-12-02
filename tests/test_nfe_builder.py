import uuid
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from app.adapters.nfe_builder import ItemPedido, montar_nfe_data
from app.models import AmbienteEnum, Cliente, Empresa, Produto


def _empresa(crt: int = 3, uf: str = "PA") -> Empresa:
    return Empresa(
        cnpj="12345678000199", municipio_ibge="1501402",
        op_simp_nac=3 if crt == 3 else 1, codigo_tributacao="141001",
        descricao_servico_padrao="Venda de mercadoria", ambiente=AmbienteEnum.homologacao,
        certificado_pfx_cifrado="x", certificado_senha_cifrada="x",
        certificado_valido_ate=datetime.now(timezone.utc), webhook_token_hash="x",
        inscricao_estadual="123456789", crt=crt, uf=uf,
    )


def _cliente(uf: str = "PA", inscricao_estadual: str | None = None) -> Cliente:
    return Cliente(
        empresa_id=uuid.uuid4(), cpf_cnpj="98765432100", nome="Cliente Teste", uf=uf,
        inscricao_estadual=inscricao_estadual,
    )


def _produto(
    eh_substituicao_tributaria: bool = False,
    cst_icms: str | None = "020",
    csosn_icms: str | None = None,
) -> Produto:
    return Produto(
        id=uuid.uuid4(), empresa_id=uuid.uuid4(), codigo_interno="SKU1",
        descricao="Produto Teste", ncm="12345678", cfop_padrao="5102", unidade="UN",
        cst_icms=cst_icms, csosn_icms=csosn_icms, valor_unitario_padrao=Decimal("10.00"),
        eh_substituicao_tributaria=eh_substituicao_tributaria,
    )


empresa = _empresa()
cliente = _cliente()


def test_monta_nfe_data_produto_com_substituicao_tributaria_levanta_erro():
    produto = _produto(eh_substituicao_tributaria=True)
    with pytest.raises(ValueError, match="Substituicao Tributaria"):
        montar_nfe_data(
            empresa, cliente, "1", 1, {produto.id: produto},
            [ItemPedido(produto_id=produto.id, quantidade=Decimal("1"), valor_unitario_override=None)],
        )


@pytest.mark.parametrize("crt,cst_icms,csosn_icms", [(1, None, "101"), (3, "020", None)])
def test_monta_nfe_data_usa_crt_da_empresa_pra_escolher_cst_ou_csosn(crt, cst_icms, csosn_icms):
    empresa = _empresa(crt=crt)
    produto = _produto(csosn_icms=csosn_icms, cst_icms=cst_icms)
    data = montar_nfe_data(
        empresa, cliente, "1", 1, {produto.id: produto},
        [ItemPedido(produto_id=produto.id, quantidade=Decimal("1"), valor_unitario_override=None)],
    )
    assert data.itens[0].csosn_icms == csosn_icms
    assert data.itens[0].cst_icms == cst_icms


def test_monta_nfe_data_mapeia_campos_de_empresa_cliente_e_item():
    produto = _produto()
    data = montar_nfe_data(
        empresa, cliente, "7", 42, {produto.id: produto},
        [ItemPedido(produto_id=produto.id, quantidade=Decimal("3"), valor_unitario_override=None)],
    )

    assert data.tp_amb == 2  # homologacao
    assert data.c_uf_emit == "15"  # 2 primeiros digitos do municipio_ibge (Belem/PA)
    assert data.serie == "7"
    assert data.numero == 42
    assert data.emit_cnpj == "12345678000199"
    assert data.emit_ie == "123456789"
    assert data.emit_crt == 3
    assert data.emit_uf == "PA"
    assert data.dest_cpf_cnpj == "98765432100"
    assert data.dest_nome == "Cliente Teste"
    assert data.dest_uf == "PA"

    item = data.itens[0]
    assert item.n_item == 1
    assert item.c_prod == "SKU1"
    assert item.ncm == "12345678"
    assert item.cfop == "5102"
    assert item.unidade == "UN"
    assert item.quantidade == Decimal("3")
    assert item.valor_unitario == Decimal("10.00")
    assert item.valor_total == Decimal("30.00")
    # venda interna (mesma UF emitente/destinatario) -- sem partilha de ICMS
    assert item.valor_icms_uf_destino is None
    assert item.valor_fcp is None


def test_monta_nfe_data_usa_valor_unitario_override_quando_informado():
    produto = _produto()
    data = montar_nfe_data(
        empresa, cliente, "1", 1, {produto.id: produto},
        [ItemPedido(produto_id=produto.id, quantidade=Decimal("2"), valor_unitario_override=Decimal("25.00"))],
    )

    item = data.itens[0]
    assert item.valor_unitario == Decimal("25.00")
    assert item.valor_total == Decimal("50.00")


def test_monta_nfe_data_interestadual_usa_aliquota_interna_informada():
    empresa_pa = _empresa(uf="PA")
    cliente_sp = _cliente(uf="SP")
    produto = _produto()
    data = montar_nfe_data(
        empresa_pa, cliente_sp, "1", 1, {produto.id: produto},
        [ItemPedido(produto_id=produto.id, quantidade=Decimal("1"), valor_unitario_override=None,
                     aliquota_interna_destino=Decimal("18.00"))],
    )
    item = data.itens[0]
    assert item.valor_icms_uf_destino is not None
    assert item.valor_icms_uf_destino > 0


def test_monta_nfe_data_interestadual_sem_aliquota_interna_levanta_erro():
    empresa_pa = _empresa(uf="PA")
    cliente_sp = _cliente(uf="SP")
    produto = _produto()
    with pytest.raises(ValueError, match="aliquota interna"):
        montar_nfe_data(
            empresa_pa, cliente_sp, "1", 1, {produto.id: produto},
            [ItemPedido(produto_id=produto.id, quantidade=Decimal("1"), valor_unitario_override=None)],
        )


def test_monta_nfe_data_interestadual_para_contribuinte_sem_partilha_nem_aliquota_interna():
    # B2B interestadual (cliente com IE): sem DIFAL, entao aliquota interna do
    # destino nao e exigida; ICMS sai a aliquota interestadual (PA->SP = 12%).
    empresa_pa = _empresa(uf="PA")
    cliente_sp = _cliente(uf="SP", inscricao_estadual="123456789")
    produto = _produto()
    data = montar_nfe_data(
        empresa_pa, cliente_sp, "1", 1, {produto.id: produto},
        [ItemPedido(produto_id=produto.id, quantidade=Decimal("1"), valor_unitario_override=None)],
    )
    item = data.itens[0]
    assert data.dest_ie == "123456789"
    assert item.base_icms == Decimal("10.00")
    assert item.valor_icms == Decimal("1.20")
    assert item.valor_icms_uf_remetente is None
    assert item.valor_icms_uf_destino is None
    assert item.valor_fcp is None


@pytest.mark.parametrize("ie_vazia", ["", "   "])
def test_monta_nfe_data_ie_vazia_do_cliente_e_tratada_como_nao_contribuinte(ie_vazia):
    # IE em branco nao e IE: mesmo tratamento de None (indIEDest=9, DIFAL),
    # pra o gate do DIFAL e o indFinal/indIEDest do XML nao divergirem.
    empresa_pa = _empresa(uf="PA")
    cliente_sp = _cliente(uf="SP", inscricao_estadual=ie_vazia)
    produto = _produto()
    with pytest.raises(ValueError, match="aliquota interna"):
        montar_nfe_data(
            empresa_pa, cliente_sp, "1", 1, {produto.id: produto},
            [ItemPedido(produto_id=produto.id, quantidade=Decimal("1"), valor_unitario_override=None)],
        )
    data = montar_nfe_data(
        empresa_pa, cliente_sp, "1", 1, {produto.id: produto},
        [ItemPedido(produto_id=produto.id, quantidade=Decimal("1"), valor_unitario_override=None,
                     aliquota_interna_destino=Decimal("18.00"))],
    )
    assert data.dest_ie is None
    assert data.itens[0].valor_icms_uf_destino == Decimal("0.60")


def test_monta_nfe_data_usa_cfop_override_do_item_quando_informado():
    # Venda interestadual do mesmo produto usa 6xxx em vez do 5xxx padrao --
    # o CFOP persistido no item da emissao precisa prevalecer.
    produto = _produto()
    data = montar_nfe_data(
        empresa, cliente, "1", 1, {produto.id: produto},
        [ItemPedido(produto_id=produto.id, quantidade=Decimal("1"), valor_unitario_override=None,
                     cfop_override="6102")],
    )
    assert data.itens[0].cfop == "6102"


def test_monta_nfe_data_sem_cfop_override_usa_cfop_padrao_do_produto():
    produto = _produto()
    data = montar_nfe_data(
        empresa, cliente, "1", 1, {produto.id: produto},
        [ItemPedido(produto_id=produto.id, quantidade=Decimal("1"), valor_unitario_override=None)],
    )
    assert data.itens[0].cfop == "5102"


def test_monta_nfe_data_usa_dh_emi_informado():
    produto = _produto()
    dh_emi = datetime(2026, 9, 15, 13, 30, tzinfo=timezone.utc)
    data = montar_nfe_data(
        empresa, cliente, "1", 1, {produto.id: produto},
        [ItemPedido(produto_id=produto.id, quantidade=Decimal("1"), valor_unitario_override=None)],
        dh_emi=dh_emi,
    )
    assert data.dh_emi == dh_emi


def test_monta_nfe_data_sem_dh_emi_usa_agora():
    produto = _produto()
    antes = datetime.now(timezone.utc)
    data = montar_nfe_data(
        empresa, cliente, "1", 1, {produto.id: produto},
        [ItemPedido(produto_id=produto.id, quantidade=Decimal("1"), valor_unitario_override=None)],
    )
    assert antes <= data.dh_emi <= datetime.now(timezone.utc)


def test_monta_nfe_data_sem_preco_disponivel_levanta_erro():
    produto = _produto()
    produto.valor_unitario_padrao = None
    with pytest.raises(ValueError, match="valor_unitario"):
        montar_nfe_data(
            empresa, cliente, "1", 1, {produto.id: produto},
            [ItemPedido(produto_id=produto.id, quantidade=Decimal("1"), valor_unitario_override=None)],
        )


def _produto_combustivel(cst_icms: str = "61", **overrides) -> Produto:
    produto = _produto(cst_icms=cst_icms)
    produto.codigo_anp = "820101034"
    produto.descricao_anp = "ÓLEO DIESEL B S10 - COMUM"
    produto.percentual_biodiesel = Decimal("15.00")
    produto.aliquota_ad_rem_icms = Decimal("1.0631")
    produto.unidade = "L"
    for campo, valor in overrides.items():
        setattr(produto, campo, valor)
    return produto


def _montar_um_item(produto: Produto, *, emp: Empresa = None, cli: Cliente = None, quantidade="1"):
    return montar_nfe_data(
        emp or empresa, cli or cliente, "1", 1, {produto.id: produto},
        [ItemPedido(
            produto_id=produto.id, quantidade=Decimal(quantidade), valor_unitario_override=None,
        )],
    ).itens[0]


def test_monta_nfe_data_repassa_campos_anp_do_produto():
    item = _montar_um_item(_produto_combustivel())
    assert item.codigo_anp == "820101034"
    assert item.descricao_anp == "ÓLEO DIESEL B S10 - COMUM"
    assert item.percentual_biodiesel == Decimal("15.00")
    # UFCons e a UF do destinatario.
    assert item.uf_consumo == cliente.uf


def test_monta_nfe_data_produto_sem_anp_nao_preenche_campos_de_combustivel():
    item = _montar_um_item(_produto())
    assert item.codigo_anp is None
    assert item.descricao_anp is None
    assert item.uf_consumo is None
    assert item.percentual_biodiesel is None
    assert item.aliquota_ad_rem_icms is None
    assert item.valor_icms_mono is None


@pytest.mark.parametrize("cst", ["02", "61"])
def test_monta_nfe_data_monofasico_calcula_ad_rem_e_zera_icms_normal(cst):
    item = _montar_um_item(_produto_combustivel(cst_icms=cst), quantidade="1000")
    assert item.cst_icms == cst
    assert item.aliquota_ad_rem_icms == Decimal("1.0631")
    # 1000 L x R$ 1,0631 = R$ 1.063,10 (quantidade x ad rem, nao % sobre o valor).
    assert item.valor_icms_mono == Decimal("1063.10")
    assert item.base_icms is None
    assert item.valor_icms is None
    assert item.valor_icms_uf_destino is None
    assert item.valor_icms_uf_remetente is None
    assert item.valor_fcp is None


def test_monta_nfe_data_simples_nacional_mantem_cst_monofasico():
    # Excecao da NT 2023.001: empresa do Simples que vende combustivel usa o
    # CST monofasico, nao o CSOSN.
    produto = _produto_combustivel()
    produto.csosn_icms = "500"
    item = _montar_um_item(produto, emp=_empresa(crt=1))
    assert item.cst_icms == "61"
    assert item.csosn_icms is None


def test_monta_nfe_data_simples_nacional_sem_combustivel_continua_usando_csosn():
    produto = _produto(cst_icms=None, csosn_icms="101")
    item = _montar_um_item(produto, emp=_empresa(crt=1))
    assert item.cst_icms is None
    assert item.csosn_icms == "101"


def test_monta_nfe_data_monofasico_sem_aliquota_ad_rem_levanta_erro():
    produto = _produto_combustivel(aliquota_ad_rem_icms=None)
    with pytest.raises(ValueError, match="aliquota_ad_rem_icms"):
        _montar_um_item(produto)


def test_monta_nfe_data_monofasico_interestadual_para_nao_contribuinte_nao_exige_difal():
    # Venda interestadual p/ nao contribuinte normalmente exige aliquota interna
    # do destino (DIFAL). No monofasico nao ha partilha, entao nao deve exigir.
    item = _montar_um_item(_produto_combustivel(), cli=_cliente(uf="SP"))
    assert item.valor_icms_uf_destino is None
    assert item.valor_icms_mono is not None
