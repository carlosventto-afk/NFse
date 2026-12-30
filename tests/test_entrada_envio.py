"""Fila de envio por e-mail dos XMLs de entrada vencidos (prazo X)."""
import io
import zipfile
from datetime import datetime, timedelta, timezone

import pytest

import app.entrada_retencao as retencao
from app.models import DestinatarioEntrada, DocumentoEntrada
from tests.apoio import criar_empresa_titular

AGORA = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)


async def _empresa(db_session, confirmados=("contador@x.com",), **kw):
    dados = dict(entrada_ativa=True, entrada_dias_guarda=30, entrada_dias_pos_envio=30)
    empresa, usuario = await criar_empresa_titular(db_session, **{**dados, **kw})
    for i, email in enumerate(confirmados):
        db_session.add(DestinatarioEntrada(
            empresa_id=empresa.id, email=email, token_confirmacao=f"tok{i}-{empresa.id}", confirmado_em=AGORA))
    db_session.add(DestinatarioEntrada(
        empresa_id=empresa.id, email="pendente@x.com", token_confirmacao=f"pend-{empresa.id}"))
    await db_session.commit()
    return empresa


async def _doc(db_session, empresa, n=1, dias=40, xml=b"<x/>", **kw) -> DocumentoEntrada:
    d = DocumentoEntrada(
        empresa_id=empresa.id, tipo=kw.pop("tipo", "nfe"), chave_acesso=f"{n:044d}", nsu=n,
        situacao_xml=kw.pop("situacao_xml", "completo"), xml=xml, recebido_em=AGORA - timedelta(days=dias), **kw)
    db_session.add(d)
    await db_session.commit()
    return d


def _smtp(monkeypatch, falhar=None):
    enviados = []

    async def falso(destinatarios, assunto, corpo, nome_zip, conteudo_zip):
        if falhar:
            raise falhar
        enviados.append((destinatarios, nome_zip, conteudo_zip))

    monkeypatch.setattr(retencao, "enviar_zip_entrada", falso)
    return enviados


def _nomes(conteudo) -> list[str]:
    return sorted(zipfile.ZipFile(io.BytesIO(conteudo)).namelist())


async def test_envia_somente_documentos_com_prazo_x_vencido(db_session, monkeypatch):
    empresa = await _empresa(db_session)
    velho = await _doc(db_session, empresa, 1, dias=31)
    novo = await _doc(db_session, empresa, 2, dias=5)
    enviados = _smtp(monkeypatch)
    assert await retencao.enviar_vencidos_da_empresa(db_session, empresa, AGORA) is True
    (destinatarios, _, zip_) = enviados[0]
    assert destinatarios == ["contador@x.com"]  # so confirmados
    assert _nomes(zip_) == [f"nfe-{velho.chave_acesso}.xml"]
    await db_session.refresh(novo)
    assert novo.enviado_em is None


async def test_marca_enviado_e_grava_excluir_em_com_y_vigente(db_session, monkeypatch):
    empresa = await _empresa(db_session, entrada_dias_pos_envio=10)
    d = await _doc(db_session, empresa)
    _smtp(monkeypatch)
    await retencao.enviar_vencidos_da_empresa(db_session, empresa, AGORA)
    await db_session.refresh(d)
    assert d.enviado_em == AGORA and d.excluir_em == AGORA + timedelta(days=10) and d.envio_erro is None


async def test_mudar_y_depois_nao_altera_excluir_em_ja_gravado(db_session, monkeypatch):
    empresa = await _empresa(db_session, entrada_dias_pos_envio=10)
    d = await _doc(db_session, empresa)
    _smtp(monkeypatch)
    await retencao.enviar_vencidos_da_empresa(db_session, empresa, AGORA)
    empresa.entrada_dias_pos_envio = 0
    await db_session.commit()
    await retencao.enviar_vencidos_da_empresa(db_session, empresa, AGORA + timedelta(days=1))
    await db_session.refresh(d)
    assert d.excluir_em == AGORA + timedelta(days=10)


async def test_sem_destinatario_confirmado_nao_envia_nada(db_session, monkeypatch):
    empresa = await _empresa(db_session, confirmados=())
    d = await _doc(db_session, empresa)
    enviados = _smtp(monkeypatch)
    assert await retencao.enviar_vencidos_da_empresa(db_session, empresa, AGORA) is False
    assert await retencao.processar_envio_entrada(db_session) is False
    await db_session.refresh(d)
    assert enviados == [] and d.enviado_em is None


