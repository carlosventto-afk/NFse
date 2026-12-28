"""Concorrencia de /emitir e /emitir-lote com recusa/aprovacao (duas sessoes reais).

A sessao B segura o lock da linha (como `/pedidos-servico/recusar` em andamento);
o request em A precisa esperar o commit de B e enxergar o estado novo.
"""
import asyncio
import functools
from datetime import date
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.db import get_db
from app.main import app
from app.models import Emissao, OrigemEmissao, PapelUsuario, StatusEmissao
from app.security import criar_token
from tests.apoio import criar_empresa_titular


async def _yield_session(session):
    yield session


async def _preparar(db_session_factory):
    async with db_session_factory() as s:
        empresa, titular = await criar_empresa_titular(s)
        emissao = Emissao(
            empresa_id=empresa.id, origem=OrigemEmissao.csv, status=StatusEmissao.aguardando_emissao,
            serie=None, numero=None, descricao="Servico", valor=Decimal("10.00"),
            competencia=date(2026, 8, 1),
        )
        s.add(emissao)
        await s.commit()
        token = criar_token(titular, empresa_id=empresa.id, papel=PapelUsuario.admin)
        return empresa.id, emissao.id, token


async def _recusar_segurando_lock(sessao_b, emissao_id):
    emissao = (
        await sessao_b.execute(select(Emissao).where(Emissao.id == emissao_id).with_for_update())
    ).scalar_one()
    emissao.status = StatusEmissao.recusado


async def _requisicao_bloqueada_por_recusa(db_session_factory, caminho_fmt, corpo_fmt):
    empresa_id, emissao_id, token = await _preparar(db_session_factory)
    async with db_session_factory() as sessao_a, db_session_factory() as sessao_b:
        await _recusar_segurando_lock(sessao_b, emissao_id)
        app.dependency_overrides[get_db] = functools.partial(_yield_session, sessao_a)
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                tarefa = asyncio.create_task(client.post(
                    caminho_fmt.format(id=emissao_id), headers={"Authorization": f"Bearer {token}"},
                    json=corpo_fmt(emissao_id),
                ))
                await asyncio.sleep(1.0)
                bloqueou = not tarefa.done()
                await sessao_b.commit()
                resposta = await asyncio.wait_for(tarefa, timeout=15)
        finally:
            app.dependency_overrides.clear()
    async with db_session_factory() as s:
        emissao = await s.get(Emissao, emissao_id)
        return bloqueou, resposta, emissao


@pytest.mark.asyncio
async def test_emitir_espera_recusa_em_andamento_e_nao_emite_recusado(db_session_factory):
    bloqueou, resposta, emissao = await _requisicao_bloqueada_por_recusa(
        db_session_factory, "/api/emissoes/{id}/emitir", lambda _id: None,
    )
    assert bloqueou, "/emitir deveria esperar o lock da linha"
    assert resposta.status_code == 409
    assert emissao.status == StatusEmissao.recusado
    assert emissao.numero is None


@pytest.mark.asyncio
async def test_emitir_lote_espera_recusa_em_andamento_e_nao_emite_recusado(db_session_factory):
    bloqueou, resposta, emissao = await _requisicao_bloqueada_por_recusa(
        db_session_factory, "/api/emissoes/emitir-lote", lambda _id: {"ids": [str(_id)]},
    )
    assert bloqueou, "/emitir-lote deveria esperar o lock da linha"
    assert resposta.status_code == 200
    assert resposta.json() == {"emitidas": 0, "puladas": 1}
    assert emissao.status == StatusEmissao.recusado
    assert emissao.numero is None
