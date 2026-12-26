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
from app.municipios import municipio
from nfe_core.nfe import EnderecoNfe, NfeData, NfeItemData, ResponsavelTecnico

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


@dataclass
class DadosOperacao:
    """Escolhas feitas na tela de emissão (gravadas em EmissaoNfe)."""
    natureza_operacao: str = "VENDA DE MERCADORIA"
    indicador_presenca: int = 9
    modalidade_frete: int = 9
    forma_pagamento: str = "17"
    nome_pagamento: str | None = None
    cnpj_credenciadora: str | None = None
    bandeira_pagamento: str | None = None
    informacoes_complementares: str | None = None


def _arredondar(valor: Decimal) -> Decimal:
    return valor.quantize(_CENTAVOS, rounding=ROUND_HALF_UP)


def _percentual(base: Decimal, aliquota: Decimal | None) -> Decimal | None:
    return None if aliquota is None else _arredondar(base * aliquota / Decimal("100"))


def _endereco(dono: str, registro: Empresa | Cliente, telefone: str | None) -> EnderecoNfe:
    """Endereço completo para a NF-e; erro claro dizendo o que falta e onde."""
    faltando = [
        rotulo for rotulo, valor in (
            ("logradouro", registro.logradouro), ("número", registro.numero), ("bairro", registro.bairro),
            ("município (código IBGE)", registro.municipio_ibge),
        ) if not (valor or "").strip()
    ]
    local = "nas configurações da empresa" if dono == "emitente" else f"no cadastro do cliente '{registro.nome}'"
    if faltando:
        raise ValueError(f"endereço do {dono} incompleto: falta {', '.join(faltando)} -- preencha {local}")
    cep = "".join(c for c in (registro.cep or "") if c.isdigit())
    if registro.cep and len(cep) != 8:
        # Sem isto a nota so falha no schema, com mensagem tecnica.
        papel = "destinatário" if dono != "emitente" else dono
        raise ValueError(f"CEP do {papel} deve ter 8 dígitos (está '{registro.cep}') -- corrija {local}")
    achado = municipio(registro.municipio_ibge)
    if achado is None:
        raise ValueError(
            f"código IBGE do município do {dono} não existe: '{registro.municipio_ibge}' -- corrija {local}"
        )
    nome_municipio, uf_municipio = achado
    uf_cadastro = (registro.uf or "").strip().upper()
    if uf_cadastro != uf_municipio:
        raise ValueError(
            f"UF do {dono} ('{uf_cadastro or 'vazia'}') não bate com o município {nome_municipio}/{uf_municipio} "
            f"-- corrija {local}"
        )
    return EnderecoNfe(
        logradouro=registro.logradouro, numero=registro.numero, bairro=registro.bairro,
        complemento=registro.complemento, codigo_municipio=registro.municipio_ibge,
        nome_municipio=nome_municipio, uf=uf_municipio, cep=cep or None, telefone=telefone,
    )


def _pis_cofins(produto: Produto, empresa: Empresa, valor_total: Decimal) -> dict:
    """CST/alíquota/valor de PIS e COFINS do item. Sem cadastro no produto,
    o Simples Nacional usa CST 49 sem valor (recolhe no DAS); o Regime
    Normal precisa do cadastro -- não há alíquota segura para presumir."""
    campos = {}
    for tributo in ("pis", "cofins"):
        cst = (getattr(produto, f"cst_{tributo}") or "").strip()
        aliquota = getattr(produto, f"aliquota_{tributo}")
        if not cst:
            if empresa.crt not in _CRT_SIMPLES_NACIONAL:
                raise ValueError(
                    f"produto '{produto.descricao}' sem CST de {tributo.upper()} cadastrado -- no "
                    "Regime Normal ele é obrigatório (preencha no cadastro do produto)"
                )
            cst, aliquota = "49", None
        campos[f"cst_{tributo}"] = cst
        campos[f"aliquota_{tributo}"] = aliquota
        campos[f"valor_{tributo}"] = _percentual(valor_total, aliquota) or Decimal("0.00")
    return campos


def _ie_do_cliente(cliente: Cliente) -> str | None:
    """IE do destinatario normalizada: em branco vira None (nao contribuinte).

    Fonte unica pro gate do DIFAL (calcular_icms_item) e pro NfeData.dest_ie
    (indIEDest/indFinal no XML) -- os dois precisam concordar sobre quem e
    contribuinte. O valor literal "ISENTO" NAO e tratado aqui (ver caveat em
    app/adapters/icms.py)."""
    ie = (cliente.inscricao_estadual or "").strip()
    return ie or None


