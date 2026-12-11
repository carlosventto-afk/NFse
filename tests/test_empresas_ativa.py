"""GET /api/empresas/ativa: o minimo da empresa ativa pra barra superior.

Existe porque /api/empresas/mim (cadastro completo) e so de administrador,
e quem mais precisa ver o ambiente (Producao/Homologacao) na barra e o
operador -- e ele quem emite no dia a dia.
"""
import functools

import pytest
from httpx import ASGITransport, AsyncClient

from app.db import get_db
from app.main import app
from app.models import AmbienteEnum, PapelUsuario
from app.security import criar_token
from tests.apoio import criar_empresa_titular


async def _yield_session(session):
    yield session


async def _get(db_session, token: str):
    app.dependency_overrides[get_db] = functools.partial(_yield_session, db_session)
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.get("/api/empresas/ativa", headers={"Authorization": f"Bearer {token}"})
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_operador_ve_cnpj_razao_social_e_ambiente_da_empresa_ativa(db_session):
    empresa, usuario = await criar_empresa_titular(
        db_session, papel_vinculo=PapelUsuario.operador,
        razao_social="Lavanderia Exemplo Ltda", ambiente=AmbienteEnum.producao,
    )
    token = criar_token(usuario, empresa_id=empresa.id, papel=PapelUsuario.operador)

    resposta = await _get(db_session, token)

    assert resposta.status_code == 200
    assert resposta.json() == {
        "cnpj": "12345678000199",
        "razao_social": "Lavanderia Exemplo Ltda",
        "ambiente": "producao",
        # Empresa nova nasce com NF-e e NFC-e no mesmo ambiente da NFS-e.
        "ambiente_nfe": "producao",
        "ambiente_nfce": "producao",
        "emite_nfse": True,
    }


@pytest.mark.asyncio
async def test_nao_expoe_nada_alem_do_necessario_pra_barra(db_session):
    # Operador nao pode ler o cadastro completo (/mim e de admin); esta rota
    # nao pode virar um atalho pra isso.
    empresa, usuario = await criar_empresa_titular(db_session, papel_vinculo=PapelUsuario.operador)
    token = criar_token(usuario, empresa_id=empresa.id, papel=PapelUsuario.operador)

    resposta = await _get(db_session, token)

    # Ambientes por documento e se emite NFS-e: so o que o selo do topo usa.
    assert set(resposta.json()) == {
        "cnpj", "razao_social", "ambiente", "ambiente_nfe", "ambiente_nfce", "emite_nfse",
    }


@pytest.mark.asyncio
async def test_sem_empresa_selecionada_pede_pra_escolher(db_session):
    empresa, usuario = await criar_empresa_titular(db_session)
    token = criar_token(usuario, empresa_id=None, papel=None)

    resposta = await _get(db_session, token)

    assert resposta.status_code == 409
