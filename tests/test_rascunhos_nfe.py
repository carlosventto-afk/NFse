from datetime import datetime
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models import EmissaoNfe, Empresa, PapelUsuario
from tests.apoio import criar_empresa_e_token
from tests.test_emissoes_nfe_endpoint import _criar_cliente, _criar_produto, _requisitar


async def _criar_rascunho(db_session, token, modelo=65, dados=None, resumo="NFC-e · 0 itens"):
    resposta = await _requisitar(
        db_session, "POST", "/api/rascunhos-nfe", token,
        json={"modelo": modelo, "dados": dados if dados is not None else {"itens": []}, "resumo": resumo},
    )
    assert resposta.status_code == 201, resposta.text
    return resposta.json()


# --- CRUD -------------------------------------------------------------------


@pytest.mark.asyncio
async def test_criar_ler_atualizar_e_excluir_rascunho(db_session):
    _empresa, token = await criar_empresa_e_token(db_session)

    criado = await _criar_rascunho(db_session, token)
    assert criado["modelo"] == 65
    assert criado["dados"] == {"itens": []}

    lido = await _requisitar(db_session, "GET", f"/api/rascunhos-nfe/{criado['id']}", token)
    assert lido.status_code == 200
    assert lido.json()["dados"] == {"itens": []}

    novos = {"itens": [{"produto_id": "x", "quantidade": "3"}]}
    atualizado = await _requisitar(
        db_session, "PUT", f"/api/rascunhos-nfe/{criado['id']}", token,
        json={"modelo": 65, "dados": novos, "resumo": "NFC-e · 1 item"},
    )
    assert atualizado.status_code == 200, atualizado.text
    assert atualizado.json()["dados"] == novos
    assert atualizado.json()["resumo"] == "NFC-e · 1 item"
    assert datetime.fromisoformat(atualizado.json()["atualizado_em"]) > datetime.fromisoformat(
        criado["atualizado_em"]
    )

    excluido = await _requisitar(db_session, "DELETE", f"/api/rascunhos-nfe/{criado['id']}", token)
    assert excluido.status_code == 204
    depois = await _requisitar(db_session, "GET", f"/api/rascunhos-nfe/{criado['id']}", token)
    assert depois.status_code == 404


@pytest.mark.asyncio
async def test_lista_filtra_por_modelo_e_traz_quem_salvou(db_session):
    _empresa, token = await criar_empresa_e_token(db_session)
    await _criar_rascunho(db_session, token, modelo=55, resumo="NF-e · 0 itens")
    await _criar_rascunho(db_session, token, modelo=65)

    resposta = await _requisitar(db_session, "GET", "/api/rascunhos-nfe?modelo=65", token)

    assert resposta.status_code == 200
    lista = resposta.json()
    assert len(lista) == 1
    assert lista[0]["modelo"] == 65
    assert lista[0]["atualizado_por_email"] == "op@teste.com"
    assert "dados" not in lista[0]

    todos = await _requisitar(db_session, "GET", "/api/rascunhos-nfe", token)
    assert len(todos.json()) == 2


@pytest.mark.asyncio
async def test_rascunho_de_outra_empresa_e_404(db_session):
    _a, token_a = await criar_empresa_e_token(db_session, cnpj="11111111000111", email="a@teste.com")
    _b, token_b = await criar_empresa_e_token(db_session, cnpj="22222222000122", email="b@teste.com")
    de_a = await _criar_rascunho(db_session, token_a)
    url = f"/api/rascunhos-nfe/{de_a['id']}"

    assert (await _requisitar(db_session, "GET", url, token_b)).status_code == 404
    assert (await _requisitar(
        db_session, "PUT", url, token_b, json={"modelo": 65, "dados": {}, "resumo": "x"},
    )).status_code == 404
    assert (await _requisitar(db_session, "DELETE", url, token_b)).status_code == 404
    assert (await _requisitar(db_session, "GET", "/api/rascunhos-nfe", token_b)).json() == []
    assert (await _requisitar(db_session, "GET", url, token_a)).status_code == 200


@pytest.mark.asyncio
async def test_operador_pode_usar_rascunhos(db_session):
    _empresa, token = await criar_empresa_e_token(db_session, papel=PapelUsuario.operador)
    criado = await _criar_rascunho(db_session, token)
    lista = await _requisitar(db_session, "GET", "/api/rascunhos-nfe", token)
    assert len(lista.json()) == 1
    excluido = await _requisitar(db_session, "DELETE", f"/api/rascunhos-nfe/{criado['id']}", token)
    assert excluido.status_code == 204