def _montar_item(
    n_item: int, produto: Produto, item: ItemPedido, empresa: Empresa, uf_destino: str, ie_destino: str | None,
) -> NfeItemData:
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

    # Botijao vendido em UN e tributado em KG: quantidade tributavel = quantidade x fator.
    quantidade_tributavel = None
    if produto.unidade_tributavel:
        if not produto.fator_unidade_tributavel or produto.fator_unidade_tributavel <= 0:
            raise ValueError(
                f"produto '{produto.descricao}' tem unidade tributavel {produto.unidade_tributavel} "
                "mas nao tem a quantidade por unidade de venda cadastrada"
            )
        quantidade_tributavel = (item.quantidade * produto.fator_unidade_tributavel).quantize(Decimal("0.0001"))

    campos_comb = dict(
        cest=produto.cest,
        unidade_tributavel=produto.unidade_tributavel or None,
        quantidade_tributavel=quantidade_tributavel,
        codigo_anp=produto.codigo_anp,
        descricao_anp=produto.descricao_anp,
        percentual_biodiesel=produto.percentual_biodiesel,
        # UFCons e a UF onde o combustivel e consumido -- aqui, a do destinatario.
        uf_consumo=uf_destino if produto.codigo_anp else None,
        origem=produto.origem or 0,
        gtin=produto.gtin,
        **_pis_cofins(produto, empresa, valor_total),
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
            valor_icms_mono=_arredondar(
                (quantidade_tributavel or item.quantidade) * produto.aliquota_ad_rem_icms
            ),
            **campos_comb,
        )

    # Venda interna: a alíquota é a interna do próprio estado (cadastro do
    # produto; o pedido pode informar no item). Interestadual: o item informa
    # a interna do DESTINO, usada só na partilha (DIFAL).
    interna = (empresa.uf or "").strip().upper() == (uf_destino or "").strip().upper()
    aliquota_informada = item.aliquota_interna_destino
    if interna and aliquota_informada is None:
        aliquota_informada = produto.aliquota_icms
    icms = calcular_icms_item(
        valor_total=valor_total,
        uf_emitente=empresa.uf,
        uf_destino=uf_destino,
        aliquota_interna_destino=aliquota_informada,
        cst_ou_csosn=cst_icms if cst_icms is not None else csosn_icms,
        dest_ie=ie_destino,
    )
    credito_sn = {}
    if (csosn_icms or "").strip() == "101":
        credito_sn = dict(
            aliquota_credito_sn=empresa.aliquota_credito_sn,
            valor_credito_sn=_percentual(valor_total, empresa.aliquota_credito_sn),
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
        aliquota_icms=icms.aliquota_icms,
        aliquota_interestadual=icms.aliquota_interestadual,
        aliquota_interna_destino=icms.aliquota_interna_destino,
        **credito_sn,
        **campos_comb,
    )


def montar_nfe_data(
    empresa: Empresa,
    cliente: Cliente | None,
    serie: str,
    numero: int,
    produtos_por_id: dict[uuid.UUID, Produto],
    itens: list[ItemPedido],
    dh_emi: datetime | None = None,
    ambiente: AmbienteEnum | None = None,
    operacao: DadosOperacao | None = None,
    responsavel_tecnico: ResponsavelTecnico | None = None,
    modelo: int = 55,
    csc: str | None = None,
) -> NfeData:
    """`dh_emi` entra no AAMM da chave de acesso. O worker passa um instante
    fixo (EmissaoNfe.criado_em) pra chave ser estavel entre retentativas;
    sem ele, usa o agora.

    `ambiente` define o tpAmb do XML. O worker sempre passa o ambiente
    congelado na linha (EmissaoNfe.ambiente) -- o tpAmb precisa bater com a
    SEFAZ para onde a nota vai, mesmo que o ambiente da empresa tenha mudado desde
    a primeira montagem. Sem ele, usa o ambiente atual da empresa.

    NFC-e (`modelo=65`): `cliente` é opcional (consumidor não identificado),
    o endereço dele não é exigido e `csc` (já decifrado) entra no QR Code."""
    if ambiente is None:
        ambiente = empresa.ambiente_do_modelo(modelo)
    operacao = operacao or DadosOperacao()
    if not (empresa.razao_social or "").strip():
        raise ValueError("razão social da empresa não preenchida -- preencha nas configurações da empresa")
    if not (empresa.inscricao_estadual or "").strip():
        raise ValueError(
            "inscrição estadual da empresa não preenchida -- é obrigatória para emitir NF-e "
            "(preencha nas configurações da empresa)"
        )
    nfce = modelo == 65
    if cliente is None and not nfce:
        raise ValueError("NF-e exige o cliente (destinatário); sem cliente, emita NFC-e")
    endereco_emitente = _endereco("emitente", empresa, empresa.telefone)
    # NFC-e: venda dentro do estado ao consumidor final; endereço não é exigido.
    endereco_destinatario = None if nfce else _endereco("destinatário", cliente, cliente.telefone)
    uf_destino = empresa.uf if nfce else cliente.uf
    ie_destino = None if nfce else _ie_do_cliente(cliente)
    itens_nfe = [
        _montar_item(n_item, produtos_por_id[item.produto_id], item, empresa, uf_destino, ie_destino)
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
        dest_cpf_cnpj=cliente.cpf_cnpj if cliente else "",
        dest_nome=cliente.nome if cliente else "",
        dest_uf=uf_destino,
        dest_ie=ie_destino,
        itens=itens_nfe,
        emit_razao_social=empresa.razao_social,
        emit_nome_fantasia=empresa.nome_fantasia,
        emit_endereco=endereco_emitente,
        dest_endereco=endereco_destinatario,
        dest_email=cliente.email if cliente else None,
        nat_op=operacao.natureza_operacao,
        ind_pres=operacao.indicador_presenca,
        mod_frete=operacao.modalidade_frete,
        forma_pagamento=operacao.forma_pagamento,
        pag_nome=operacao.nome_pagamento,
        pag_cnpj_credenciadora=operacao.cnpj_credenciadora,
        pag_bandeira=operacao.bandeira_pagamento,
        informacoes_complementares=operacao.informacoes_complementares,
        responsavel_tecnico=responsavel_tecnico,
        modelo=modelo,
        id_csc=empresa.nfce_id_csc if nfce else None,
        csc=csc if nfce else None,
    )
