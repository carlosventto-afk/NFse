from decimal import Decimal
from io import BytesIO

from lxml import etree
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

_NFE_NS = "http://www.portalfiscal.inf.br/nfe"


def _qrcode_da_nfce(xml_nfe: bytes | None) -> tuple[str, str] | None:
    """(URL do QR Code, URL de consulta) gravadas no infNFeSupl da NFC-e."""
    if not xml_nfe:
        return None
    try:
        supl = etree.fromstring(xml_nfe).find(f".//{{{_NFE_NS}}}infNFeSupl")
    except etree.XMLSyntaxError:
        return None
    if supl is None:
        return None
    return supl.findtext(f"{{{_NFE_NS}}}qrCode") or "", supl.findtext(f"{{{_NFE_NS}}}urlChave") or ""

from app.models import Cliente, Empresa, EmissaoNfe, ItemEmissaoNfe, Produto


def gerar_danfe_fallback(
    emissao: EmissaoNfe,
    empresa: Empresa,
    cliente: Cliente | None,
    itens: list[tuple[ItemEmissaoNfe, Produto]],
) -> bytes:
    """Representacao propria da NF-e quando a SEFAZ nao responde.

    Nao e o DANFE oficial nem o documento fiscal (o XML e) — e so uma
    representacao legivel. `EmissaoNfe`/`ItemEmissaoNfe` nao tem relacionamento
    ORM entre si (ver app/worker.py), por isso o destinatario e os itens
    chegam como parametros em vez de serem consultados aqui.
    """
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    largura, altura = A4

    y = altura - 50
    pdf.setFont("Helvetica-Bold", 14)
    nfce = getattr(emissao, "modelo", 55) == 65
    pdf.drawString(50, y, "NFC-e — Representacao" if nfce else "NF-e — Representacao (DANFE indisponivel)")
    y -= 30

    pdf.setFont("Helvetica", 10)
    valor_total = sum((item.valor_total for item, _ in itens), Decimal("0"))
    linhas = [
        f"Emitente: CNPJ {empresa.cnpj}",
        f"Serie/Numero: {emissao.serie}/{emissao.numero}",
        f"Chave de acesso: {emissao.chave_acesso or '-'}",
        f"Destinatario: {cliente.nome} ({cliente.cpf_cnpj or 'nao informado'})"
        if cliente else "Consumidor nao identificado",
    ]
    for linha in linhas:
        pdf.drawString(50, y, linha)
        y -= 20

    y -= 10
    pdf.setFont("Helvetica-Bold", 10)
    pdf.drawString(50, y, "Itens")
    y -= 20
    pdf.setFont("Helvetica", 10)
    for item, produto in itens:
        linha = (
            f"{produto.descricao} — CFOP {item.cfop} — Qtd {item.quantidade} x "
            f"R$ {item.valor_unitario:.2f} = R$ {item.valor_total:.2f}"
        )
        pdf.drawString(50, y, linha)
        y -= 20

    y -= 10
    pdf.setFont("Helvetica-Bold", 10)
    pdf.drawString(50, y, f"Valor total: R$ {valor_total:.2f}")

    qrcode = _qrcode_da_nfce(emissao.xml_nfe) if nfce else None
    if qrcode and qrcode[0]:
        url_qrcode, url_chave = qrcode
        lado = 140
        widget = QrCodeWidget(url_qrcode)
        x0, y0, x1, y1 = widget.getBounds()
        desenho = Drawing(lado, lado, transform=[lado / (x1 - x0), 0, 0, lado / (y1 - y0), 0, 0])
        desenho.add(widget)
        y -= 30 + lado
        renderPDF.draw(desenho, pdf, 50, y)
        pdf.setFont("Helvetica", 9)
        pdf.drawString(50, y - 15, f"Consulte pela chave de acesso em {url_chave}")

    pdf.showPage()
    pdf.save()
    return buffer.getvalue()
