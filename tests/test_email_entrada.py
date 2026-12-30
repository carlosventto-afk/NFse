import zipfile
from io import BytesIO

from app import email as modulo_email


async def test_enviar_zip_anexa_o_arquivo_com_nome_e_destinatarios(monkeypatch):
    enviados = []

    async def falso(mensagem, **kwargs):
        enviados.append(mensagem)

    monkeypatch.setattr(modulo_email.aiosmtplib, "send", falso)
    conteudo = b"PK-conteudo"
    await modulo_email.enviar_zip_entrada(
        ["a@x.com", "b@y.com"], "XMLs recebidos", "Segue.", "entrada-2026-12-29.zip", conteudo)

    (msg,) = enviados
    assert msg["To"] == "a@x.com, b@y.com" and msg["Subject"] == "XMLs recebidos"
    (anexo,) = list(msg.iter_attachments())
    assert anexo.get_filename() == "entrada-2026-12-29.zip"
    assert anexo.get_content() == conteudo


async def test_confirmacao_leva_o_link(monkeypatch):
    enviados = []

    async def falso(mensagem, **kwargs):
        enviados.append(mensagem)

    monkeypatch.setattr(modulo_email.aiosmtplib, "send", falso)
    await modulo_email.enviar_confirmacao_destinatario("a@x.com", "https://app/confirmar-destinatario?token=abc", "Empresa Tal Ltda")
    corpo = enviados[0].get_content()
    assert "https://app/confirmar-destinatario?token=abc" in corpo and "Empresa Tal Ltda" in corpo


async def test_recusa_parcial_de_destinatario_levanta(monkeypatch):
    async def falso(mensagem, **kwargs):
        return {"b@y.com": (550, "recusado")}, "250 ok"

    monkeypatch.setattr(modulo_email.aiosmtplib, "send", falso)
    import pytest
    with pytest.raises(RuntimeError, match="b@y.com"):
        await modulo_email.enviar_zip_entrada(["a@x.com", "b@y.com"], "s", "c", "z.zip", b"x")
