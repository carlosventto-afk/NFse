"""Monitor de NFS-e: coleta no Ambiente de Dados Nacional e conferencia."""
import asyncio
import base64
import functools
import gzip
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

import app.monitor_nfse as monitor
from app.config import get_settings
from app.crypto import cifrar
from app.db import get_db
from app.leitura_nfse import ler_nota
from app.main import app
from app.models import (
    Emissao, EventoNotaNacional, MonitorNfse, NotaNacional, OrigemEmissao, PapelUsuario, StatusEmissao,
)
from app.security import criar_token
from nfse_core.adn import AdnClient, AdnRejeicao, ler_distribuicao
from nfse_core import SefinError
from tests.apoio import criar_empresa_titular

CNPJ = "11222333000181"
OUTRO = "99888777000166"


def chave(n: int) -> str:
    return str(n).zfill(50)


def nfse(n=1, prest=CNPJ, toma=OUTRO, interm=None, valor="500.00", aplic="EmissorWeb_1.6.0.0",
         competencia="2026-10-09", retido="1", iss=None) -> bytes:
    bloco_iss = f"<vISSQN>{iss}</vISSQN>" if iss else ""
    bloco_int = f"<interm><CNPJ>{interm}</CNPJ><xNome>Intermediadora</xNome></interm>" if interm else ""
    return (
        '<NFSe xmlns="http://www.sped.fazenda.gov.br/nfse">'
        f'<infNFSe Id="NFS{chave(n)}"><nNFSe>{n}</nNFSe><dhProc>2026-11-07T22:09:58-03:00</dhProc>'
        f"<emit><CNPJ>{prest}</CNPJ><xNome>Prestadora SA</xNome></emit>"
        f"<valores>{bloco_iss}<vLiq>490.00</vLiq></valores>"
        f"<DPS><infDPS><dhEmi>2026-11-07T22:00:00-03:00</dhEmi><verAplic>{aplic}</verAplic>"
        f"<serie>70000</serie><nDPS>137</nDPS><dCompet>{competencia}</dCompet>"
        f"<prest><CNPJ>{prest}</CNPJ></prest><toma><CNPJ>{toma}</CNPJ><xNome>Tomadora Ltda</xNome></toma>{bloco_int}"
        "<serv><cServ><xDescServ>Consultoria</xDescServ></cServ></serv>"
        f"<valores><vServPrest><vServ>{valor}</vServ></vServPrest>"
        f"<trib><tribMun><tpRetISSQN>{retido}</tpRetISSQN></tribMun></trib></valores>"
        "</infDPS></DPS></infNFSe></NFSe>"
    ).encode()


def item(nsu, xml, tipo="NFSE", n=1, evento=None) -> dict:
    return {
        "NSU": nsu, "ChaveAcesso": chave(n), "TipoDocumento": tipo, "TipoEvento": evento,
        "ArquivoXml": base64.b64encode(gzip.compress(xml)).decode(), "DataHoraGeracao": "2026-11-08T10:00:00-03:00",
    }


def lote(*itens) -> dict:
    return {"StatusProcessamento": "DOCUMENTOS_LOCALIZADOS", "LoteDFe": list(itens), "Erros": []}


VAZIO = {"StatusProcessamento": "NENHUM_DOCUMENTO_LOCALIZADO", "LoteDFe": [], "Erros": [{"Codigo": "E2220", "Descricao": "x"}]}


# ---------------------------------------------------------------- nucleo

def test_resposta_vazia_nao_e_erro():
    assert ler_distribuicao(404, VAZIO) == []


def test_rejeicao_traz_o_codigo_do_governo():
    corpo = {"StatusProcessamento": "REJEICAO", "LoteDFe": [], "Erros": [{"Codigo": "E2245", "Descricao": "Nao ha procuracao"}]}
    with pytest.raises(AdnRejeicao) as exc:
        ler_distribuicao(400, corpo)
    assert exc.value.codigo == "E2245"
    assert "Nao ha procuracao" in str(exc.value)


def test_rejeicao_sem_erros_ainda_e_rejeicao():
    with pytest.raises(AdnRejeicao):
        ler_distribuicao(400, {"StatusProcessamento": "REJEICAO", "LoteDFe": [], "Erros": []})


@pytest.mark.parametrize("status, corpo", [(404, {}), (429, {}), (502, {}), (200, {"LoteDFe": []})])
def test_resposta_desconhecida_e_falha_e_nao_lista_vazia(status, corpo):
    with pytest.raises(SefinError):
        ler_distribuicao(status, corpo)


