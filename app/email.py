from email.message import EmailMessage

import aiosmtplib

from app.config import get_settings


async def enviar_convite(destinatario: str, link: str) -> None:
    settings = get_settings()
    mensagem = EmailMessage()
    mensagem["From"] = settings.smtp_user
    mensagem["To"] = destinatario
    mensagem["Subject"] = "Convite - NFS-e Automatizada"
    mensagem.set_content(
        "Voce foi convidado a acessar o sistema de NFS-e.\n\n"
        f"Clique no link abaixo para aceitar o convite:\n{link}\n\n"
        "Este link expira em 7 dias."
    )
    await aiosmtplib.send(
        mensagem,
        hostname=settings.smtp_host,
        port=settings.smtp_port,
        username=settings.smtp_user,
        password=settings.smtp_password,
        use_tls=True,
    )


async def enviar_redefinicao_senha(destinatario: str, link: str) -> None:
    settings = get_settings()
    mensagem = EmailMessage()
    mensagem["From"] = settings.smtp_user
    mensagem["To"] = destinatario
    mensagem["Subject"] = "Redefinir senha - NFS-e Automatizada"
    mensagem.set_content(
        "Recebemos um pedido para redefinir a senha da sua conta.\n\n"
        f"Clique no link abaixo para escolher uma nova senha:\n{link}\n\n"
        "Este link expira em 1 hora. Se voce nao pediu essa redefinicao, "
        "pode ignorar este e-mail."
    )
    await aiosmtplib.send(
        mensagem,
        hostname=settings.smtp_host,
        port=settings.smtp_port,
        username=settings.smtp_user,
        password=settings.smtp_password,
        use_tls=True,
    )


async def enviar_confirmacao_destinatario(destinatario: str, link: str, empresa: str | None = None) -> None:
    settings = get_settings()
    mensagem = EmailMessage()
    mensagem["From"] = settings.smtp_user
    mensagem["To"] = destinatario
    mensagem["Subject"] = "Confirme o recebimento dos XMLs - NFS-e Automatizada"
    mensagem.set_content(
        "Este e-mail foi indicado para receber e GUARDAR os XMLs de notas fiscais de entrada "
        f"(NF-e e CT-e) da empresa {empresa or 'que o cadastrou'}. O sistema guarda os arquivos so por um tempo e depois os apaga: "
        "quem recebe por e-mail e responsavel por manter a guarda legal.\n\n"
        f"Para confirmar que voce recebe e guarda esses arquivos, abra o link e clique em Confirmar:\n{link}\n\n"
        "Se voce nao reconhece este pedido, ignore este e-mail: sem a confirmacao nada sera enviado."
    )
    await aiosmtplib.send(
        mensagem, hostname=settings.smtp_host, port=settings.smtp_port,
        username=settings.smtp_user, password=settings.smtp_password, use_tls=True,
    )


async def enviar_zip_entrada(
    destinatarios: list[str], assunto: str, corpo: str, nome_zip: str, conteudo_zip: bytes,
) -> None:
    """Uma unica mensagem com todos os destinatarios; levanta a excecao do aiosmtplib em falha."""
    settings = get_settings()
    mensagem = EmailMessage()
    mensagem["From"] = settings.smtp_user
    mensagem["To"] = ", ".join(destinatarios)
    mensagem["Subject"] = assunto
    mensagem.set_content(corpo)
    mensagem.add_attachment(conteudo_zip, maintype="application", subtype="zip", filename=nome_zip)
    resultado = await aiosmtplib.send(
        mensagem, hostname=settings.smtp_host, port=settings.smtp_port,
        username=settings.smtp_user, password=settings.smtp_password, use_tls=True,
    )
    # Recusa de apenas alguns destinatarios nao levanta no aiosmtplib: vem no retorno. Tratar
    # como falha evita marcar como enviado o que um dos guardioes nao recebeu.
    recusados = resultado[0] if resultado else {}
    if recusados:
        raise RuntimeError(f"destinatário(s) recusado(s) pelo servidor de e-mail: {', '.join(recusados)}")
