from datetime import date
from decimal import Decimal

import pytest

from app.models import Cliente, OrigemEmissao, StatusEmissao
from app.pedidos_servico import aprovar_pedido, criar_pedido_servico
from tests.apoio import criar_empresa_titular


async def _criar(db_session, empresa):
    cliente = Cliente(empresa_id=empresa.id, nome="Cliente")
    db_session.add(cliente)
    await db_session.flush()
    emissao = await criar_pedido_servico(
        db_session, empresa, origem=OrigemEmissao.csv, cliente_id=cliente.id,
        stone_charge_id="abc", descricao="Servico", valor=Decimal("10.00"),
        competencia=date(2026, 7, 1), data_vencimento=date(2026, 7, 30), produto=None,
        tipo_produto=None, bandeira=None, codigo_autorizacao=None, dh_emi_original=None,
        criada_por_usuario_id=None,
    )
    await db_session.flush()
    return emissao


@pytest.mark.asyncio
async def test_pedido_nasce_aguardando_sem_numero(db_session):
    empresa, _ = await criar_empresa_titular(db_session)
    antes = empresa.proximo_numero
    emissao = await _criar(db_session, empresa)
    await db_session.refresh(empresa)
    assert emissao.status == StatusEmissao.aguardando_emissao
    assert emissao.numero is None and emissao.serie is None
    assert empresa.proximo_numero == antes


@pytest.mark.asyncio
async def test_modo_automatico_nasce_pendente_com_numero(db_session):
    empresa, _ = await criar_empresa_titular(db_session, modo_emissao_stone="automatico")
    emissao = await _criar(db_session, empresa)
    assert emissao.status == StatusEmissao.pendente
    assert emissao.numero == 1


@pytest.mark.asyncio
async def test_aprovar_duas_vezes_consome_um_numero(db_session):
    empresa, _ = await criar_empresa_titular(db_session)
    antes = empresa.proximo_numero
    emissao = await _criar(db_session, empresa)
    assert await aprovar_pedido(db_session, emissao) is True
    assert await aprovar_pedido(db_session, emissao) is False
    await db_session.refresh(empresa)
    assert empresa.proximo_numero == antes + 1
    assert emissao.status == StatusEmissao.pendente


@pytest.mark.asyncio
async def test_aprovar_ignora_status_nao_aguardando(db_session):
    empresa, _ = await criar_empresa_titular(db_session)
    emissao = await _criar(db_session, empresa)
    emissao.status = StatusEmissao.autorizada
    assert await aprovar_pedido(db_session, emissao) is False
    assert emissao.numero is None
