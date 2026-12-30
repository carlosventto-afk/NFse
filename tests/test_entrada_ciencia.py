"""Fila de Ciencia da Operacao das NF-e de entrada que so chegaram como resumo."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

import app.entrada_ciencia as ciencia
from app.config import get_settings
from app.crypto import cifrar
from app.models import DocumentoEntrada
from nfe_core.ciencia import RespostaCiencia
from nfe_core.client import SefazTransporteError
from tests.apoio import criar_empresa_titular

CH = "3" * 44


async def _empresa(db_session, ativa=True, **kw):
    dados = dict(
        cnpj="11222333000181", certificado_pfx_cifrado=cifrar("pfx", get_settings().fernet_key),
        certificado_senha_cifrada=None, entrada_ativa=ativa,
        certificado_valido_ate=datetime.now(timezone.utc) + timedelta(days=90),
    )
    return await criar_empresa_titular(db_session, **{**dados, **kw})


async def _resumo(db_session, empresa, chave=CH, **kw) -> DocumentoEntrada:
    d = DocumentoEntrada(
        empresa_id=empresa.id, tipo=kw.pop("tipo", "nfe"), chave_acesso=chave, nsu=1,
        situacao_xml=kw.pop("situacao_xml", "resumo"), **kw,
    )
    db_session.add(d)
    await db_session.commit()
    return d


def _sefaz(monkeypatch, *respostas) -> list:
    fila, chamadas = list(respostas), []

    async def falso(pfx, senha, chave, cnpj, transport=None):
        chamadas.append((chave, cnpj))
        r = fila.pop(0) if fila else RespostaCiencia(True, "135", "ok")
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(ciencia, "registrar_ciencia", falso)
    return chamadas


async def _recarregar(db_session, d) -> DocumentoEntrada:
    await db_session.refresh(d)
    return d


async def test_ciencia_marca_registrada_e_nao_repete(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session)
    d = await _resumo(db_session, empresa)
    chamadas = _sefaz(monkeypatch)
    assert await ciencia.registrar_ciencias_pendentes(db_session) is True
    d = await _recarregar(db_session, d)
    assert d.ciencia_status == "registrada" and d.ciencia_erro is None and d.situacao_xml == "resumo"
    assert await ciencia.registrar_ciencias_pendentes(db_session) is False
    assert chamadas == [(CH, "11222333000181")]


async def test_registrar_ciencia_573_duplicidade_conta_como_sucesso(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session)
    d = await _resumo(db_session, empresa)
    _sefaz(monkeypatch, RespostaCiencia(True, "573", "Duplicidade de evento"))
    await ciencia.registrar_ciencias_pendentes(db_session)
    assert (await _recarregar(db_session, d)).ciencia_status == "registrada"


async def test_falha_reagenda_para_24h_e_incrementa_tentativas(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session)
    d = await _resumo(db_session, empresa)
    _sefaz(monkeypatch, RespostaCiencia(False, "494", "Chave inexistente"))
    await ciencia.registrar_ciencias_pendentes(db_session)
    d = await _recarregar(db_session, d)
    assert (d.ciencia_status, d.ciencia_tentativas) == ("erro", 1) and "494" in d.ciencia_erro
    assert timedelta(hours=23) < d.ciencia_proxima_em - datetime.now(timezone.utc) <= timedelta(hours=24)
    assert d.situacao_xml == "resumo"


async def test_falha_de_rede_tambem_reagenda(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session)
    d = await _resumo(db_session, empresa)
    _sefaz(monkeypatch, SefazTransporteError("caiu"))
    await ciencia.registrar_ciencias_pendentes(db_session)
    d = await _recarregar(db_session, d)
    assert d.ciencia_status == "erro" and "caiu" in d.ciencia_erro


async def test_apos_7_tentativas_vira_sem_xml_completo(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session)
    d = await _resumo(db_session, empresa, ciencia_tentativas=6, ciencia_status="registrada")
    _sefaz(monkeypatch)
    await ciencia.registrar_ciencias_pendentes(db_session)
    d = await _recarregar(db_session, d)
    assert d.ciencia_tentativas == 7 and d.situacao_xml == "sem_xml_completo"


async def test_ciencia_registrada_e_reenviada_no_dia_seguinte_enquanto_nao_vem_o_xml(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session)
    d = await _resumo(
        db_session, empresa, ciencia_status="registrada", ciencia_tentativas=1,
        ciencia_proxima_em=datetime.now(timezone.utc) - timedelta(minutes=1),
    )
    chamadas = _sefaz(monkeypatch)
    assert await ciencia.registrar_ciencias_pendentes(db_session) is True
    assert len(chamadas) == 1 and (await _recarregar(db_session, d)).ciencia_tentativas == 2


async def test_documento_completo_nao_recebe_ciencia(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session)
    await _resumo(db_session, empresa, situacao_xml="completo")
    assert await ciencia.registrar_ciencias_pendentes(db_session) is False


async def test_resumo_cancelado_nao_recebe_ciencia(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session)
    await _resumo(db_session, empresa, cancelada=True)
    chamadas = _sefaz(monkeypatch)
    assert await ciencia.registrar_ciencias_pendentes(db_session) is False and chamadas == []


async def test_empresa_sem_entrada_ativa_nao_recebe_ciencia(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session, ativa=False)
    await _resumo(db_session, empresa)
    chamadas = _sefaz(monkeypatch)
    assert await ciencia.registrar_ciencias_pendentes(db_session) is False and chamadas == []


async def test_cte_nao_recebe_ciencia(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session)
    await _resumo(db_session, empresa, tipo="cte")
    assert await ciencia.registrar_ciencias_pendentes(db_session) is False


async def test_certificado_vencido_registra_erro_sem_chamar_a_sefaz(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session, certificado_valido_ate=datetime.now(timezone.utc) - timedelta(days=1))
    d = await _resumo(db_session, empresa)
    chamadas = _sefaz(monkeypatch)
    await ciencia.registrar_ciencias_pendentes(db_session)
    d = await _recarregar(db_session, d)
    assert chamadas == [] and d.ciencia_status == "erro" and "vencido" in d.ciencia_erro


async def test_falha_local_nao_gasta_as_7_tentativas(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session, certificado_valido_ate=datetime.now(timezone.utc) - timedelta(days=1))
    d = await _resumo(db_session, empresa, ciencia_tentativas=6)
    _sefaz(monkeypatch)
    await ciencia.registrar_ciencias_pendentes(db_session)
    d = await _recarregar(db_session, d)
    assert d.ciencia_tentativas == 6 and d.situacao_xml == "resumo" and d.ciencia_status == "erro"


async def test_falha_de_rede_nao_gasta_tentativa(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session)
    d = await _resumo(db_session, empresa, ciencia_tentativas=6)
    _sefaz(monkeypatch, SefazTransporteError("caiu"))
    await ciencia.registrar_ciencias_pendentes(db_session)
    d = await _recarregar(db_session, d)
    assert d.ciencia_tentativas == 6 and d.situacao_xml == "resumo"
