import functools
from datetime import date
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.db import get_db
from app.main import app
from app.models import Cliente, Emissao, Empresa, OrigemEmissao, StatusEmissao
from tests.apoio import criar_empresa_e_token
from tests.test_emissoes_csv import _arquivo, _xlsx

LINHA_A = ("49055093000140", "477557478", "30/07/2026 14:30", "Visa", "Credito", "31163337249888",
           "1", "27,980000", "Aprovada", "30/07/2026 14:30", "AB123")
LINHA_B = ("49055093000140", "477557478", "30/07/2026 17:00", "Elo", "Debito", "31163341016913",
           "1", "13,990000", "Aprovada", "30/07/2026 17:00", "AB124")


async def _yield_session(session):
    yield session


async def _chamar(db_session, token, metodo, url, **kw):
    app.dependency_overrides[get_db] = functools.partial(_yield_session, db_session)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.request(
                metodo, url, headers={"Authorization": f"Bearer {token}"}, **kw
            )
    finally:
        app.dependency_overrides.clear()


async def _empresa(db_session, **kw):
    from app.models import PapelUsuario
    return await criar_empresa_e_token(
        db_session, papel=PapelUsuario.admin, municipio_ibge="1501402", codigo_tributacao="141001", **kw
    )


async def _emissao(db_session, empresa, status, *, numero=None, stone="s1"):
    cliente = Cliente(empresa_id=empresa.id, nome="C")
    db_session.add(cliente)
    await db_session.flush()
    emissao = Emissao(
        empresa_id=empresa.id, origem=OrigemEmissao.csv, status=status, stone_charge_id=stone,
        cliente_id=cliente.id, serie="10001" if numero else None, numero=numero,
        descricao="x", valor=Decimal("10"), competencia=date(2026, 8, 1),
    )
    db_session.add(emissao)
    await db_session.commit()
    await db_session.refresh(emissao)
    return emissao


async def _emissoes(db_session, empresa):
    return list((await db_session.execute(
        select(Emissao).where(Emissao.empresa_id == empresa.id).order_by(Emissao.criada_em)
    )).scalars())


@pytest.mark.asyncio
async def test_csv_confirmar_cria_pedidos_sem_numero(db_session):
    empresa, token = await _empresa(db_session)
    r = await _chamar(db_session, token, "POST", "/api/emissoes/csv/confirmar",
                      files=_arquivo(_xlsx(LINHA_A, LINHA_B)))
    assert r.status_code == 200
    emissoes = await _emissoes(db_session, empresa)
    assert len(emissoes) == 2
    assert all(e.numero is None and e.status == StatusEmissao.aguardando_emissao for e in emissoes)
    await db_session.refresh(empresa)
    assert empresa.proximo_numero == 1


@pytest.mark.asyncio
async def test_csv_confirmar_modo_automatico_cria_pendentes_numerados(db_session):
    empresa, token = await _empresa(db_session, modo_emissao_stone="automatico")
    r = await _chamar(db_session, token, "POST", "/api/emissoes/csv/confirmar",
                      files=_arquivo(_xlsx(LINHA_A, LINHA_B)))
    assert r.status_code == 200
    emissoes = await _emissoes(db_session, empresa)
    assert {e.status for e in emissoes} == {StatusEmissao.pendente}
    assert sorted(e.numero for e in emissoes) == [1, 2]


@pytest.mark.asyncio
async def test_emitir_pedido_sem_numero_reserva_numero(db_session):
    empresa, token = await _empresa(db_session)
    e = await _emissao(db_session, empresa, StatusEmissao.aguardando_emissao)
    r = await _chamar(db_session, token, "POST", f"/api/emissoes/{e.id}/emitir")
    assert r.status_code == 200
    await db_session.refresh(e)
    assert e.status == StatusEmissao.pendente and e.numero == 1


@pytest.mark.asyncio
async def test_emitir_lote_reserva_numero(db_session):
    empresa, token = await _empresa(db_session)
    e1 = await _emissao(db_session, empresa, StatusEmissao.aguardando_emissao, stone="a")
    e2 = await _emissao(db_session, empresa, StatusEmissao.aguardando_emissao, stone="b")
    r = await _chamar(db_session, token, "POST", "/api/emissoes/emitir-lote",
                      json={"ids": [str(e1.id), str(e2.id)]})
    assert r.json()["emitidas"] == 2
    for e in (e1, e2):
        await db_session.refresh(e)
        assert e.status == StatusEmissao.pendente
    assert sorted([e1.numero, e2.numero]) == [1, 2]


@pytest.mark.asyncio
async def test_listar_omite_recusado_salvo_filtro(db_session):
    empresa, token = await _empresa(db_session)
    await _emissao(db_session, empresa, StatusEmissao.aguardando_emissao, stone="a")
    rec = await _emissao(db_session, empresa, StatusEmissao.recusado, stone="b")
    r = await _chamar(db_session, token, "GET", "/api/emissoes")
    assert str(rec.id) not in [x["id"] for x in r.json()] and len(r.json()) == 1
    r = await _chamar(db_session, token, "GET", "/api/emissoes?status=recusado")
    assert [x["id"] for x in r.json()] == [str(rec.id)]


@pytest.mark.asyncio
async def test_recusado_nao_pode_ser_excluido_nem_emitido(db_session):
    empresa, token = await _empresa(db_session)
    rec = await _emissao(db_session, empresa, StatusEmissao.recusado)
    r = await _chamar(db_session, token, "DELETE", f"/api/emissoes/{rec.id}")
    assert r.status_code == 409
    r = await _chamar(db_session, token, "POST", "/api/emissoes/excluir-lote", json={"ids": [str(rec.id)]})
    assert r.json() == {"excluidas": 0, "puladas": 1}
    r = await _chamar(db_session, token, "POST", f"/api/emissoes/{rec.id}/emitir")
    assert r.status_code == 409
    await db_session.refresh(rec)
    assert rec.status == StatusEmissao.recusado and rec.numero is None


@pytest.mark.asyncio
async def test_reimportar_ignora_item_recusado(db_session):
    empresa, token = await _empresa(db_session)
    await _emissao(db_session, empresa, StatusEmissao.recusado, stone="31163337249888")
    r = await _chamar(db_session, token, "POST", "/api/emissoes/csv/confirmar",
                      files=_arquivo(_xlsx(LINHA_A, LINHA_B)))
    corpo = r.json()
    assert corpo["total_notas"] == 1
    assert corpo["ignoradas"]["ja_emitida_anteriormente"] == 1