async def test_falha_do_smtp_nao_marca_enviado_e_agenda_nova_tentativa(db_session, monkeypatch):
    empresa = await _empresa(db_session)
    d1, d2 = await _doc(db_session, empresa, 1), await _doc(db_session, empresa, 2)
    _smtp(monkeypatch, falhar=RuntimeError("recusado: b@y.com"))
    await retencao.enviar_vencidos_da_empresa(db_session, empresa, AGORA)
    for d in (d1, d2):
        await db_session.refresh(d)
        assert d.enviado_em is None and d.excluir_em is None
        assert d.envio_tentativas == 1 and "recusado" in d.envio_erro
        assert d.envio_proxima_em == AGORA + timedelta(minutes=1)
    # Em espera: a proxima volta nao insiste.
    enviados = _smtp(monkeypatch)
    assert await retencao.enviar_vencidos_da_empresa(db_session, empresa, AGORA + timedelta(seconds=30)) is False
    assert enviados == []
    # Passada a espera, tenta de novo e limpa o erro.
    assert await retencao.enviar_vencidos_da_empresa(db_session, empresa, AGORA + timedelta(minutes=2)) is True
    await db_session.refresh(d1)
    assert d1.enviado_em is not None and d1.envio_erro is None


async def test_lote_acima_de_15mb_divide_em_dois_emails(db_session, monkeypatch):
    empresa = await _empresa(db_session)
    grande = b"x" * (6 * 1024 * 1024)
    for n in (1, 2, 3):
        await _doc(db_session, empresa, n, xml=grande)
    enviados = _smtp(monkeypatch)
    await retencao.enviar_vencidos_da_empresa(db_session, empresa, AGORA)
    assert len(enviados) == 2
    assert sorted(len(_nomes(z)) for _, _, z in enviados) == [1, 2]
    assert len({nome for _, nome, _ in enviados}) == 2


async def test_empresa_sem_entrada_ativa_nao_envia(db_session, monkeypatch):
    empresa = await _empresa(db_session, entrada_ativa=False)
    await _doc(db_session, empresa)
    enviados = _smtp(monkeypatch)
    assert await retencao.enviar_vencidos_da_empresa(db_session, empresa, AGORA) is False
    assert await retencao.processar_envio_entrada(db_session) is False and enviados == []


async def test_resumo_e_sem_xml_completo_nunca_sao_enviados(db_session, monkeypatch):
    empresa = await _empresa(db_session)
    await _doc(db_session, empresa, 1, situacao_xml="resumo", xml=None)
    await _doc(db_session, empresa, 2, situacao_xml="sem_xml_completo", xml=None)
    enviados = _smtp(monkeypatch)
    assert await retencao.enviar_vencidos_da_empresa(db_session, empresa, AGORA) is False
    assert enviados == []


async def test_x_igual_a_zero_envia_no_mesmo_dia(db_session, monkeypatch):
    empresa = await _empresa(db_session, entrada_dias_guarda=0)
    d = await _doc(db_session, empresa, dias=0)
    _smtp(monkeypatch)
    await retencao.enviar_vencidos_da_empresa(db_session, empresa, AGORA)
    await db_session.refresh(d)
    assert d.enviado_em is not None


async def test_documento_ja_enviado_ou_excluido_nao_e_reenviado(db_session, monkeypatch):
    empresa = await _empresa(db_session)
    await _doc(db_session, empresa, 1, enviado_em=AGORA - timedelta(days=1))
    await _doc(db_session, empresa, 2, xml=None, excluido_em=AGORA)
    enviados = _smtp(monkeypatch)
    assert await retencao.enviar_vencidos_da_empresa(db_session, empresa, AGORA) is False and enviados == []


async def test_processar_envio_pega_a_empresa_com_pendencia(db_session, monkeypatch):
    empresa = await _empresa(db_session)
    d = await _doc(db_session, empresa)
    _smtp(monkeypatch)
    assert await retencao.processar_envio_entrada(db_session) is True
    await db_session.refresh(d)
    assert d.enviado_em is not None
    assert await retencao.processar_envio_entrada(db_session) is False


async def test_envio_e_no_maximo_um_por_dia_por_empresa(db_session, monkeypatch):
    empresa = await _empresa(db_session)
    await _doc(db_session, empresa, 1)
    enviados = _smtp(monkeypatch)
    await retencao.enviar_vencidos_da_empresa(db_session, empresa, AGORA)
    d2 = await _doc(db_session, empresa, 2)
    assert await retencao.enviar_vencidos_da_empresa(db_session, empresa, AGORA + timedelta(hours=2)) is False
    assert len(enviados) == 1
    assert await retencao.enviar_vencidos_da_empresa(db_session, empresa, AGORA + timedelta(hours=24)) is True
    await db_session.refresh(d2)
    assert d2.enviado_em is not None and len(enviados) == 2


async def test_depois_de_6_falhas_para_de_tentar_ate_reenvio_manual(db_session, monkeypatch):
    empresa = await _empresa(db_session)
    d = await _doc(db_session, empresa, envio_tentativas=retencao.MAX_TENTATIVAS, envio_erro="recusado")
    enviados = _smtp(monkeypatch)
    assert await retencao.enviar_vencidos_da_empresa(db_session, empresa, AGORA) is False
    assert await retencao.processar_envio_entrada(db_session) is False and enviados == []
