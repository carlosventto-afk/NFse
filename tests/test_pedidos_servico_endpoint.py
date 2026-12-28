import functools
import uuid
from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient

from app.db import get_db
from app.main import app
from app.models import Cliente, Emissao, OrigemEmissao, PapelUsuario, StatusEmissao
from app.security import criar_token
from tests.apoio import criar_empresa_titular


async def _yield_session(session):
    yield session


@asynccontextmanager
async def _cliente_http(db_session):
    app.dependency_overrides[get_db] = functools.partial(_yield_session, db_session)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield client
    finally:
        app.dependency_overrides.clear()


def _auth(usuario, empresa, papel=PapelUsuario.admin):
    return {"Authorization": f"Bearer {criar_token(usuario, empresa_id=empresa.id, papel=papel)}"}


async def _pedido(db_session, empresa, status=StatusEmissao.aguardando_emissao, valor="10.00", **kw):
    emissao = Emissao(
        empresa_id=empresa.id, origem=OrigemEmissao.csv, status=status,
        serie=None, numero=None, descricao="Servico", valor=Decimal(valor),
        competencia=date(2026, 8, 1), **kw,
    )
    db_session.add(emissao)
    await db_session.commit()
    await db_session.refresh(emissao)
    return emissao


@pytest.mark.asyncio
async def test_lista_so_aguardando_da_propria_empresa(db_session):
    empresa, titular = await criar_empresa_titular(db_session)
    outra, _ = await criar_empresa_titular(db_session, cnpj="22222222000192", email_titular="b-ped@teste.com")
    meu = await _pedido(db_session, empresa)
    await _pedido(db_session, empresa, status=StatusEmissao.recusado)
    await _pedido(db_session, empresa, status=StatusEmissao.pendente)
    await _pedido(db_session, outra)
    async with _cliente_http(db_session) as client:
        r = await client.get("/api/pedidos-servico", headers=_auth(titular, empresa))
    assert r.status_code == 200
    assert [p["id"] for p in r.json()] == [str(meu.id)]


@pytest.mark.asyncio
async def test_lista_recusados_com_filtro(db_session):
    empresa, titular = await criar_empresa_titular(db_session)
    await _pedido(db_session, empresa)
    recusado = await _pedido(db_session, empresa, status=StatusEmissao.recusado)
    async with _cliente_http(db_session) as client:
        r = await client.get("/api/pedidos-servico?status=recusado", headers=_auth(titular, empresa))
    assert [p["id"] for p in r.json()] == [str(recusado.id)]


@pytest.mark.asyncio
async def test_patch_vincula_cliente_e_descricao(db_session):
    empresa, titular = await criar_empresa_titular(db_session)
    cliente = Cliente(empresa_id=empresa.id, nome="Maria")
    db_session.add(cliente)
    await db_session.commit()
    pedido = await _pedido(db_session, empresa)
    async with _cliente_http(db_session) as client:
        r = await client.patch(
            f"/api/pedidos-servico/{pedido.id}", headers=_auth(titular, empresa),
            json={"cliente_id": str(cliente.id), "descricao": "Nova descricao"},
        )
    assert r.status_code == 200
    assert r.json()["cliente_nome"] == "Maria"
    assert r.json()["descricao"] == "Nova descricao"


@pytest.mark.asyncio
async def test_patch_cliente_de_outra_empresa_422(db_session):
    empresa, titular = await criar_empresa_titular(db_session)
    outra, _ = await criar_empresa_titular(db_session, cnpj="22222222000192", email_titular="b-ped@teste.com")
    cliente = Cliente(empresa_id=outra.id, nome="Alheio")
    db_session.add(cliente)
    await db_session.commit()
    pedido = await _pedido(db_session, empresa)
    async with _cliente_http(db_session) as client:
        r = await client.patch(
            f"/api/pedidos-servico/{pedido.id}", headers=_auth(titular, empresa),
            json={"cliente_id": str(cliente.id)},
        )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_patch_fora_de_aguardando_409(db_session):
    empresa, titular = await criar_empresa_titular(db_session)
    pedido = await _pedido(db_session, empresa, status=StatusEmissao.recusado)
    async with _cliente_http(db_session) as client:
        r = await client.patch(
            f"/api/pedidos-servico/{pedido.id}", headers=_auth(titular, empresa),
            json={"descricao": "x"},
        )
    assert r.status_code == 409