def test_cliente_sempre_informa_o_cnpj_e_pede_lote():
    pedidos = []

    def responder(req):
        pedidos.append(req)
        return httpx.Response(404, json=VAZIO)

    async def rodar():
        cliente = AdnClient("producao", transport=httpx.MockTransport(responder))
        try:
            return await cliente.distribuir(42, CNPJ)
        finally:
            await cliente.close()

    assert asyncio.run(rodar()) == []
    assert str(pedidos[0].url) == f"https://adn.nfse.gov.br/contribuintes/DFe/42?cnpjConsulta={CNPJ}&lote=true"


def test_le_os_campos_da_nota():
    nota = ler_nota(nfse(n=149, retido="2", iss="10.00"), CNPJ)
    assert (nota.papel, nota.numero, nota.serie_dps, nota.numero_dps) == ("prestador", "149", "70000", "137")
    assert (nota.valor_servico, nota.valor_liquido) == (Decimal("500.00"), Decimal("490.00"))
    assert (nota.iss_retido, nota.valor_iss) == (True, Decimal("10.00"))
    assert nota.competencia == date(2026, 10, 9)
    assert nota.emitida_em == datetime(2026, 11, 8, 1, 9, 58, tzinfo=timezone.utc)
    assert (nota.prestador_doc, nota.prestador_nome) == (CNPJ, "Prestadora SA")
    assert (nota.tomador_doc, nota.tomador_nome) == (OUTRO, "Tomadora Ltda")
    assert nota.emitida_pelo_portal is True


@pytest.mark.parametrize("kwargs, papel", [
    ({"prest": OUTRO, "toma": CNPJ}, "tomador"),
    ({"prest": OUTRO, "toma": "11111111000191", "interm": CNPJ}, "intermediario"),
])
def test_identifica_o_papel_da_empresa(kwargs, papel):
    assert ler_nota(nfse(**kwargs), CNPJ).papel == papel


@pytest.mark.parametrize("xml", [b"nao e xml", b"<NFSe/>", nfse(prest=OUTRO, toma="11111111000191")])
def test_nota_ilegivel_ou_de_terceiros_levanta(xml):
    with pytest.raises(ValueError):
        ler_nota(xml, CNPJ)


# ---------------------------------------------------------------- coleta

async def _empresa(db_session, **kwargs):
    fernet = get_settings().fernet_key
    dados = dict(
        cnpj=CNPJ, certificado_pfx_cifrado=cifrar("pfx", fernet), certificado_senha_cifrada=None,
        certificado_valido_ate=datetime.now(timezone.utc) + timedelta(days=90),
    )
    return await criar_empresa_titular(db_session, **{**dados, **kwargs})


def _adn(monkeypatch, *respostas) -> list:
    """Respostas na ordem: lista de itens, ou excecao. Devolve os (nsu, cnpj) pedidos."""
    fila, pedidos = list(respostas), []

    class Falso:
        def __init__(self, ambiente, *args, **kwargs):
            assert ambiente == "producao"

        async def distribuir(self, nsu, cnpj):
            pedidos.append((nsu, cnpj))
            r = fila.pop(0)
            if isinstance(r, Exception):
                raise r
            return r

        async def close(self):
            pass

    monkeypatch.setattr(monitor, "AdnClient", Falso)
    return pedidos


async def _estado(db_session, empresa) -> MonitorNfse:
    return (await db_session.execute(
        select(MonitorNfse).where(MonitorNfse.empresa_id == empresa.id).execution_options(populate_existing=True)
    )).scalar_one()


async def _notas(db_session) -> list[NotaNacional]:
    return list((await db_session.execute(
        select(NotaNacional).order_by(NotaNacional.nsu).execution_options(populate_existing=True))).scalars())


async def _vencer(db_session, empresa):
    (await _estado(db_session, empresa)).proxima_consulta_em = datetime.now(timezone.utc) - timedelta(seconds=1)
    await db_session.commit()


@pytest.mark.asyncio
async def test_coleta_do_inicio_ate_acabar_e_agenda_para_dali_uma_hora(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session)
    pedidos = _adn(monkeypatch, [item(5, nfse(1), n=1), item(9, nfse(2, prest=OUTRO, toma=CNPJ), n=2)], [])

    assert await monitor.consultar_uma_empresa(db_session) is True
    assert (await _estado(db_session, empresa)).em_carga is True
    assert await monitor.consultar_uma_empresa(db_session) is True
    # Nada vencido: nao consulta de novo.
    assert await monitor.consultar_uma_empresa(db_session) is False

    assert pedidos == [(0, CNPJ), (9, CNPJ)]
    estado = await _estado(db_session, empresa)
    assert (estado.ultimo_nsu, estado.em_carga, estado.novas, estado.ultimo_erro) == (9, False, 2, None)
    assert estado.proxima_consulta_em > datetime.now(timezone.utc) + timedelta(minutes=55)
    assert [n.papel for n in await _notas(db_session)] == ["prestador", "tomador"]


