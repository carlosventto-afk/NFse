"""Plano do usuário: admin da plataforma troca o plano de um usuário existente,
e o próprio admin da plataforma cadastra empresas sem plano e sem limite."""
import functools
import uuid

import pytest
from httpx import ASGITransport, AsyncClient

from app.db import get_db
from app.main import app
from app.security import criar_token
from scripts.criar_empresa import criar_empresa
from tests.test_usuarios import _criar_admin_plataforma, _criar_plano, _yield_session
from app.crypto import hash_senha
from app.models import Usuario


def _pfx_teste_base64(cnpj: str) -> str:
    import base64
    from datetime import datetime, timedelta, timezone

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs12
    from cryptography.x509.oid import NameOID

    chave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nome = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"EMPRESA TESTE LTDA:{cnpj}")])
    agora = datetime.now(timezone.utc)
    certificado = (
        x509.CertificateBuilder().subject_name(nome).issuer_name(nome).public_key(chave.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(agora)
        .not_valid_after(agora + timedelta(days=365)).sign(chave, hashes.SHA256())
    )
    pfx = pkcs12.serialize_key_and_certificates(
        name=b"teste", key=chave, cert=certificado, cas=None,
        encryption_algorithm=serialization.BestAvailableEncryption(b"senha123"),
    )
    return base64.b64encode(pfx).decode()


async def _put_plano(db_session, token, corpo):
    app.dependency_overrides[get_db] = functools.partial(_yield_session, db_session)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.put("/api/usuarios/plano", json=corpo, headers={"Authorization": f"Bearer {token}"})
    finally:
        app.dependency_overrides.clear()


async def _usuario(db_session, email="cliente@teste.com", plano=None):
    usuario = Usuario(email=email, senha_hash=hash_senha("senha-forte-123"), plano_id=plano.id if plano else None)
    db_session.add(usuario)
    await db_session.commit()
    await db_session.refresh(usuario)
    return usuario


@pytest.mark.asyncio
async def test_admin_da_plataforma_vincula_plano_a_usuario_existente(db_session):
    plano = await _criar_plano(db_session, nome="Profissional", limite_empresas=3)
    usuario = await _usuario(db_session)
    token = criar_token(await _criar_admin_plataforma(db_session))

    resposta = await _put_plano(db_session, token, {"email": " Cliente@Teste.com ", "plano_id": str(plano.id)})

    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["plano_id"] == str(plano.id)
    await db_session.refresh(usuario)
    assert usuario.plano_id == plano.id


@pytest.mark.asyncio
async def test_trocar_plano_de_usuario_inexistente_devolve_404(db_session):
    plano = await _criar_plano(db_session)
    token = criar_token(await _criar_admin_plataforma(db_session))
    resposta = await _put_plano(db_session, token, {"email": "ninguem@teste.com", "plano_id": str(plano.id)})
    assert resposta.status_code == 404


@pytest.mark.asyncio
async def test_trocar_para_plano_inexistente_devolve_422(db_session):
    await _usuario(db_session)
    token = criar_token(await _criar_admin_plataforma(db_session))
    resposta = await _put_plano(db_session, token, {"email": "cliente@teste.com", "plano_id": str(uuid.uuid4())})
    assert resposta.status_code == 422


@pytest.mark.asyncio
async def test_so_admin_da_plataforma_troca_plano(db_session):
    plano = await _criar_plano(db_session)
    usuario = await _usuario(db_session)
    resposta = await _put_plano(db_session, criar_token(usuario), {"email": "cliente@teste.com", "plano_id": str(plano.id)})
    assert resposta.status_code == 403


@pytest.mark.asyncio
async def test_admin_da_plataforma_cadastra_empresas_sem_plano_e_sem_limite(db_session):
    admin = await _criar_admin_plataforma(db_session, email="dono@teste.com")
    for cnpj in ("12345678000199", "98765432000199"):
        empresa = await criar_empresa(
            db_session, cnpj=cnpj, inscricao_municipal=None, municipio_ibge="1600303", op_simp_nac=3,
            codigo_tributacao="", descricao_servico_padrao="", ambiente="homologacao",
            pfx_base64=_pfx_teste_base64(cnpj), senha_certificado="senha123",
            webhook_token=f"token-{cnpj}", titular_email="dono@teste.com",
        )
        assert empresa.titular_id == admin.id