@pytest.mark.asyncio
async def test_aprovar_em_bloco_reserva_numeros_distintos_e_pula_repetidos(db_session):
    empresa, titular = await criar_empresa_titular(db_session)
    a = await _pedido(db_session, empresa)
    b = await _pedido(db_session, empresa)
    async with _cliente_http(db_session) as client:
        r = await client.post(
            "/api/pedidos-servico/aprovar", headers=_auth(titular, empresa),
            json={"ids": [str(a.id), str(a.id), str(b.id)]},
        )
    assert r.status_code == 200
    assert r.json() == {"processadas": 2, "puladas": 1}
    await db_session.refresh(a)
    await db_session.refresh(b)
    assert a.status == b.status == StatusEmissao.pendente
    assert a.numero is not None and b.numero is not None and a.numero != b.numero


@pytest.mark.asyncio
async def test_aprovar_de_outra_empresa_conta_como_pulada(db_session):
    empresa, titular = await criar_empresa_titular(db_session)
    outra, _ = await criar_empresa_titular(db_session, cnpj="22222222000192", email_titular="b-ped@teste.com")
    alheio = await _pedido(db_session, outra)
    async with _cliente_http(db_session) as client:
        r = await client.post(
            "/api/pedidos-servico/aprovar", headers=_auth(titular, empresa),
            json={"ids": [str(alheio.id), str(uuid.uuid4())]},
        )
    assert r.json() == {"processadas": 0, "puladas": 2}
    await db_session.refresh(alheio)
    assert alheio.status == StatusEmissao.aguardando_emissao
    assert alheio.numero is None


@pytest.mark.asyncio
async def test_recusar_mantem_linha_e_nao_gasta_numero(db_session):
    empresa, titular = await criar_empresa_titular(db_session)
    pedido = await _pedido(db_session, empresa)
    ja_pendente = await _pedido(db_session, empresa, status=StatusEmissao.pendente)
    async with _cliente_http(db_session) as client:
        r = await client.post(
            "/api/pedidos-servico/recusar", headers=_auth(titular, empresa),
            json={"ids": [str(pedido.id), str(ja_pendente.id)]},
        )
    assert r.json() == {"processadas": 1, "puladas": 1}
    await db_session.refresh(pedido)
    await db_session.refresh(ja_pendente)
    assert pedido.status == StatusEmissao.recusado
    assert pedido.numero is None
    assert ja_pendente.status == StatusEmissao.pendente


@pytest.mark.asyncio
async def test_reabrir_recusado_volta_a_aguardando(db_session):
    empresa, titular = await criar_empresa_titular(db_session)
    pedido = await _pedido(db_session, empresa, status=StatusEmissao.recusado)
    async with _cliente_http(db_session) as client:
        r = await client.post(
            "/api/pedidos-servico/reabrir", headers=_auth(titular, empresa),
            json={"ids": [str(pedido.id)]},
        )
    assert r.json() == {"processadas": 1, "puladas": 0}
    await db_session.refresh(pedido)
    assert pedido.status == StatusEmissao.aguardando_emissao


@pytest.mark.asyncio
async def test_operador_aprova_mas_so_admin_altera_modo(db_session):
    empresa, operador = await criar_empresa_titular(
        db_session, email_titular="op-ped@teste.com", papel_vinculo=PapelUsuario.operador,
    )
    pedido = await _pedido(db_session, empresa)
    h = _auth(operador, empresa, PapelUsuario.operador)
    async with _cliente_http(db_session) as client:
        r1 = await client.post("/api/pedidos-servico/aprovar", headers=h, json={"ids": [str(pedido.id)]})
        r2 = await client.put("/api/pedidos-servico/configuracao", headers=h, json={"modo_emissao": "automatico"})
        r3 = await client.get("/api/pedidos-servico/configuracao", headers=h)
    assert r1.status_code == 200 and r1.json()["processadas"] == 1
    assert r2.status_code == 403
    assert r3.status_code == 200 and r3.json() == {"modo_emissao": "manual"}


@pytest.mark.asyncio
async def test_admin_altera_modo(db_session):
    empresa, titular = await criar_empresa_titular(db_session)
    async with _cliente_http(db_session) as client:
        r = await client.put(
            "/api/pedidos-servico/configuracao", headers=_auth(titular, empresa),
            json={"modo_emissao": "automatico"},
        )
        g = await client.get("/api/pedidos-servico/configuracao", headers=_auth(titular, empresa))
    assert r.status_code == 200 and g.json() == {"modo_emissao": "automatico"}


