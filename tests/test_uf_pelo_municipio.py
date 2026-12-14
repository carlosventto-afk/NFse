import pytest

from app.models import PapelUsuario
from tests.apoio import criar_empresa_e_token
from tests.test_emissoes_nfe_endpoint import _requisitar
from tests.test_empresas_editar import _form_edicao


@pytest.mark.asyncio
async def test_editar_empresa_sem_uf_preenche_pelo_municipio(db_session):
    empresa, token = await criar_empresa_e_token(db_session, papel=PapelUsuario.admin)
    empresa.uf = None
    await db_session.commit()

    resposta = await _requisitar(
        db_session, "PUT", "/api/empresas/mim", token, data=_form_edicao(municipio_ibge="1600303"),
    )

    assert resposta.status_code == 200, resposta.text
    await db_session.refresh(empresa)
    assert empresa.uf == "AP"
