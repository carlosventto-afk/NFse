"""CEP precisa ter 8 digitos: o schema da NF-e recusa qualquer outro tamanho.

Caso real: empresa do Amapa com CEP '6890438' (7 digitos) gravado no
cadastro; a NFC-e so falhava na montagem, com erro tecnico de schema."""
import pytest
from pydantic import ValidationError

from app.models import PapelUsuario
from app.schemas import ClienteCriarIn
from tests.apoio import criar_empresa_e_token
from tests.test_emissoes_nfe_endpoint import _requisitar
from tests.test_empresas_editar import _form_edicao
from tests.test_nfe_builder import _cliente, _empresa, _montar, _produto


def test_montagem_com_cep_do_emitente_incompleto_explica_onde_corrigir():
    empresa = _empresa()
    empresa.cep = "6890438"
    with pytest.raises(ValueError, match=r"CEP do emitente .*8 dígitos.*6890438.*configurações da empresa"):
        _montar(empresa, _cliente(), _produto())


def test_montagem_com_cep_do_cliente_incompleto_explica_onde_corrigir():
    cliente = _cliente()
    cliente.cep = "123"
    with pytest.raises(ValueError, match=r"CEP do destinatário .*8 dígitos.*cadastro do cliente"):
        _montar(_empresa(), cliente, _produto())


@pytest.mark.asyncio
async def test_editar_empresa_com_cep_de_7_digitos_devolve_422(db_session):
    _empresa_db, token = await criar_empresa_e_token(db_session, papel=PapelUsuario.admin)

    resposta = await _requisitar(
        db_session, "PUT", "/api/empresas/mim", token, data=_form_edicao(cep="6890438"),
    )

    assert resposta.status_code == 422
    assert "CEP" in resposta.json()["detail"]


@pytest.mark.asyncio
async def test_editar_empresa_aceita_cep_com_mascara_e_grava_so_digitos(db_session):
    empresa, token = await criar_empresa_e_token(db_session, papel=PapelUsuario.admin)

    resposta = await _requisitar(
        db_session, "PUT", "/api/empresas/mim", token, data=_form_edicao(cep="68904-380"),
    )

    assert resposta.status_code == 200, resposta.text
    await db_session.refresh(empresa)
    assert empresa.cep == "68904380"


def test_cliente_com_cep_incompleto_e_recusado():
    with pytest.raises(ValidationError, match="CEP"):
        ClienteCriarIn(nome="Cliente", cep="6890438")


def test_cliente_cep_vazio_vira_nulo_e_mascara_e_limpa():
    assert ClienteCriarIn(nome="Cliente", cep="").cep is None
    assert ClienteCriarIn(nome="Cliente", cep="68904-380").cep == "68904380"


def test_montagem_usa_so_os_digitos_de_cep_gravado_com_mascara():
    # Cadastros antigos podem ter "68904-380" gravado.
    empresa = _empresa()
    empresa.cep = "68904-380"
    assert _montar(empresa, _cliente(), _produto()).emit_endereco.cep == "68904380"
