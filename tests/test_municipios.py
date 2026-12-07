"""Tabela de municípios do IBGE e a rota de busca."""
import functools

from httpx import ASGITransport, AsyncClient

from app.db import get_db
from app.main import app
from app.municipios import buscar, municipio
from tests.apoio import criar_empresa_e_token


def test_codigo_ibge_devolve_nome_e_uf():
    assert municipio("1501402") == ("Belém", "PA")
    assert municipio("9999999") is None


def test_busca_ignora_acento_e_traz_quem_comeca_com_o_termo_primeiro():
    nomes = [m["nome"] for m in buscar("belem", uf="PA")]
    assert nomes[0] == "Belém"
    assert buscar("são paulo", uf="SP")[0]["codigo"] == "3550308"


async def _yield_session(session):
    yield session


async def test_rota_de_busca_exige_login_e_filtra_por_uf(db_session):
    _empresa, token = await criar_empresa_e_token(db_session)
    app.dependency_overrides[get_db] = functools.partial(_yield_session, db_session)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            sem_login = await client.get("/api/municipios", params={"busca": "belem"})
            resposta = await client.get(
                "/api/municipios", params={"busca": "belem", "uf": "PA"}, headers={"Authorization": f"Bearer {token}"},
            )
            por_codigo = await client.get(
                "/api/municipios", params={"codigo": "1501402"}, headers={"Authorization": f"Bearer {token}"},
            )
    finally:
        app.dependency_overrides.clear()
    assert sem_login.status_code == 401
    assert resposta.json()[0] == {"codigo": "1501402", "nome": "Belém", "uf": "PA"}
    assert por_codigo.json() == [{"codigo": "1501402", "nome": "Belém", "uf": "PA"}]