@pytest.mark.asyncio
async def test_configuracao_valor_invalido_422(db_session):
    empresa, titular = await criar_empresa_titular(db_session)
    async with _cliente_http(db_session) as client:
        r = await client.put(
            "/api/pedidos-servico/configuracao", headers=_auth(titular, empresa),
            json={"modo_emissao": "talvez"},
        )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_patch_copia_cliente_para_o_tomador_e_dps_recebe_tomador(db_session):
    from app.adapters.dps_builder import DadosEmissao, montar_dps_data
    from app.models import Empresa

    empresa, titular = await criar_empresa_titular(db_session)
    cliente = Cliente(empresa_id=empresa.id, nome="Maria", cpf_cnpj="98765432100", email="m@x.com")
    db_session.add(cliente)
    await db_session.commit()
    pedido = await _pedido(db_session, empresa)
    async with _cliente_http(db_session) as client:
        r = await client.patch(
            f"/api/pedidos-servico/{pedido.id}", headers=_auth(titular, empresa),
            json={"cliente_id": str(cliente.id)},
        )
    assert r.status_code == 200
    await db_session.refresh(pedido)
    assert (pedido.tomador_cpf_cnpj, pedido.tomador_nome, pedido.tomador_email) == (
        "98765432100", "Maria", "m@x.com",
    )
    # Mesmo caminho do worker (app/worker.py): DPS montada a partir dos campos da emissao.
    empresa_db = await db_session.get(Empresa, empresa.id)
    dados = DadosEmissao(
        tomador_cpf_cnpj=pedido.tomador_cpf_cnpj, tomador_nome=pedido.tomador_nome,
        tomador_email=pedido.tomador_email, descricao=pedido.descricao, valor=pedido.valor,
        competencia=pedido.competencia, dh_emi=pedido.dh_emi_original,
    )
    dps = montar_dps_data(empresa_db, "1", 1, dados)
    assert dps.toma_cpf_cnpj == "98765432100"
    assert dps.toma_nome == "Maria"


@pytest.mark.asyncio
async def test_patch_cliente_sem_documento_copia_nome_e_email_sem_erro(db_session):
    empresa, titular = await criar_empresa_titular(db_session)
    cliente = Cliente(empresa_id=empresa.id, nome="Sem Doc", email="s@x.com")
    db_session.add(cliente)
    await db_session.commit()
    pedido = await _pedido(db_session, empresa)
    async with _cliente_http(db_session) as client:
        r = await client.patch(
            f"/api/pedidos-servico/{pedido.id}", headers=_auth(titular, empresa),
            json={"cliente_id": str(cliente.id)},
        )
    assert r.status_code == 200
    await db_session.refresh(pedido)
    assert (pedido.tomador_cpf_cnpj, pedido.tomador_nome, pedido.tomador_email) == (None, "Sem Doc", "s@x.com")


@pytest.mark.asyncio
async def test_patch_cliente_padrao_csv_nao_copia_tomador(db_session):
    empresa, titular = await criar_empresa_titular(db_session)
    padrao = Cliente(empresa_id=empresa.id, nome="Consumidor CSV", eh_padrao_csv=True)
    db_session.add(padrao)
    await db_session.commit()
    pedido = await _pedido(db_session, empresa)
    async with _cliente_http(db_session) as client:
        r = await client.patch(
            f"/api/pedidos-servico/{pedido.id}", headers=_auth(titular, empresa),
            json={"cliente_id": str(padrao.id)},
        )
    assert r.status_code == 200
    await db_session.refresh(pedido)
    assert (pedido.tomador_cpf_cnpj, pedido.tomador_nome, pedido.tomador_email) == (None, None, None)


@pytest.mark.asyncio
async def test_patch_pedido_de_outra_empresa_404(db_session):
    empresa, titular = await criar_empresa_titular(db_session)
    outra, _ = await criar_empresa_titular(db_session, cnpj="22222222000192", email_titular="b-ped@teste.com")
    alheio = await _pedido(db_session, outra)
    async with _cliente_http(db_session) as client:
        r = await client.patch(
            f"/api/pedidos-servico/{alheio.id}", headers=_auth(titular, empresa),
            json={"descricao": "x"},
        )
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_aprovar_em_bloco_numera_na_ordem_da_venda(db_session):
    empresa, titular = await criar_empresa_titular(db_session)
    # Criados fora de ordem de data; ids (uuid) aleatorios nao podem ditar a numeracao.
    datas = [date(2026, 8, d) for d in (9, 3, 7, 1, 5, 8, 2, 6)]
    pedidos = [await _pedido(db_session, empresa, data_vencimento=d) for d in datas]
    async with _cliente_http(db_session) as client:
        r = await client.post(
            "/api/pedidos-servico/aprovar", headers=_auth(titular, empresa),
            json={"ids": [str(p.id) for p in pedidos]},
        )
    assert r.json() == {"processadas": 8, "puladas": 0}
    for p in pedidos:
        await db_session.refresh(p)
    por_numero = sorted(pedidos, key=lambda p: p.numero)
    assert [p.data_vencimento for p in por_numero] == sorted(datas)
