"""Corrigir e reenviar NF-e/NFC-e rejeitada (mesma serie/numero)."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models import EmissaoNfe, ItemEmissaoNfe, StatusEmissao
from tests.apoio import criar_empresa_e_token
from tests.test_emissoes_nfe_endpoint import _criar_cliente, _criar_emissao, _criar_produto, _requisitar

CHAVE = "15261263402300000117550010000000011000000011"


async def _cenario(db_session, **emissao):
    empresa, token = await criar_empresa_e_token(db_session, cnpj="11111111000111", email="a@teste.com")
    cliente = await _criar_cliente(db_session, empresa)
    produto = await _criar_produto(db_session, empresa, valor_unitario_padrao=Decimal("10"))
    dados = dict(
        status=StatusEmissao.rejeitada, serie="1", numero=7, chave_acesso=CHAVE,
        erros='[{"codigo": "778", "titulo": "NCM inexistente"}]', tentativas_reemissao=3,
        proxima_tentativa_em=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    dados.update(emissao)
    nota = await _criar_emissao(db_session, empresa, cliente, **dados)
    db_session.add(ItemEmissaoNfe(
        emissao_nfe_id=nota.id, produto_id=produto.id, quantidade=Decimal("1"),
        valor_unitario=Decimal("10"), valor_total=Decimal("10"), cfop="5102",
    ))
    await db_session.commit()
    return empresa, token, cliente, produto, nota


def _corpo(cliente, produto, **extra):
    corpo = {
        "cliente_id": str(cliente.id),
        "itens": [{"produto_id": str(produto.id), "quantidade": "3", "valor_unitario_override": "12.50"}],
        "forma_pagamento": "01",
    }
    corpo.update(extra)
    return corpo


@pytest.mark.asyncio
async def test_corrigir_rejeitada_troca_itens_e_volta_para_pendente(db_session):
    _empresa, token, cliente, produto, nota = await _cenario(db_session)

    resposta = await _requisitar(db_session, "PUT", f"/api/emissoes-nfe/{nota.id}", token, json=_corpo(cliente, produto))

    assert resposta.status_code == 200, resposta.text
    corpo = resposta.json()
    assert corpo["status"] == "pendente"
    assert corpo["erros"] is None
    assert corpo["proxima_tentativa_em"] is None
    assert corpo["tentativas_reemissao"] == 0
    assert corpo["forma_pagamento"] == "01"
    assert [(i["quantidade"], i["valor_unitario"], i["valor_total"]) for i in corpo["itens"]] == [
        ("3.0000", "12.5000", "37.50"),
    ]
    itens = (await db_session.execute(
        select(ItemEmissaoNfe).where(ItemEmissaoNfe.emissao_nfe_id == nota.id)
    )).scalars().all()
    assert len(itens) == 1


@pytest.mark.asyncio
async def test_corrigir_mantem_serie_numero_e_chave(db_session):
    _empresa, token, cliente, produto, nota = await _cenario(db_session)

    corpo = (await _requisitar(db_session, "PUT", f"/api/emissoes-nfe/{nota.id}", token, json=_corpo(cliente, produto))).json()

    assert (corpo["serie"], corpo["numero"], corpo["chave_acesso"]) == ("1", 7, CHAVE)
    assert len((await db_session.execute(select(EmissaoNfe))).scalars().all()) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [StatusEmissao.autorizada, StatusEmissao.pendente, StatusEmissao.cancelada])
async def test_corrigir_fora_de_rejeitada_devolve_409(db_session, status):
    _empresa, token, cliente, produto, nota = await _cenario(db_session, status=status)

    resposta = await _requisitar(db_session, "PUT", f"/api/emissoes-nfe/{nota.id}", token, json=_corpo(cliente, produto))

    assert resposta.status_code == 409


@pytest.mark.asyncio
async def test_corrigir_denegada_devolve_409(db_session):
    _empresa, token, cliente, produto, nota = await _cenario(db_session, protocolo_autorizacao="115260000000001")

    resposta = await _requisitar(db_session, "PUT", f"/api/emissoes-nfe/{nota.id}", token, json=_corpo(cliente, produto))

    assert resposta.status_code == 409
    assert "denegad" in resposta.json()["detail"].lower()


@pytest.mark.asyncio
async def test_corrigir_nao_troca_modelo(db_session):
    _empresa, token, cliente, produto, nota = await _cenario(db_session)

    resposta = await _requisitar(
        db_session, "PUT", f"/api/emissoes-nfe/{nota.id}", token, json=_corpo(cliente, produto, modelo=65),
    )

    assert resposta.status_code == 422


@pytest.mark.asyncio
async def test_corrigir_produto_de_outra_empresa_404(db_session):
    _empresa, token, cliente, _produto, nota = await _cenario(db_session)
    empresa_b, _ = await criar_empresa_e_token(db_session, cnpj="22222222000122", email="b@teste.com")
    produto_b = await _criar_produto(db_session, empresa_b, codigo_interno="PB", valor_unitario_padrao=Decimal("1"))

    resposta = await _requisitar(db_session, "PUT", f"/api/emissoes-nfe/{nota.id}", token, json=_corpo(cliente, produto_b))

    assert resposta.status_code == 404
    await db_session.refresh(nota)
    assert nota.status == StatusEmissao.rejeitada


@pytest.mark.asyncio
async def test_reenviar_rejeitada_volta_para_pendente_e_zera_agendamento(db_session):
    _empresa, token, _cliente, _produto, nota = await _cenario(db_session)

    resposta = await _requisitar(db_session, "POST", f"/api/emissoes-nfe/{nota.id}/reenviar", token)

    assert resposta.status_code == 200, resposta.text
    corpo = resposta.json()
    assert corpo["status"] == "pendente"
    assert corpo["proxima_tentativa_em"] is None
    assert corpo["tentativas_reemissao"] == 0


@pytest.mark.asyncio
async def test_reenviar_denegada_devolve_409(db_session):
    _empresa, token, _cliente, _produto, nota = await _cenario(db_session, protocolo_autorizacao="115260000000001")

    resposta = await _requisitar(db_session, "POST", f"/api/emissoes-nfe/{nota.id}/reenviar", token)

    assert resposta.status_code == 409


@pytest.mark.asyncio
async def test_obter_emissao_e_de_outra_empresa_404(db_session):
    _empresa, token, _cliente, _produto, nota = await _cenario(db_session)
    _empresa_b, token_b = await criar_empresa_e_token(db_session, cnpj="22222222000122", email="b@teste.com")

    propria = await _requisitar(db_session, "GET", f"/api/emissoes-nfe/{nota.id}", token)
    alheia = await _requisitar(db_session, "GET", f"/api/emissoes-nfe/{nota.id}", token_b)

    assert propria.status_code == 200
    assert propria.json()["numero"] == 7
    assert alheia.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("codigo", ["TRANSPORTE", "CONSULTA_NFE", "CONSULTA_INCONCLUSIVA"])
async def test_corrigir_com_estado_incerto_na_sefaz_devolve_409(db_session, codigo):
    # A SEFAZ pode ja ter autorizado a chave gravada: editar itens agora faria
    # o banco divergir do XML autorizado. So "Reenviar" (consulta antes).
    _empresa, token, cliente, produto, nota = await _cenario(
        db_session, erros=f'[{{"codigo": "{codigo}", "titulo": "timeout"}}]',
    )

    corrigir = await _requisitar(db_session, "PUT", f"/api/emissoes-nfe/{nota.id}", token, json=_corpo(cliente, produto))
    assert corrigir.status_code == 409
    assert "reenviar" in corrigir.json()["detail"].lower()

    reenviar = await _requisitar(db_session, "POST", f"/api/emissoes-nfe/{nota.id}/reenviar", token)
    assert reenviar.status_code == 200


@pytest.mark.asyncio
async def test_corrigir_estado_incerto_sem_chave_e_permitido(db_session):
    # Sem chave gravada nada chegou a ser enviado: nao ha o que divergir.
    _empresa, token, cliente, produto, nota = await _cenario(
        db_session, chave_acesso=None, erros='[{"codigo": "TRANSPORTE", "titulo": "timeout"}]',
    )

    resposta = await _requisitar(db_session, "PUT", f"/api/emissoes-nfe/{nota.id}", token, json=_corpo(cliente, produto))

    assert resposta.status_code == 200


@pytest.mark.asyncio
async def test_corrigir_nfe_criada_ha_mais_de_29_dias_devolve_409(db_session):
    # NF-e mantem o dhEmi da criacao: passados 30 dias a SEFAZ recusa (228).
    _empresa, token, cliente, produto, nota = await _cenario(
        db_session, criado_em=datetime.now(timezone.utc) - timedelta(days=31),
    )

    resposta = await _requisitar(db_session, "PUT", f"/api/emissoes-nfe/{nota.id}", token, json=_corpo(cliente, produto))

    assert resposta.status_code == 409
    assert "30 dias" in resposta.json()["detail"]


@pytest.mark.asyncio
async def test_corrigir_com_forma_cadastrada_atualiza_a_copia(db_session):
    from tests.test_emissoes_nfe_endpoint import _criar_forma
    empresa, token, cliente, produto, nota = await _cenario(db_session)
    forma = await _criar_forma(db_session, empresa)

    resposta = await _requisitar(
        db_session, "PUT", f"/api/emissoes-nfe/{nota.id}", token,
        json=_corpo(cliente, produto, forma_pagamento_id=str(forma.id)),
    )

    assert resposta.status_code == 200, resposta.text
    corpo = resposta.json()
    assert (corpo["forma_pagamento"], corpo["nome_pagamento"], corpo["bandeira_pagamento"]) == (
        "03", "Cartão Stone crédito", "02")
