"""Exclusao do XML de entrada Y dias depois do envio."""
from datetime import datetime, timedelta, timezone

import app.entrada_retencao as retencao
from app.models import DestinatarioEntrada, DocumentoEntrada
from tests.apoio import criar_empresa_titular


async def _empresa_ativa(db_session):
    empresa, usuario = await criar_empresa_titular(db_session, entrada_ativa=True)
    db_session.add(DestinatarioEntrada(
        empresa_id=empresa.id, email="a@x.com", token_confirmacao=f"t-{empresa.id}", confirmado_em=AGORA))
    await db_session.commit()
    return empresa, usuario

AGORA = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)


async def _doc(db_session, empresa, n=1, **kw) -> DocumentoEntrada:
    d = DocumentoEntrada(
        empresa_id=empresa.id, tipo="nfe", chave_acesso=f"{n:044d}", nsu=n, situacao_xml="completo",
        recebido_em=AGORA - timedelta(days=60), **{"xml": b"<x/>", **kw})
    db_session.add(d)
    await db_session.commit()
    return d


async def test_apaga_xml_e_mantem_a_linha_de_historico(db_session):
    empresa, _ = await _empresa_ativa(db_session)
    d = await _doc(db_session, empresa, enviado_em=AGORA - timedelta(days=31), excluir_em=AGORA - timedelta(days=1))
    assert await retencao.excluir_vencidos(db_session, AGORA) is True
    await db_session.refresh(d)
    assert d.xml is None and d.excluido_em == AGORA and d.chave_acesso and d.enviado_em is not None


async def test_nao_apaga_documento_nao_enviado_mesmo_com_prazo_vencido(db_session):
    empresa, _ = await _empresa_ativa(db_session)
    d = await _doc(db_session, empresa, excluir_em=AGORA - timedelta(days=100))  # enviado_em nulo
    assert await retencao.excluir_vencidos(db_session, AGORA) is False
    await db_session.refresh(d)
    assert d.xml == b"<x/>" and d.excluido_em is None


async def test_nao_apaga_antes_de_excluir_em(db_session):
    empresa, _ = await _empresa_ativa(db_session)
    d = await _doc(db_session, empresa, enviado_em=AGORA, excluir_em=AGORA + timedelta(days=5))
    assert await retencao.excluir_vencidos(db_session, AGORA) is False
    await db_session.refresh(d)
    assert d.xml is not None


async def test_y_zero_apaga_logo_apos_o_envio(db_session):
    empresa, _ = await _empresa_ativa(db_session)
    d = await _doc(db_session, empresa, enviado_em=AGORA, excluir_em=AGORA)
    assert await retencao.excluir_vencidos(db_session, AGORA) is True
    await db_session.refresh(d)
    assert d.xml is None


async def test_documento_ja_excluido_nao_e_processado_de_novo(db_session):
    empresa, _ = await _empresa_ativa(db_session)
    ja = AGORA - timedelta(days=3)
    d = await _doc(db_session, empresa, xml=None, enviado_em=ja - timedelta(days=30), excluir_em=ja, excluido_em=ja)
    assert await retencao.excluir_vencidos(db_session, AGORA) is False
    await db_session.refresh(d)
    assert d.excluido_em == ja


async def test_empresa_desativada_nao_tem_xml_apagado(db_session):
    empresa, _ = await criar_empresa_titular(db_session, entrada_ativa=False)
    d = await _doc(db_session, empresa, enviado_em=AGORA - timedelta(days=31), excluir_em=AGORA - timedelta(days=1))
    assert await retencao.excluir_vencidos(db_session, AGORA) is False
    await db_session.refresh(d)
    assert d.xml == b"<x/>" and d.excluido_em is None


async def test_sem_destinatario_confirmado_nada_e_apagado(db_session):
    empresa, _ = await criar_empresa_titular(db_session, entrada_ativa=True)
    d = await _doc(db_session, empresa, enviado_em=AGORA - timedelta(days=31), excluir_em=AGORA - timedelta(days=1))
    assert await retencao.excluir_vencidos(db_session, AGORA) is False
    await db_session.refresh(d)
    assert d.xml == b"<x/>"