@pytest.mark.asyncio
async def test_documento_repetido_nao_duplica(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session)
    _adn(monkeypatch, [item(5, nfse(1))], [item(6, nfse(1))], [])
    for _i in range(3):
        await monitor.consultar_uma_empresa(db_session)
    assert len(await _notas(db_session)) == 1
    assert (await _estado(db_session, empresa)).novas == 1


@pytest.mark.asyncio
async def test_nsu_que_nao_avanca_nao_vira_laco_infinito(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session)
    _adn(monkeypatch, [item(5, nfse(1))], [item(5, nfse(1))])
    await monitor.consultar_uma_empresa(db_session)
    await monitor.consultar_uma_empresa(db_session)
    assert (await _estado(db_session, empresa)).em_carga is False
    assert await monitor.consultar_uma_empresa(db_session) is False


@pytest.mark.asyncio
@pytest.mark.parametrize("evento_antes", [True, False])
@pytest.mark.parametrize("tipo, situacao", [
    ("CANCELAMENTO", "cancelada"), ("CANCELAMENTO_POR_OFICIO", "cancelada"),
    ("CANCELAMENTO_DEFERIDO_ANALISE_FISCAL", "cancelada"),
    ("CANCELAMENTO_POR_SUBSTITUICAO", "substituida"), ("CONFIRMACAO_TOMADOR", "autorizada"),
])
async def test_evento_acerta_a_situacao_em_qualquer_ordem(db_session, monkeypatch, evento_antes, tipo, situacao):
    await _empresa(db_session)
    nota, evento = item(5, nfse(1)), item(6, b"<evento/>", "EVENTO", evento=tipo)
    if evento_antes:
        nota["NSU"], evento["NSU"] = 6, 5
    _adn(monkeypatch, *([[evento], [nota]] if evento_antes else [[nota, evento]]))
    await monitor.consultar_uma_empresa(db_session)
    if evento_antes:
        await monitor.consultar_uma_empresa(db_session)
    (gravada,) = await _notas(db_session)
    assert gravada.situacao == situacao
    assert len((await db_session.execute(select(EventoNotaNacional))).scalars().all()) == 1


@pytest.mark.asyncio
async def test_documento_ilegivel_fica_guardado_e_nao_trava_os_demais(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session)
    quebrado = item(6, b"x", n=2)
    quebrado["ArquivoXml"] = "isto nao e gzip"
    _adn(monkeypatch, [item(5, b"<NFSe/>", n=1), quebrado, item(7, nfse(3), n=3)])
    await monitor.consultar_uma_empresa(db_session)
    notas = await _notas(db_session)
    assert [n.papel for n in notas] == ["ilegivel", "ilegivel", "prestador"]
    assert notas[0].xml == b"<NFSe/>"
    assert (await _estado(db_session, empresa)).ultimo_nsu == 7


@pytest.mark.asyncio
@pytest.mark.parametrize("erro, espera, trecho", [
    (SefinError("ADN fora do ar"), timedelta(minutes=15), "fora do ar"),
    (AdnRejeicao("E2245", "Nao ha procuracao"), timedelta(hours=6), "não é desta empresa"),
    (AdnRejeicao("E999", "Falha nao tratada"), timedelta(hours=6), "Falha nao tratada"),
])
async def test_falha_guarda_o_motivo_e_nao_perde_a_posicao(db_session, monkeypatch, erro, espera, trecho):
    empresa, _ = await _empresa(db_session)
    _adn(monkeypatch, [item(5, nfse(1))], erro, [])
    await monitor.consultar_uma_empresa(db_session)
    await monitor.consultar_uma_empresa(db_session)
    estado = await _estado(db_session, empresa)
    assert estado.ultimo_nsu == 5
    assert trecho in estado.ultimo_erro
    falta = estado.proxima_consulta_em - datetime.now(timezone.utc)
    assert espera - timedelta(minutes=1) < falta <= espera
    # Voltando ao normal, o aviso some.
    await _vencer(db_session, empresa)
    await monitor.consultar_uma_empresa(db_session)
    assert (await _estado(db_session, empresa)).ultimo_erro is None


