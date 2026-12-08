"""Fábricas de NfeData/NfeItemData completos e válidos para os testes de NF-e.

Cada teste sobrescreve só o que interessa (`nfe_data(dest_uf="SP", ...)`),
partindo de uma nota que passa no schema oficial.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal

from nfe_core.nfe import EnderecoNfe, NfeData, NfeItemData, ResponsavelTecnico

ENDERECO_EMITENTE = EnderecoNfe(
    logradouro="Avenida Presidente Vargas", numero="100", bairro="Campina",
    codigo_municipio="1501402", nome_municipio="Belém", uf="PA", cep="66010000",
    telefone="9132220000",
)
ENDERECO_DESTINATARIO = EnderecoNfe(
    logradouro="Travessa Padre Eutíquio", numero="2000", bairro="Batista Campos",
    codigo_municipio="1501402", nome_municipio="Belém", uf="PA", cep="66025000",
)
ENDERECO_SP = EnderecoNfe(
    logradouro="Avenida Paulista", numero="1000", bairro="Bela Vista",
    codigo_municipio="3550308", nome_municipio="São Paulo", uf="SP", cep="01310100",
)


def item(**sobrescritos) -> NfeItemData:
    base = NfeItemData(
        n_item=1, c_prod="SKU1", descricao="Sabão em pó 1kg", ncm="34025000", cfop="5102",
        unidade="UN", quantidade=Decimal("2"), valor_unitario=Decimal("10.00"),
        valor_total=Decimal("20.00"), cst_icms=None, csosn_icms="102",
        base_icms=Decimal("20.00"), valor_icms=None, valor_icms_uf_remetente=None,
        valor_icms_uf_destino=None, valor_fcp=None,
    )
    return replace(base, **sobrescritos)


def nfe_data(**sobrescritos) -> NfeData:
    base = NfeData(
        tp_amb=2, c_uf_emit="15", dh_emi=datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc),
        serie="1", numero=42, emit_cnpj="12345678000199", emit_ie="151234567", emit_crt=1,
        emit_uf="PA", dest_cpf_cnpj="98765432100", dest_nome="Cliente Teste", dest_uf="PA",
        dest_ie=None, itens=[item()],
        emit_razao_social="Lavanderia Exemplo Ltda", emit_endereco=ENDERECO_EMITENTE,
        dest_endereco=ENDERECO_DESTINATARIO, forma_pagamento="17",
        responsavel_tecnico=ResponsavelTecnico(
            cnpj="11222333000181", contato="Suporte", email="suporte@exemplo.com.br", telefone="91999990000",
        ),
    )
    return replace(base, **sobrescritos)
