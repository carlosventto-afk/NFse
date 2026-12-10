"""Empresa que só emite NF-e/NFC-e: os dados de NFS-e ficam opcionais no cadastro."""
import base64
import functools
from datetime import date
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.adapters.dps_builder import DadosEmissao, montar_dps_data
from app.crypto import hash_senha
from app.db import get_db
from app.main import app
from app.models import Empresa, PapelUsuario, Plano, Usuario
from app.security import criar_token
from tests.apoio import criar_empresa_titular
from tests.test_empresas_editar import _form_edicao
from tests.test_empresas_endpoint import _form_padrao, _pfx_teste_base64, _yield_session


async def _requisitar(db_session, metodo, url, token, **kwargs):
    app.dependency_overrides[get_db] = functools.partial(_yield_session, db_session)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.request(metodo, url, headers={"Authorization": f"Bearer {token}"}, **kwargs)
    finally:
        app.dependency_overrides.clear()


async def _titular(db_session):
    plano = Plano(nome="Basico", limite_empresas=2)
    db_session.add(plano)
    await db_session.flush()
    titular = Usuario(email="titular@teste.com", senha_hash=hash_senha("senha-forte-123"), plano_id=plano.id)
    db_session.add(titular)
    await db_session.commit()
    return criar_token(titular)


def _sem_nfse(form: dict) -> dict:
    return {k: v for k, v in form.items() if k not in ("codigo_tributacao", "descricao_servico_padrao")}


def _pfx():
    return {"pfx": ("certificado.pfx", base64.b64decode(_pfx_teste_base64()), "application/x-pkcs12")}


@pytest.mark.asyncio
async def test_cria_empresa_sem_dados_de_nfse(db_session):
    token = await _titular(db_session)
    resposta = await _requisitar(db_session, "POST", "/api/empresas", token,
                                 data=_sem_nfse(_form_padrao("titular@teste.com")), files=_pfx())
    assert resposta.status_code == 201, resposta.text
    empresa = (await db_session.execute(select(Empresa))).scalar_one()
    assert (empresa.codigo_tributacao, empresa.descricao_servico_padrao) == ("", "")
    assert empresa.emite_nfse is False


@pytest.mark.asyncio
async def test_codigo_de_tributacao_sem_descricao_do_servico_e_recusado(db_session):
    token = await _titular(db_session)
    form = {**_form_padrao("titular@teste.com"), "descricao_servico_padrao": "  "}
    resposta = await _requisitar(db_session, "POST", "/api/empresas", token, data=form, files=_pfx())
    assert resposta.status_code == 422
    assert "descri" in resposta.text.lower()


@pytest.mark.asyncio
async def test_editar_sem_enviar_dados_de_nfse_mantem_os_atuais(db_session):
    empresa, titular = await criar_empresa_titular(db_session)
    token = criar_token(titular, empresa_id=empresa.id, papel=PapelUsuario.admin)
    resposta = await _requisitar(db_session, "PUT", "/api/empresas/mim", token, data=_sem_nfse(_form_edicao()))
    assert resposta.status_code == 200, resposta.text
    await db_session.refresh(empresa)
    assert empresa.codigo_tributacao == "140106"
    assert resposta.json()["emite_nfse"] is True


@pytest.mark.asyncio
async def test_editar_desligando_a_nfse_limpa_os_dados_de_servico(db_session):
    empresa, titular = await criar_empresa_titular(db_session)
    token = criar_token(titular, empresa_id=empresa.id, papel=PapelUsuario.admin)
    resposta = await _requisitar(db_session, "PUT", "/api/empresas/mim", token,
                                 data=_form_edicao(emite_nfse="false"))
    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["emite_nfse"] is False
    await db_session.refresh(empresa)
    assert (empresa.codigo_tributacao, empresa.descricao_servico_padrao) == ("", "")


@pytest.mark.asyncio
async def test_nfse_de_empresa_sem_dados_de_nfse_e_recusada_com_mensagem(db_session):
    empresa, _ = await criar_empresa_titular(db_session)
    empresa.codigo_tributacao = empresa.descricao_servico_padrao = ""
    dados = DadosEmissao(tomador_cpf_cnpj="52998224725", tomador_nome="Fulano", tomador_email=None,
                         descricao="Lavagem", valor=Decimal("10"), competencia=date(2026, 12, 1))
    with pytest.raises(ValueError, match="NFS-e"):
        montar_dps_data(empresa, "1", 1, dados)


@pytest.mark.asyncio
async def test_emissao_avulsa_de_empresa_sem_nfse_e_recusada(db_session):
    empresa, titular = await criar_empresa_titular(db_session)
    empresa.codigo_tributacao = empresa.descricao_servico_padrao = ""
    await db_session.commit()
    token = criar_token(titular, empresa_id=empresa.id, papel=PapelUsuario.admin)
    resposta = await _requisitar(db_session, "POST", "/api/emissoes/manual", token, json={
        "cpf_cnpj": "52998224725", "nome": "Fulano", "descricao": "Lavagem",
        "valor": "10.00", "competencia": "2026-12-01",
    })
    assert resposta.status_code == 422
    assert "NFS-e" in resposta.text