@pytest.mark.asyncio
async def test_certificado_vencido_nem_consulta(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session, certificado_valido_ate=datetime.now(timezone.utc) - timedelta(days=1))
    pedidos = _adn(monkeypatch)
    await monitor.consultar_uma_empresa(db_session)
    assert pedidos == []
    assert "vencido" in (await _estado(db_session, empresa)).ultimo_erro


@pytest.mark.asyncio
async def test_certificado_que_nao_decifra_nao_derruba_o_monitor(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session, certificado_pfx_cifrado="lixo")
    _adn(monkeypatch)
    assert await monitor.consultar_uma_empresa(db_session) is True
    assert "certificado" in (await _estado(db_session, empresa)).ultimo_erro.lower()


@pytest.mark.asyncio
async def test_trocar_o_cnpj_recomeca_a_leitura(db_session, monkeypatch):
    empresa, _ = await _empresa(db_session)
    pedidos = _adn(monkeypatch, [item(5, nfse(1))], [])
    await monitor.consultar_uma_empresa(db_session)
    empresa.cnpj = OUTRO
    await db_session.commit()
    await _vencer(db_session, empresa)
    await monitor.consultar_uma_empresa(db_session)
    assert pedidos == [(0, CNPJ), (0, OUTRO)]


@pytest.mark.asyncio
async def test_monitor_lento_nao_segura_a_fila_de_emissao(monkeypatch):
    import app.worker as worker

    voltas = 0

    async def monitor_travado(_fabrica):
        await asyncio.sleep(3600)

    async def passo(_fabrica, nome, _funcao):
        nonlocal voltas
        if nome == "emissao NFS-e":
            voltas += 1
            if voltas == 3:
                raise asyncio.CancelledError
        return False

    monkeypatch.setattr(worker, "loop_monitor", monitor_travado)
    monkeypatch.setattr(worker, "_passo", passo)
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(worker.loop_worker(None, intervalo_segundos=0), timeout=5)
    assert voltas == 3


@pytest.mark.asyncio
async def test_loop_do_monitor_sobrevive_a_erro_inesperado(monkeypatch):
    chamadas = 0

    async def explode(_sessao):
        nonlocal chamadas
        chamadas += 1
        if chamadas == 3:
            raise asyncio.CancelledError
        raise RuntimeError("banco caiu")

    class Fabrica:
        def __call__(self):
            return self

        async def __aenter__(self):
            return object()

        async def __aexit__(self, *args):
            return False

    monkeypatch.setattr(monitor, "consultar_uma_empresa", explode)
    with pytest.raises(asyncio.CancelledError):
        await monitor.loop_monitor(Fabrica(), intervalo_segundos=0)
    assert chamadas == 3


# ---------------------------------------------------------------- API

async def _yield_session(session):
    yield session


@pytest.fixture
def api(db_session):
    app.dependency_overrides[get_db] = functools.partial(_yield_session, db_session)

    async def pedir(metodo, caminho, usuario, empresa, **kwargs):
        token = criar_token(usuario, empresa_id=empresa.id, papel=PapelUsuario.admin)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.request(
                metodo, f"/api/monitor-nfse{caminho}", headers={"Authorization": f"Bearer {token}"}, **kwargs)

    yield pedir
    app.dependency_overrides.clear()


def _emissao(empresa, **kwargs) -> Emissao:
    dados = dict(
        empresa_id=empresa.id, origem=OrigemEmissao.manual, status=StatusEmissao.autorizada, serie="1", numero=9,
        chave_acesso=chave(1), tomador_cpf_cnpj=OUTRO, tomador_nome="Tomadora", descricao="x",
        valor=Decimal("500.00"), competencia=date(2026, 10, 9),
    )
    return Emissao(**{**dados, **kwargs})


@pytest.mark.asyncio
async def test_lista_separa_emitidas_de_tomadas_e_filtra_competencia(db_session, monkeypatch, api):
    empresa, usuario = await _empresa(db_session)
    _adn(monkeypatch, [
        item(1, nfse(1), n=1), item(2, nfse(2, prest=OUTRO, toma=CNPJ), n=2),
        item(3, nfse(3, prest=OUTRO, interm=CNPJ), n=3), item(4, nfse(4, competencia="2026-11-02"), n=4),
    ])
    await monitor.consultar_uma_empresa(db_session)

    emitidas = (await api("GET", "?tipo=emitidas", usuario, empresa)).json()
    assert {n["numero"] for n in emitidas} == {"1", "4"}
    tomadas = (await api("GET", "?tipo=tomadas", usuario, empresa)).json()
    assert {n["papel"] for n in tomadas} == {"tomador", "intermediario"}
    outubro = (await api("GET", "?tipo=emitidas&competencia=2026-10-01", usuario, empresa)).json()
    assert [n["numero"] for n in outubro] == ["1"]


