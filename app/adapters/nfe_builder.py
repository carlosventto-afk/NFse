"""Monta `NfeData` a partir do cadastro (Empresa/Cliente/Produto) e do pedido.

Espelha `app/adapters/dps_builder.py`: funcao pura que le os campos dos
models (sem I/O, sem efeitos colaterais) e monta a dataclass de dominio que
`nfe_core.nfe.build_nfe_xml` espera. ICMS-ST (substituicao tributaria) fica
fora de escopo -- um produto marcado como tal é rejeitado aqui com erro
claro, em vez de gerar um XML fiscalmente incorreto.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from app.adapters.icms import calcular_icms_item
from app.models import AmbienteEnum, Cliente, Empresa, Produto
from nfe_core.nfe import NfeData, NfeItemData

_CENTAVOS = Decimal("0.01")

# CRT (Codigo de Regime Tributario) -- 1=Simples Nacional, 2=Simples Nacional
# com excesso de sublimite: ambos usam CSOSN no item. 3=Regime Normal, usa CST.
_CRT_SIMPLES_NACIONAL = frozenset({1, 2})

# CST de ICMS monofasico sobre combustiveis gerados por nfe_core (02 e 61).
_CST_MONOFASICO = frozenset({"02", "61"})


@dataclass
class ItemPedido:
    produto_id: uuid.UUID
    quantidade: Decimal
    valor_unitario_override: Decimal | None
    # Aliquota interna do ICMS na UF de destino (%), so usada quando a venda
    # e interestadual (empresa.uf != cliente.uf) PARA NAO CONTRIBUINTE (cliente
    # sem IE) -- unico caso de DIFAL; B2B interestadual ignora. O projeto ainda nao tem
    # tabela automatica de aliquota interna por UF (ver app/adapters/icms.py)
    # -- por ora e informada manualmente por quem monta o pedido (equivalente
    # ao "cadastro manual" previsto no design doc da Fase 5). Venda interna
    # ignora este campo. Venda interestadual p/ nao contribuinte sem ele levanta
    # AliquotaInterestadualInvalida (ver calcular_icms_item).
    aliquota_interna_destino: Decimal | None = None
    # CFOP desta emissao (ItemEmissaoNfe.cfop). Um unico Produto.cfop_padrao
    # nao cobre venda interna (5xxx) e interestadual (6xxx) do mesmo produto;
    # sem override cai no padrao do produto.
    cfop_override: str | None = None


def _arredondar(valor: Decimal) -> Decimal:
    return valor.quantize(_CENTAVOS, rounding=ROUND_HALF_UP)


def _ie_do_cliente(cliente: Cliente) -> str | None:
    """IE do destinatario normalizada: em branco vira None (nao contribuinte).

    Fonte unica pro gate do DIFAL (calcular_icms_item) e pro NfeData.dest_ie
    (indIEDest/indFinal no XML) -- os dois precisam concordar sobre quem e
    contribuinte. O valor literal "ISENTO" NAO e tratado aqui (ver caveat em
    app/adapters/icms.py)."""
    ie = (cliente.inscricao_estadual or "").strip()
    return ie or None


def _montar_item(n_item: int, produto: Produto, item: ItemPedido, empresa: Empresa, cliente: Cliente) -> NfeItemData:
    if produto.eh_substituicao_tributaria:
        raise ValueError(
            f"produto '{produto.descricao}' esta marcado com Substituicao Tributaria "
            "(ICMS-ST) -- fora do escopo deste builder, que so trata ICMS normal"
        )

    # Empresa do Simples que vende combustivel monofasico usa o CST (02/61), nao
    # o CSOSN -- excecao da NT 2023.001 a regra de que CRT 1/2 so usa CSOSN.
    eh_monofasico = (produto.cst_icms or "").strip() in _CST_MONOFASICO
    usa_simples_nacional = empresa.crt in _CRT_SIMPLES_NACIONAL and not eh_monofasico
    cst_icms = None if usa_simples_nacional else produto.cst_icms
    csosn_icms = produto.csosn_icms if usa_simples_nacional else None

    valor_unitario = item.valor_unitario_override
    if valor_unitario is None:
        valor_unitario = produto.valor_unitario_padrao
    if valor_unitario is None:
        raise ValueError(
            f"produto '{produto.descricao}' nao tem valor_unitario_padrao cadastrado "
            "e o item do pedido nao informou valor_unitario_override"
        )
    valor_total = _arredondar(item.quantidade * valor_unitario)

    campos_comb = dict(
        codigo_anp=produto.codigo_anp,
        descricao_anp=produto.descricao_anp,
        percentual_biodiesel=produto.percentual_biodiesel,
        # UFCons e a UF onde o combustivel e consumido -- aqui, a do destinatario.
        uf_consumo=cliente.uf if produto.codigo_anp else None,
    )

    if eh_monofasico:
        # ICMS monofasico nao tem vBC/vICMS nem partilha: o imposto e quantidade
        # x aliquota ad rem (R$/litro), nao percentual sobre o valor. Por isso
        # calcular_icms_item nao e chamado aqui.
        if produto.aliquota_ad_rem_icms is None:
            raise ValueError(
                f"produto '{produto.descricao}' tem CST {produto.cst_icms} (ICMS monofasico) "
                "mas nao tem aliquota_ad_rem_icms cadastrada (R$ por litro)"
            )
        return NfeItemData(
            n_item=n_item,
            c_prod=produto.codigo_interno,
            descricao=produto.descricao,
            ncm=produto.ncm,
            cfop=item.cfop_override or produto.cfop_padrao,
            unidade=produto.unidade,
            quantidade=item.quantidade,
            valor_unitario=valor_unitario,
            valor_total=valor_total,
            cst_icms=cst_icms,
            csosn_icms=None,
            base_icms=None,
            valor_icms=None,
            valor_icms_uf_remetente=None,
            valor_icms_uf_destino=None,
            valor_fcp=None,
            aliquota_ad_rem_icms=produto.aliquota_ad_rem_icms,
            valor_icms_mono=_arredondar(item.quantidade * produto.aliquota_ad_rem_icms),
            **campos_comb,
        )

    icms = calcular_icms_item(
        valor_total=valor_total,
        uf_emitente=empresa.uf,
        uf_destino=cliente.uf,
        aliquota_interna_destino=item.aliquota_interna_destino,
        cst_ou_csosn=cst_icms if cst_icms is not None else csosn_icms,
        dest_ie=_ie_do_cliente(cliente),
    )

    return NfeItemData(
        n_item=n_item,
        c_prod=produto.codigo_interno,
        descricao=produto.descricao,
        ncm=produto.ncm,
        cfop=item.cfop_override or produto.cfop_padrao,
        unidade=produto.unidade,
        quantidade=item.quantidade,
        valor_unitario=valor_unitario,
        valor_total=valor_total,
        cst_icms=cst_icms,
        csosn_icms=csosn_icms,
        base_icms=icms.base_icms,
        valor_icms=icms.valor_icms,
        valor_icms_uf_remetente=icms.valor_icms_uf_remetente,
        valor_icms_uf_destino=icms.valor_icms_uf_destino,
        valor_fcp=icms.valor_fcp,
        **campos_comb,
    )


def montar_nfe_data(
    empresa: Empresa,
    cliente: Cliente,
    serie: str,
    numero: int,
    produtos_por_id: dict[uuid.UUID, Produto],
    itens: list[ItemPedido],
    dh_emi: datetime | None = None,
    ambiente: AmbienteEnum | None = None,
) -> NfeData:
    """`dh_emi` entra no AAMM da chave de acesso. O worker passa um instante
    fixo (EmissaoNfe.criado_em) pra chave ser estavel entre retentativas;
    sem ele, usa o agora.

    `ambiente` define o tpAmb do XML. O worker sempre passa o ambiente
    congelado na linha (EmissaoNfe.ambiente) -- o tpAmb precisa bater com a
    SEFAZ para onde a nota vai, mesmo que empresa.ambiente tenha mudado desde
    a primeira montagem. Sem ele, usa o ambiente atual da empresa."""
    if ambiente is None:
        ambiente = empresa.ambiente
    itens_nfe = [
        _montar_item(n_item, produtos_por_id[item.produto_id], item, empresa, cliente)
        for n_item, item in enumerate(itens, start=1)
    ]

    return NfeData(
        tp_amb=1 if ambiente == AmbienteEnum.producao else 2,
        # Codigo IBGE da UF = os 2 primeiros digitos do codigo IBGE do
        # municipio (padrao nacional) -- evita precisar de uma tabela
        # separada UF->codigo so pra isso.
        c_uf_emit=empresa.municipio_ibge[:2],
        dh_emi=dh_emi or datetime.now(timezone.utc),
        serie=serie,
        numero=numero,
        emit_cnpj=empresa.cnpj,
        emit_ie=empresa.inscricao_estadual,
        emit_crt=empresa.crt,
        emit_uf=empresa.uf,
        dest_cpf_cnpj=cliente.cpf_cnpj,
        dest_nome=cliente.nome,
        dest_uf=cliente.uf,
        dest_ie=_ie_do_cliente(cliente),
        itens=itens_nfe,
    )