@pytest.mark.asyncio
async def test_dados_acima_de_64kb_e_modelo_invalido_sao_recusados(db_session):
    _empresa, token = await criar_empresa_e_token(db_session)

    grande = await _requisitar(
        db_session, "POST", "/api/rascunhos-nfe", token,
        json={"modelo": 65, "dados": {"x": "a" * 70000}, "resumo": "x"},
    )
    assert grande.status_code == 422

    modelo_ruim = await _requisitar(
        db_session, "POST", "/api/rascunhos-nfe", token,
        json={"modelo": 1, "dados": {}, "resumo": "x"},
    )
    assert modelo_ruim.status_code == 422

    sem_resumo = await _requisitar(
        db_session, "POST", "/api/rascunhos-nfe", token,
        json={"modelo": 65, "dados": {}, "resumo": ""},
    )
    assert sem_resumo.status_code == 422

    nao_objeto = await _requisitar(
        db_session, "POST", "/api/rascunhos-nfe", token,
        json={"modelo": 65, "dados": [1, 2], "resumo": "x"},
    )
    assert nao_objeto.status_code == 422


# --- Emissao a partir de rascunho --------------------------------------------


async def _corpo_emissao(db_session, empresa, rascunho_id):
    cliente = await _criar_cliente(db_session, empresa)
    produto = await _criar_produto(db_session, empresa, valor_unitario_padrao=Decimal("10"))
    return {
        "cliente_id": str(cliente.id),
        "itens": [{"produto_id": str(produto.id), "quantidade": "1"}],
        "rascunho_id": rascunho_id,
    }


@pytest.mark.asyncio
async def test_emitir_com_rascunho_apaga_o_rascunho(db_session):
    empresa, token = await criar_empresa_e_token(db_session)
    rascunho = await _criar_rascunho(db_session, token, modelo=55)

    resposta = await _requisitar(
        db_session, "POST", "/api/emissoes-nfe", token,
        json=await _corpo_emissao(db_session, empresa, rascunho["id"]),
    )

    assert resposta.status_code == 201, resposta.text
    depois = await _requisitar(db_session, "GET", f"/api/rascunhos-nfe/{rascunho['id']}", token)
    assert depois.status_code == 404


@pytest.mark.asyncio
async def test_emitir_duas_vezes_do_mesmo_rascunho_da_409_e_nao_cria_segunda_nota(db_session):
    empresa, token = await criar_empresa_e_token(db_session)
    rascunho = await _criar_rascunho(db_session, token, modelo=55)
    corpo = await _corpo_emissao(db_session, empresa, rascunho["id"])

    primeira = await _requisitar(db_session, "POST", "/api/emissoes-nfe", token, json=corpo)
    segunda = await _requisitar(db_session, "POST", "/api/emissoes-nfe", token, json=corpo)

    assert primeira.status_code == 201, primeira.text
    assert segunda.status_code == 409
    detalhe = segunda.json()["detail"]
    assert "rascunho" in detalhe and "Notas NF-e" in detalhe
    emissoes = (await db_session.execute(select(EmissaoNfe))).scalars().all()
    assert len(emissoes) == 1
    await db_session.refresh(empresa)
    assert empresa.proximo_numero_nfe == 2


@pytest.mark.asyncio
async def test_rascunho_de_outra_empresa_na_emissao_da_409(db_session):
    empresa_a, token_a = await criar_empresa_e_token(db_session, cnpj="11111111000111", email="a@teste.com")
    _b, token_b = await criar_empresa_e_token(db_session, cnpj="22222222000122", email="b@teste.com")
    de_b = await _criar_rascunho(db_session, token_b, modelo=55)

    resposta = await _requisitar(
        db_session, "POST", "/api/emissoes-nfe", token_a,
        json=await _corpo_emissao(db_session, empresa_a, de_b["id"]),
    )

    assert resposta.status_code == 409
    assert (await db_session.execute(select(EmissaoNfe))).scalars().all() == []
    ainda_existe = await _requisitar(db_session, "GET", f"/api/rascunhos-nfe/{de_b['id']}", token_b)
    assert ainda_existe.status_code == 200
