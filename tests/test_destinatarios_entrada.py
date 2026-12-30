"""Destinatarios dos XMLs de entrada: so contam depois de confirmados."""
import functools
from datetime import datetime, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

import app.routers.documentos_entrada as rota
from app.db import get_db
from app.main import app
from app.models import DestinatarioEntrada, PapelUsuario
from tests.apoio import criar_empresa_e_token


async def _yield_session(session):
    yield session


@pytest.fixture
def api(db_session, monkeypatch):
    app.dependency_overrides[get_db] = functools.partial(_yield_session, db_session)
    links = []

    async def falso(destinatario, link, empresa=None):
        links.append((destinatario, link))

    monkeypatch.setattr(rota, "enviar_confirmacao_destinatario", falso)

    async def pedir(metodo, caminho, token=None, **kwargs):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            return await c.request(metodo, f"/api/documentos-entrada{caminho}", headers=headers, **kwargs)

    pedir.links = links
    yield pedir
    app.dependency_overrides.clear()


async def _admin(db_session, **kw):
    return await criar_empresa_e_token(db_session, papel=PapelUsuario.admin, email="adm@teste.com", **kw)


async def test_post_destinatario_cria_nao_confirmado_e_envia_link(db_session, api):
    empresa, token = await _admin(db_session)
    r = await api("POST", "/destinatarios", token, json={"email": "contador@x.com"})
    assert r.status_code == 201 and r.json()["confirmado"] is False
    d = (await db_session.execute(select(DestinatarioEntrada))).scalar_one()
    assert d.confirmado_em is None and d.empresa_id == empresa.id
    assert api.links == [("contador@x.com", f"https://nfse.gestaotecnologia.com/confirmar-destinatario?token={d.token_confirmacao}")]
    lista = (await api("GET", "/destinatarios", token)).json()
    assert [(x["email"], x["confirmado"]) for x in lista] == [("contador@x.com", False)]


async def test_email_duplicado_na_empresa_422(db_session, api):
    _, token = await _admin(db_session)
    assert (await api("POST", "/destinatarios", token, json={"email": "a@x.com"})).status_code == 201
    assert (await api("POST", "/destinatarios", token, json={"email": "A@x.com"})).status_code == 422


async def test_confirmar_com_token_valido_marca_confirmado(db_session, api):
    _, token = await _admin(db_session)
    await api("POST", "/destinatarios", token, json={"email": "a@x.com"})
    d = (await db_session.execute(select(DestinatarioEntrada))).scalar_one()
    r = await api("POST", "/destinatarios/confirmar", json={"token": d.token_confirmacao})  # sem login
    assert r.status_code == 200
    await db_session.refresh(d)
    assert d.confirmado_em is not None
    assert (await api("GET", "/destinatarios", token)).json()[0]["confirmado"] is True


async def test_confirmar_token_invalido_404(api):
    assert (await api("POST", "/destinatarios/confirmar", json={"token": "nao-existe"})).status_code == 404


async def test_operador_nao_cria_destinatario_403(db_session, api):
    _, token = await criar_empresa_e_token(db_session, papel=PapelUsuario.operador)
    assert (await api("POST", "/destinatarios", token, json={"email": "a@x.com"})).status_code == 403
    assert (await api("GET", "/destinatarios", token)).status_code == 403


async def test_remover_destinatario(db_session, api):
    _, token = await _admin(db_session)
    await api("POST", "/destinatarios", token, json={"email": "a@x.com"})
    d = (await db_session.execute(select(DestinatarioEntrada))).scalar_one()
    assert (await api("DELETE", f"/destinatarios/{d.id}", token)).status_code == 204
    assert (await api("GET", "/destinatarios", token)).json() == []


async def test_remover_ultimo_confirmado_com_entrada_ativa_422(db_session, api):
    empresa, token = await _admin(db_session, entrada_ativa=True)
    db_session.add(DestinatarioEntrada(
        empresa_id=empresa.id, email="a@x.com", token_confirmacao="t1", confirmado_em=datetime.now(timezone.utc)))
    await db_session.commit()
    d = (await db_session.execute(select(DestinatarioEntrada))).scalar_one()
    r = await api("DELETE", f"/destinatarios/{d.id}", token)
    assert r.status_code == 422
    # Com outro confirmado, pode remover.
    db_session.add(DestinatarioEntrada(
        empresa_id=empresa.id, email="b@x.com", token_confirmacao="t2", confirmado_em=datetime.now(timezone.utc)))
    await db_session.commit()
    assert (await api("DELETE", f"/destinatarios/{d.id}", token)).status_code == 204
