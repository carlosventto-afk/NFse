import functools

import pytest
from httpx import ASGITransport, AsyncClient

from app.db import get_db
from app.main import app
from tests.apoio import criar_empresa_e_token

CARTAO = {"nome": "Cartão Stone crédito", "codigo_tpag": "03",
          "cnpj_credenciadora": "11222333000181", "bandeira": "02"}


async def _yield_session(session):
    yield session


@pytest.fixture
async def api(db_session):
    app.dependency_overrides[get_db] = functools.partial(_yield_session, db_session)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_empresa_nova_recebe_os_padroes_sem_duplicar(api, db_session):
    _empresa, token = await criar_empresa_e_token(db_session)
    primeira = (await api.get("/api/formas-pagamento", headers=_auth(token))).json()
    segunda = (await api.get("/api/formas-pagamento", headers=_auth(token))).json()
    assert len(primeira) == len(segunda) == 6
    assert {f["nome"]: f["codigo_tpag"] for f in primeira} == {
        "Dinheiro": "01", "Cartão de crédito": "03", "Cartão de débito": "04",
        "PIX": "17", "Boleto bancário": "15", "Outros": "99",
    }


@pytest.mark.asyncio
async def test_criar_cartao_com_credenciadora_e_bandeira(api, db_session):
    _empresa, token = await criar_empresa_e_token(db_session)
    resposta = await api.post("/api/formas-pagamento", json=CARTAO, headers=_auth(token))
    assert resposta.status_code == 201
    corpo = resposta.json()
    assert (corpo["nome"], corpo["codigo_tpag"], corpo["bandeira"], corpo["ativo"]) == (
        "Cartão Stone crédito", "03", "02", True)


@pytest.mark.asyncio
async def test_nome_duplicado_na_mesma_empresa_da_409(api, db_session):
    _empresa, token = await criar_empresa_e_token(db_session)
    assert (await api.post("/api/formas-pagamento", json=CARTAO, headers=_auth(token))).status_code == 201
    assert (await api.post("/api/formas-pagamento", json=CARTAO, headers=_auth(token))).status_code == 409


@pytest.mark.asyncio
@pytest.mark.parametrize("alteracao", [
    {"bandeira": None},                                   # CNPJ sem bandeira
    {"cnpj_credenciadora": None},                         # bandeira sem CNPJ
    {"codigo_tpag": "17"},                                # dado de cartão em forma que não é cartão
    {"codigo_tpag": "42"},                                # fora da tabela de meios de pagamento
    {"bandeira": "77"},                                   # bandeira fora da tabela tBand
    {"cnpj_credenciadora": "123"},                        # CNPJ curto
    {"nome": "X"},                                        # menor que o xPag aceita
])
async def test_dados_invalidos_dao_422(api, db_session, alteracao):
    _empresa, token = await criar_empresa_e_token(db_session)
    resposta = await api.post("/api/formas-pagamento", json={**CARTAO, **alteracao}, headers=_auth(token))
    assert resposta.status_code == 422


@pytest.mark.asyncio
async def test_editar_e_inativar(api, db_session):
    _empresa, token = await criar_empresa_e_token(db_session)
    criada = (await api.post("/api/formas-pagamento", json=CARTAO, headers=_auth(token))).json()
    editada = await api.put(
        f"/api/formas-pagamento/{criada['id']}",
        json={**CARTAO, "nome": "Stone crédito", "ativo": True}, headers=_auth(token),
    )
    assert editada.status_code == 200 and editada.json()["nome"] == "Stone crédito"
    assert (await api.delete(f"/api/formas-pagamento/{criada['id']}", headers=_auth(token))).status_code == 204
    lista = (await api.get("/api/formas-pagamento", headers=_auth(token))).json()
    assert next(f for f in lista if f["id"] == criada["id"])["ativo"] is False


@pytest.mark.asyncio
async def test_forma_de_outra_empresa_da_404(api, db_session):
    _a, token_a = await criar_empresa_e_token(db_session)
    _b, token_b = await criar_empresa_e_token(db_session, cnpj="98765432000100", email="b@teste.com")
    criada = (await api.post("/api/formas-pagamento", json=CARTAO, headers=_auth(token_a))).json()
    resposta = await api.put(
        f"/api/formas-pagamento/{criada['id']}", json={**CARTAO, "ativo": True}, headers=_auth(token_b),
    )
    assert resposta.status_code == 404
    nomes_b = {f["nome"] for f in (await api.get("/api/formas-pagamento", headers=_auth(token_b))).json()}
    assert CARTAO["nome"] not in nomes_b