@pytest.mark.asyncio
@pytest.mark.parametrize("xml, emissao, no_sistema, trechos", [
    (nfse(aplic="NFSeKit/1.0"), {}, True, []),
    (nfse(), None, False, []),
    (nfse(), {"valor": Decimal("3000.00"), "tomador_cpf_cnpj": "52998224725"}, True, ["portal", "valor R$ 500,00 (aqui: R$ 3.000,00)", "cliente"]),
])
async def test_confere_a_nota_emitida_com_a_do_sistema(db_session, monkeypatch, api, xml, emissao, no_sistema, trechos):
    empresa, usuario = await _empresa(db_session)
    if emissao is not None:
        db_session.add(_emissao(empresa, **emissao))
        await db_session.commit()
    _adn(monkeypatch, [item(1, xml)])
    await monitor.consultar_uma_empresa(db_session)
    (nota,) = (await api("GET", "?tipo=emitidas", usuario, empresa)).json()
    assert nota["no_sistema"] is no_sistema
    assert len(nota["alertas"]) == len(trechos)
    for trecho, alerta in zip(trechos, nota["alertas"]):
        assert trecho in alerta


@pytest.mark.asyncio
async def test_avisa_quando_foi_cancelada_fora_e_nao_mexe_na_emissao(db_session, monkeypatch, api):
    empresa, usuario = await _empresa(db_session)
    emissao = _emissao(empresa)
    db_session.add(emissao)
    await db_session.commit()
    _adn(monkeypatch, [item(1, nfse(aplic="NFSeKit/1.0")), item(2, b"<evento/>", "EVENTO", evento="CANCELAMENTO")])
    await monitor.consultar_uma_empresa(db_session)
    (nota,) = (await api("GET", "?tipo=emitidas", usuario, empresa)).json()
    assert nota["situacao"] == "cancelada"
    assert any("cancelada no governo" in a for a in nota["alertas"])
    await db_session.refresh(emissao)
    assert emissao.status == StatusEmissao.autorizada


@pytest.mark.asyncio
async def test_status_atualizar_e_xml(db_session, monkeypatch, api):
    empresa, usuario = await _empresa(db_session)
    inicial = (await api("GET", "/status", usuario, empresa)).json()
    assert inicial["ultima_consulta_em"] is None and inicial["consultando"] is True

    _adn(monkeypatch, [item(1, nfse(1), n=1), item(2, b"<NFSe/>", n=2)], [])
    await monitor.consultar_uma_empresa(db_session)
    await monitor.consultar_uma_empresa(db_session)
    status = (await api("GET", "/status", usuario, empresa)).json()
    assert (status["consultando"], status["novas"], status["ilegiveis"]) == (False, 2, 1)

    # Recem-consultado: nao martela o governo.
    await api("POST", "/atualizar", usuario, empresa)
    assert await monitor.consultar_uma_empresa(db_session) is False
    estado = await _estado(db_session, empresa)
    estado.ultima_consulta_em = datetime.now(timezone.utc) - timedelta(minutes=5)
    await db_session.commit()
    resposta = await api("POST", "/atualizar", usuario, empresa)
    assert resposta.status_code == 202 and resposta.json()["consultando"] is True

    nota = (await _notas(db_session))[0]
    xml = await api("GET", f"/{nota.id}/xml", usuario, empresa)
    assert xml.content == nfse(1)
    assert f"{chave(1)}.xml" in xml.headers["content-disposition"]


@pytest.mark.asyncio
async def test_empresa_nao_ve_nota_de_outra(db_session, monkeypatch, api):
    await _empresa(db_session)
    outra, usuario = await criar_empresa_titular(
        db_session, cnpj=OUTRO, email_titular="outra@teste.com", certificado_valido_ate=datetime.now(timezone.utc) + timedelta(days=9))
    db_session.add(MonitorNfse(empresa_id=outra.id, cnpj=OUTRO,
                               proxima_consulta_em=datetime.now(timezone.utc) + timedelta(days=1)))
    await db_session.commit()
    _adn(monkeypatch, [item(1, nfse(1))])
    await monitor.consultar_uma_empresa(db_session)
    (nota,) = await _notas(db_session)
    assert (await api("GET", "?tipo=emitidas", usuario, outra)).json() == []
    assert (await api("GET", f"/{nota.id}/xml", usuario, outra)).status_code == 404
