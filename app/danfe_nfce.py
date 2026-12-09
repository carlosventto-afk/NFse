"""DANFE NFC-e em bobina de 80 mm (impressora térmica).

Segue as divisões do Manual de Especificações Técnicas do DANFE NFC-e e
QR Code:

    I    cabeçalho do emitente
    II   identificação do documento
    III  detalhe da venda (itens)
    IV   totais e pagamento
    V    consulta pela chave de acesso
    VI   consumidor
    VII  número, série, emissão e protocolo
    VIII mensagem fiscal (ambiente de homologação)
    IX   QR Code
    X    informações de interesse do contribuinte

Tudo vem do XML autorizado (nfeProc), que é o documento fiscal: o cupom
mostra exatamente o que a SEFAZ autorizou, mesmo que o cadastro mude depois.
A altura da página acompanha o conteúdo (a bobina é contínua): o cupom é
montado duas vezes, a primeira só para medir.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from io import BytesIO

from lxml import etree
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from app.schemas import FORMAS_PAGAMENTO_NFE

_NS = "http://www.portalfiscal.inf.br/nfe"
_LARGURA = 80 * mm
_MARGEM = 4 * mm
_UTIL = _LARGURA - 2 * _MARGEM
_FONTE, _FONTE_NEGRITO = "Helvetica", "Helvetica-Bold"
_LADO_QRCODE = 35 * mm  # o manual pede no mínimo 25 mm


def _t(no: etree._Element | None, caminho: str) -> str:
    if no is None:
        return ""
    return (no.findtext("/".join(f"{{{_NS}}}{p}" for p in caminho.split("/"))) or "").strip()


def _dinheiro(valor: str) -> str:
    numero = Decimal(valor or "0")
    return f"{numero:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _quantidade(valor: str) -> str:
    numero = Decimal(valor or "0").normalize()
    texto = f"{numero:f}"
    return texto.replace(".", ",")


def _data_hora(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M:%S")
    except ValueError:
        return iso


def _cnpj(doc: str) -> str:
    return f"{doc[:2]}.{doc[2:5]}.{doc[5:8]}/{doc[8:12]}-{doc[12:]}" if len(doc) == 14 else doc


def _cpf(doc: str) -> str:
    return f"{doc[:3]}.{doc[3:6]}.{doc[6:9]}-{doc[9:]}" if len(doc) == 11 else doc


class _Cupom:
    """Escreve de cima para baixo. Sem `pdf`, só mede a altura."""

    def __init__(self, pdf: canvas.Canvas | None = None, topo: float = 0):
        self.pdf = pdf
        self.y = topo

    def _quebrar(self, texto: str, fonte: str, tamanho: float, largura: float) -> list[str]:
        linhas, atual = [], ""
        for palavra in texto.split():
            tentativa = f"{atual} {palavra}".strip()
            if stringWidth(tentativa, fonte, tamanho) <= largura or not atual:
                atual = tentativa
            else:
                linhas.append(atual)
                atual = palavra
        return linhas + ([atual] if atual else [])

    def texto(self, texto: str, tamanho: float = 7, negrito: bool = False, centro: bool = False) -> None:
        fonte = _FONTE_NEGRITO if negrito else _FONTE
        for linha in self._quebrar(texto, fonte, tamanho, _UTIL) or [""]:
            self.y -= tamanho * 1.25
            if self.pdf:
                self.pdf.setFont(fonte, tamanho)
                if centro:
                    self.pdf.drawCentredString(_LARGURA / 2, self.y, linha)
                else:
                    self.pdf.drawString(_MARGEM, self.y, linha)

    def par(self, esquerda: str, direita: str, tamanho: float = 7, negrito: bool = False) -> None:
        """Rótulo à esquerda e valor alinhado à direita, na mesma linha."""
        fonte = _FONTE_NEGRITO if negrito else _FONTE
        self.y -= tamanho * 1.25
        if self.pdf:
            self.pdf.setFont(fonte, tamanho)
            self.pdf.drawString(_MARGEM, self.y, esquerda)
            self.pdf.drawRightString(_LARGURA - _MARGEM, self.y, direita)

    def separador(self) -> None:
        self.y -= 4
        if self.pdf:
            self.pdf.setDash(1, 2)
            self.pdf.line(_MARGEM, self.y, _LARGURA - _MARGEM, self.y)
            self.pdf.setDash()
        self.y -= 2

    def qrcode(self, conteudo: str) -> None:
        self.y -= _LADO_QRCODE + 4
        if self.pdf:
            widget = QrCodeWidget(conteudo)
            x0, y0, x1, y1 = widget.getBounds()
            desenho = Drawing(
                _LADO_QRCODE, _LADO_QRCODE,
                transform=[_LADO_QRCODE / (x1 - x0), 0, 0, _LADO_QRCODE / (y1 - y0), 0, 0],
            )
            desenho.add(widget)
            renderPDF.draw(desenho, self.pdf, (_LARGURA - _LADO_QRCODE) / 2, self.y)


def _desenhar(c: _Cupom, raiz: etree._Element) -> None:
    inf = raiz.find(f".//{{{_NS}}}infNFe")
    ide, emit, dest = (inf.find(f"{{{_NS}}}{tag}") for tag in ("ide", "emit", "dest"))
    tot = inf.find(f"{{{_NS}}}total/{{{_NS}}}ICMSTot")
    prot = raiz.find(f".//{{{_NS}}}protNFe/{{{_NS}}}infProt")
    supl = raiz.find(f".//{{{_NS}}}infNFeSupl")
    chave = inf.get("Id", "")[3:]

    # I - emitente
    c.texto(_t(emit, "xNome"), 8, negrito=True, centro=True)
    c.texto(f"CNPJ {_cnpj(_t(emit, 'CNPJ'))}  IE {_t(emit, 'IE')}", centro=True)
    ender = emit.find(f"{{{_NS}}}enderEmit")
    c.texto(
        f"{_t(ender, 'xLgr')}, {_t(ender, 'nro')} - {_t(ender, 'xBairro')} - "
        f"{_t(ender, 'xMun')}/{_t(ender, 'UF')}",
        centro=True,
    )
    c.separador()

    # II - identificação do documento
    c.texto("DANFE NFC-e - Documento Auxiliar da Nota Fiscal de Consumidor Eletrônica", 7, negrito=True, centro=True)
    c.separador()

    # III - itens
    c.par("Código  Descrição", "Qtde  Un  Vl unit  Vl total", 6, negrito=True)
    dets = inf.findall(f"{{{_NS}}}det")
    for det in dets:
        prod = det.find(f"{{{_NS}}}prod")
        c.texto(f"{det.get('nItem', '').zfill(3)} {_t(prod, 'cProd')} {_t(prod, 'xProd')}", 6.5)
        c.par(
            "",
            f"{_quantidade(_t(prod, 'qCom'))} {_t(prod, 'uCom')} x {_dinheiro(_t(prod, 'vUnCom'))}"
            f"  {_dinheiro(_t(prod, 'vProd'))}",
            6.5,
        )
    c.separador()

    # IV - totais e pagamento
    c.par("Qtde. total de itens", str(len(dets)))
    c.par("Valor total R$", _dinheiro(_t(tot, "vProd")))
    if Decimal(_t(tot, "vDesc") or "0") > 0:
        c.par("Descontos R$", _dinheiro(_t(tot, "vDesc")))
    c.par("Valor a pagar R$", _dinheiro(_t(tot, "vNF")), negrito=True)
    c.par("FORMA DE PAGAMENTO", "VALOR PAGO R$", 6.5, negrito=True)
    pag = inf.find(f"{{{_NS}}}pag")
    for det_pag in pag.findall(f"{{{_NS}}}detPag") if pag is not None else []:
        codigo = _t(det_pag, "tPag")
        nome = _t(det_pag, "xPag") or FORMAS_PAGAMENTO_NFE.get(codigo, f"Código {codigo}")
        c.par(nome, _dinheiro(_t(det_pag, "vPag")))
    if pag is not None and _t(pag, "vTroco"):
        c.par("Troco R$", _dinheiro(_t(pag, "vTroco")))
    c.separador()

    # V - consulta pela chave
    c.texto("Consulte pela Chave de Acesso em", 6.5, negrito=True, centro=True)
    c.texto(_t(supl, "urlChave"), 6.5, centro=True)
    c.texto(" ".join(chave[i:i + 4] for i in range(0, len(chave), 4)), 6.5, centro=True)
    c.separador()

    # VI - consumidor
    if dest is None:
        c.texto("CONSUMIDOR NÃO IDENTIFICADO", 7, negrito=True, centro=True)
    else:
        doc = _t(dest, "CPF")
        documento = f"CPF: {_cpf(doc)}" if doc else f"CNPJ: {_cnpj(_t(dest, 'CNPJ'))}"
        c.texto(f"CONSUMIDOR {documento} {_t(dest, 'xNome')}".strip(), 7, negrito=True, centro=True)
    c.separador()

    # VII - identificação e protocolo
    c.texto(
        f"NFC-e nº {_t(ide, 'nNF').zfill(9)} Série {_t(ide, 'serie').zfill(3)} {_data_hora(_t(ide, 'dhEmi'))}",
        7, negrito=True, centro=True,
    )
    if prot is not None:
        c.texto(f"Protocolo de autorização: {_t(prot, 'nProt')}", 7, centro=True)
        c.texto(f"Data de autorização: {_data_hora(_t(prot, 'dhRecbto'))}", 7, centro=True)

    # VIII - mensagem fiscal
    if _t(ide, "tpAmb") == "2":
        c.texto("EMITIDA EM AMBIENTE DE HOMOLOGAÇÃO - SEM VALOR FISCAL", 7, negrito=True, centro=True)

    # IX - QR Code
    if _t(supl, "qrCode"):
        c.qrcode(_t(supl, "qrCode"))

    # X - informações de interesse do contribuinte
    if Decimal(_t(tot, "vTotTrib") or "0") > 0:
        c.texto(
            f"Tributos totais incidentes (Lei Federal 12.741/2012): R$ {_dinheiro(_t(tot, 'vTotTrib'))}", 6, centro=True,
        )
    inf_cpl = _t(inf, "infAdic/infCpl")
    if inf_cpl:
        c.separador()
        c.texto(inf_cpl, 6)


def gerar_danfe_nfce(xml_nfe: bytes) -> bytes:
    """PDF do cupom (80 mm de largura) a partir do XML da NFC-e autorizada."""
    raiz = etree.fromstring(xml_nfe)
    medidor = _Cupom()
    _desenhar(medidor, raiz)
    altura = -medidor.y + 2 * _MARGEM

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(_LARGURA, altura))
    pdf.setTitle("DANFE NFC-e")
    _desenhar(_Cupom(pdf, topo=altura - _MARGEM), raiz)
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()
