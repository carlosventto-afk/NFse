"""Fila de coleta de NF-e e CT-e de entrada (Distribuicao DF-e)."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

import app.entrada_coleta as coleta
from app.config import get_settings
from app.crypto import cifrar
from app.models import DistribuicaoDfe, DocumentoEntrada
from nfe_core.client import SefazTransporteError
from nfe_core.distribuicao import DocumentoDistribuido, RespostaDistribuicao
from tests.apoio import criar_empresa_titular

CNPJ = "11222333000181"
CH1 = "35261211222333000181550010000001231000000019"
CH2 = "35261211222333000181550010000001241000000020"
NS = "http://www.portalfiscal.inf.br/nfe"


def res_nfe(chave=CH1, sit="1") -> bytes:
    return (f'<resNFe xmlns="{NS}"><chNFe>{chave}</chNFe><CNPJ>99888777000166</CNPJ><xNome>Forn</xNome>'
            f"<dhEmi>2026-12-10T10:00:00-03:00</dhEmi><vNF>10.00</vNF><cSitNFe>{sit}</cSitNFe></resNFe>").encode()


def proc_nfe(chave=CH1) -> bytes:
    return (f'<nfeProc xmlns="{NS}"><NFe><infNFe Id="NFe{chave}"><ide><dhEmi>2026-12-10T10:00:00-03:00</dhEmi></ide>'
            f"<emit><CNPJ>99888777000166</CNPJ><xNome>Forn</xNome></emit><total><ICMSTot><vNF>10.00</vNF></ICMSTot></total>"
            f"</infNFe></NFe></nfeProc>").encode()


def evento(chave=CH1, tp="110111") -> bytes:
    return (f'<procEventoNFe xmlns="{NS}"><evento><infEvento><chNFe>{chave}</chNFe><tpEvento>{tp}</tpEvento>'
            f"</infEvento></evento></procEventoNFe>").encode()


def doc(nsu, schema, xml):
    return DocumentoDistribuido(nsu, schema, xml)


def resp(docs, ult, max_=None, c_stat="138"):
    return RespostaDistribuicao(c_stat, "motivo", ult, max_ if max_ is not None else ult, docs)


async def _empresa(db_session, ativa=True, **kw):
    dados = dict(
        cnpj=CNPJ, certificado_pfx_cifrado=cifrar("pfx", get_settings().fernet_key), certificado_senha_cifrada=None,
        certificado_valido_ate=datetime.now(timezone.utc) + timedelta(days=90), entrada_ativa=ativa,
    )
    return await criar_empresa_titular(db_session, **{**dados, **kw})


def _sefaz(monkeypatch, *respostas) -> list:
    """Respostas por chamada (RespostaDistribuicao ou excecao). Devolve [(tipo, ult_nsu)] pedidos."""
    fila, pedidos = list(respostas), []

    class Falso:
        def __init__(self, tipo, *args, **kwargs):
            self.tipo = tipo

        async def distribuir(self, cnpj, uf, ult_nsu):
            if self.tipo != "nfe":  # os testes olham so o cursor da NF-e
                return resp([], ult_nsu, c_stat="137")
            pedidos.append((self.tipo, ult_nsu, uf))
            r = fila.pop(0) if fila else resp([], ult_nsu, c_stat="137")
            if isinstance(r, Exception):
                raise r
            return r

    monkeypatch.setattr(coleta, "DistribuicaoClient", Falso)
    return pedidos


async def _cursor(db_session, empresa, tipo="nfe") -> DistribuicaoDfe:
    return (await db_session.execute(select(DistribuicaoDfe).where(
        DistribuicaoDfe.empresa_id == empresa.id, DistribuicaoDfe.tipo == tipo
    ).execution_options(populate_existing=True))).scalar_one()


async def _docs(db_session) -> list[DocumentoEntrada]:
    return list((await db_session.execute(
        select(DocumentoEntrada).order_by(DocumentoEntrada.nsu).execution_options(populate_existing=True))).scalars())


async def _vencer(db_session, empresa, tipo="nfe"):
    (await _cursor(db_session, empresa, tipo)).proxima_consulta_em = datetime.now(timezone.utc) - timedelta(seconds=1)
    await db_session.commit()


async def test_grava_proc_nfe_e_avanca_nsu(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session)
    pedidos = _sefaz(monkeypatch, resp([doc(7, "procNFe", proc_nfe())], 7, 7))
    assert await coleta.consultar_um_cursor(db_session) is True
    (d,) = await _docs(db_session)
    assert (d.tipo, d.chave_acesso, d.situacao_xml, d.nsu) == ("nfe", CH1, "completo", 7)
    assert d.xml == proc_nfe() and d.recebido_em is not None
    c = await _cursor(db_session, empresa)
    assert (c.ultimo_nsu, c.em_carga, c.ultimo_erro) == (7, False, None)
    assert pedidos[0][1] == 0 and pedidos[0][2] == "35"  # uf = 2 primeiros digitos do municipio


async def test_resumo_vira_documento_resumo_e_proc_posterior_completa_o_mesmo_registro(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session)
    _sefaz(monkeypatch, resp([doc(1, "resNFe", res_nfe())], 1), resp([doc(2, "procNFe", proc_nfe())], 2))
    await coleta.consultar_um_cursor(db_session)
    (d,) = await _docs(db_session)
    assert d.situacao_xml == "resumo" and d.xml is None
    await _vencer(db_session, empresa)
    await coleta.consultar_um_cursor(db_session)
    (d,) = await _docs(db_session)
    assert d.situacao_xml == "completo" and d.xml == proc_nfe() and d.nsu == 2


async def test_resumo_depois_do_completo_nao_rebaixa(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session)
    _sefaz(monkeypatch, resp([doc(1, "procNFe", proc_nfe()), doc(2, "resNFe", res_nfe())], 2))
    await coleta.consultar_um_cursor(db_session)
    (d,) = await _docs(db_session)
    assert d.situacao_xml == "completo" and d.xml is not None


async def test_evento_de_cancelamento_marca_cancelada_na_chave(db_session, monkeypatch):
    await _empresa(db_session)
    _sefaz(monkeypatch, resp([doc(1, "resNFe", res_nfe()), doc(2, "procEventoNFe", evento())], 2))
    await coleta.consultar_um_cursor(db_session)
    (d,) = await _docs(db_session)
    assert d.cancelada is True


async def test_resumo_ja_cancelado_entra_cancelado(db_session, monkeypatch):
    await _empresa(db_session)
    _sefaz(monkeypatch, resp([doc(1, "resNFe", res_nfe(sit="3"))], 1))
    await coleta.consultar_um_cursor(db_session)
    assert (await _docs(db_session))[0].cancelada is True


async def test_137_espera_uma_hora_sem_novos_documentos(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session)
    _sefaz(monkeypatch, resp([], 5, 5, c_stat="137"))
    await coleta.consultar_um_cursor(db_session)
    c = await _cursor(db_session, empresa)
    assert c.ultimo_nsu == 5 and c.ultimo_erro is None
    assert timedelta(minutes=59) < c.proxima_consulta_em - datetime.now(timezone.utc) <= timedelta(hours=1)
    assert await coleta.consultar_um_cursor(db_session) is True  # o cursor de CT-e ainda esta vencido
    assert await coleta.consultar_um_cursor(db_session) is False


async def test_656_espera_uma_hora_e_grava_erro(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session)
    pedidos = _sefaz(monkeypatch, resp([], 0, 0, c_stat="656"))
    await coleta.consultar_um_cursor(db_session)
    c = await _cursor(db_session, empresa)
    assert c.ultimo_nsu == 0 and c.em_carga is False and "656" in c.ultimo_erro
    assert timedelta(minutes=59) < c.proxima_consulta_em - datetime.now(timezone.utc) <= timedelta(hours=1)
    # Sem laco: o cursor da NF-e nao e consultado de novo na hora.
    while await coleta.consultar_um_cursor(db_session):
        pass
    assert [p[0] for p in pedidos].count("nfe") == 1


async def test_documento_ilegivel_e_guardado_e_o_lote_segue(db_session, monkeypatch):
    await _empresa(db_session)
    _sefaz(monkeypatch, resp([doc(1, "procNFe", b"<quebrado"), doc(2, "procNFe", proc_nfe(CH2))], 2))
    await coleta.consultar_um_cursor(db_session)
    ds = await _docs(db_session)
    assert [d.nsu for d in ds] == [1, 2]
    assert ds[0].xml == b"<quebrado" and ds[0].chave_acesso == "NSU1" and ds[1].chave_acesso == CH2


async def test_certificado_vencido_registra_erro_e_nao_consulta(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session, certificado_valido_ate=datetime.now(timezone.utc) - timedelta(days=1))
    pedidos = _sefaz(monkeypatch)
    await coleta.consultar_um_cursor(db_session)
    assert pedidos == [] and "vencido" in (await _cursor(db_session, empresa)).ultimo_erro


async def test_falha_de_rede_guarda_erro_e_nao_perde_a_posicao(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session)
    _sefaz(monkeypatch, SefazTransporteError("caiu"))
    await coleta.consultar_um_cursor(db_session)
    c = await _cursor(db_session, empresa)
    assert c.ultimo_nsu == 0 and "caiu" in c.ultimo_erro


async def test_empresa_sem_entrada_ativa_nao_gera_cursor(db_session, monkeypatch):
    await _empresa(db_session, ativa=False)
    pedidos = _sefaz(monkeypatch)
    assert await coleta.consultar_um_cursor(db_session) is False
    assert pedidos == [] and (await db_session.execute(select(DistribuicaoDfe))).first() is None


async def test_lote_com_mais_documentos_continua_ate_ult_nsu_igual_max_nsu(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session)
    pedidos = _sefaz(
        monkeypatch,
        resp([doc(1, "procNFe", proc_nfe())], 1, 2),
        resp([doc(2, "procNFe", proc_nfe(CH2))], 2, 2),
    )
    while await coleta.consultar_um_cursor(db_session):
        pass
    c = await _cursor(db_session, empresa)
    assert (c.ultimo_nsu, c.em_carga) == (2, False)
    assert [p[1] for p in pedidos if p[0] == "nfe"] == [0, 1]


async def test_trocar_o_cnpj_recomeca_o_cursor(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session)
    _sefaz(monkeypatch, resp([], 9, 9, c_stat="137"))
    await coleta.consultar_um_cursor(db_session)
    empresa.cnpj = "99888777000166"
    await db_session.commit()
    await _vencer(db_session, empresa)
    pedidos = _sefaz(monkeypatch)
    await coleta.consultar_um_cursor(db_session)
    assert pedidos[0][1] == 0
