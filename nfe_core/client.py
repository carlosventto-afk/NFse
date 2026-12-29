"""Cliente SOAP da SEFAZ para a NF-e 4.00 (modelo 55).

Fala SOAP 1.2 montado à mão sobre `httpx`, com mTLS pelo certificado A1 do
emitente -- os servidores da SEFAZ recusam (HTTP 403) conexão sem certificado
de cliente. Os endereços vêm de `nfe_core.webservices` (relação oficial do
Portal Nacional da NF-e).

Por que não `zeep`: ele baixaria o WSDL a cada operação (mais uma conexão mTLS
sujeita a falha) e o corpo `nfeDadosMsg` é um `any` XML que ele não tipa. Aqui
o envelope e a leitura da resposta são explícitos e testáveis com
`httpx.MockTransport`.

Confiança TLS: os servidores apresentam cadeia ICP-Brasil (ex.: SVRS, emitido
pela AC SERPRO SSLv1), ausente do bundle do `certifi`; outros (ex.: SVAN) usam
AC comercial. O contexto TLS confia nos dois: `certifi` + as raízes ICP-Brasil
de `nfe_core/certs/icp-brasil-raizes.pem`.
"""
from __future__ import annotations

import enum
import os
import ssl
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import certifi
import httpx
from lxml import etree

from nfe_core.nfe import NFE_NS
from nfe_core.webservices import url_servico
from nfse_core.signer import load_pfx_pem

SOAP12_NS = "http://www.w3.org/2003/05/soap-envelope"
_WSDL_NS = "http://www.portalfiscal.inf.br/nfe/wsdl/"

_ICP_BRASIL_RAIZES = Path(__file__).parent / "certs" / "icp-brasil-raizes.pem"

# Timeout (s) de cada operação. Sem ele uma SEFAZ travada prenderia o
# loop_worker compartilhado (que aguarda cada chamada em sequência, inclusive
# a fila da NFS-e). Mesmo valor do cliente SEFIN da NFS-e.
_TIMEOUT_SEGUNDOS = 60.0

# Serviço -> (nome do serviço no WSDL, operação SOAP).
_OPERACOES = {
    "autorizacao": ("NFeAutorizacao4", "nfeAutorizacaoLote"),
    "consulta_protocolo": ("NFeConsultaProtocolo4", "nfeConsultaNF"),
    "status_servico": ("NFeStatusServico4", "nfeStatusServicoNF"),
    "recepcao_evento": ("NFeRecepcaoEvento4", "nfeRecepcaoEvento"),
}


class AmbienteEnum(str, enum.Enum):
    homologacao = "homologacao"
    producao = "producao"


def _tp_amb(ambiente: AmbienteEnum) -> str:
    return "1" if AmbienteEnum(ambiente) == AmbienteEnum.producao else "2"


class SefazTransporteError(Exception):
    """A SEFAZ não devolveu uma resposta de negócio legível (HTTP != 200,
    SOAP Fault, corpo que não é XML). O estado da operação do lado dela é
    desconhecido -- o chamador trata como falha transitória."""


@dataclass
class RespostaAutorizacao:
    """Resultado de uma autorização, já interpretado.

    `autorizada` é a única coisa que o chamador precisa checar para decidir o
    caminho feliz (cStat 100). `prot_nfe` é o elemento protNFe serializado,
    que junto da NF-e assinada forma o `nfeProc` (o XML de distribuição).
    `bruta` é o XML de resposta inteiro, para evidência."""
    autorizada: bool
    c_stat: str | None = None
    x_motivo: str | None = None
    protocolo: str | None = None
    prot_nfe: bytes | None = None
    bruta: str | None = None


@dataclass
class RespostaConsulta(RespostaAutorizacao):
    """Mesma forma de `RespostaAutorizacao`. Na consulta de uma NF-e
    cancelada, o topo vem 101 e protNFe continua com o 100 da autorização
    original -- lido como autorizada, o certo para o worker (a nota EXISTE na
    SEFAZ com aquela chave; reenviar só daria duplicidade). `cancelada`
    distingue esse caso."""
    cancelada: bool = False


@dataclass
class RespostaStatus:
    em_operacao: bool
    c_stat: str | None
    x_motivo: str | None
    bruta: str | None = None


@dataclass
class RespostaEvento:
    """Resultado do registro de um evento (ex.: cancelamento 110111).
    `ret_evento` é o retEvento serializado, que junto do evento assinado forma
    o `procEventoNFe`."""
    registrado: bool
    c_stat: str | None
    x_motivo: str | None
    protocolo: str | None = None
    ret_evento: bytes | None = None
    bruta: str | None = None


def _sem_declaracao(xml: bytes) -> bytes:
    """Corpo XML sem a declaração `<?xml ...?>`, para embutir em outro
    documento sem re-serializar (re-serializar poderia mexer no conteúdo
    assinado e invalidar a assinatura)."""
    texto = xml.lstrip()
    if texto.startswith(b"<?xml"):
        texto = texto[texto.index(b"?>") + 2:].lstrip()
    return texto


def _envelope(servico_wsdl: str, corpo: bytes) -> bytes:
    return (
        b'<?xml version="1.0" encoding="utf-8"?>'
        b'<soap12:Envelope xmlns:soap12="' + SOAP12_NS.encode() + b'">'
        b"<soap12:Body>"
        b'<nfeDadosMsg xmlns="' + (_WSDL_NS + servico_wsdl).encode() + b'">'
        + _sem_declaracao(corpo)
        + b"</nfeDadosMsg></soap12:Body></soap12:Envelope>"
    )


def _texto(no: etree._Element | None, tag: str) -> str | None:
    if no is None:
        return None
    filho = no.find(f"{{{NFE_NS}}}{tag}")
    if filho is None or filho.text is None:
        return None
    return filho.text.strip() or None


def _ler_retorno(conteudo: bytes, tag_retorno: str) -> etree._Element:
    try:
        raiz = etree.fromstring(conteudo)
    except etree.XMLSyntaxError as exc:
        raise SefazTransporteError(f"resposta da SEFAZ não é XML: {conteudo[:300]!r}") from exc
    fault = raiz.find(f".//{{{SOAP12_NS}}}Fault")
    if fault is not None:
        motivo = " ".join(t.strip() for t in fault.itertext() if t.strip())
        raise SefazTransporteError(f"SOAP Fault da SEFAZ: {motivo[:500]}")
    retorno = raiz.find(f".//{{{NFE_NS}}}{tag_retorno}")
    if retorno is None:
        raise SefazTransporteError(f"resposta da SEFAZ sem {tag_retorno}: {conteudo[:300]!r}")
    return retorno


def _id_lote() -> str:
    # idLote: até 15 dígitos, só identifica o lote no retorno. Milissegundos
    # desde a época (13 dígitos) bastam -- envio é uma NF-e por vez.
    return str(int(time.time() * 1000))


def _contexto_tls(pfx_base64: str, senha: str | None) -> ssl.SSLContext:
    contexto = ssl.create_default_context(cafile=certifi.where())
    contexto.load_verify_locations(cafile=str(_ICP_BRASIL_RAIZES))
    key_pem, cert_pem, cadeia_pem = load_pfx_pem(pfx_base64, senha)
    # load_cert_chain só aceita caminho de arquivo; os PEMs ficam em disco só
    # o tempo de carregar e são apagados em seguida (a chave fica na memória
    # do contexto).
    with tempfile.TemporaryDirectory() as pasta:
        caminho_cert = os.path.join(pasta, "cert.pem")
        caminho_chave = os.path.join(pasta, "chave.pem")
        with open(caminho_cert, "wb") as f:
            f.write(cert_pem + b"".join(cadeia_pem))
        with open(caminho_chave, "wb") as f:
            f.write(key_pem)
        contexto.load_cert_chain(caminho_cert, caminho_chave)
    return contexto


class SefazClient:
    """Cliente da SEFAZ autenticado com o A1 do emitente.

    O contexto TLS (certificado de cliente + raízes confiáveis) é montado uma
    vez; cada operação abre a própria conexão -- o volume é baixo e assim não
    há conexão pendurada para fechar. `transport` existe para os testes
    (`httpx.MockTransport`); com ele o certificado não é carregado."""

    def __init__(
        self, pfx_base64: str | None = None, senha: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self._transport = transport
        self._tls: ssl.SSLContext | None = None
        if transport is None:
            if not pfx_base64:
                raise ValueError("certificado A1 do emitente é obrigatório para falar com a SEFAZ")
            self._tls = _contexto_tls(pfx_base64, senha)

    def _http(self) -> httpx.AsyncClient:
        if self._transport is not None:
            return httpx.AsyncClient(transport=self._transport, timeout=_TIMEOUT_SEGUNDOS)
        return httpx.AsyncClient(verify=self._tls, timeout=_TIMEOUT_SEGUNDOS)

    async def _chamar(
        self, uf: str, ambiente: AmbienteEnum, servico: str, corpo: bytes, modelo: int = 55,
        url: str | None = None,
    ) -> bytes:
        servico_wsdl, operacao = _OPERACOES[servico]
        url = url or url_servico(uf, AmbienteEnum(ambiente).value, servico, modelo=modelo)
        acao = f"{_WSDL_NS}{servico_wsdl}/{operacao}"
        try:
            async with self._http() as http:
                resposta = await http.post(
                    url, content=_envelope(servico_wsdl, corpo),
                    headers={"Content-Type": f'application/soap+xml; charset=utf-8; action="{acao}"'},
                )
        except httpx.HTTPError as exc:
            raise SefazTransporteError(f"falha de comunicação com a SEFAZ ({url}): {exc}") from exc
        # SOAP 1.2 devolve Fault com HTTP 500; o corpo diz mais que o status.
        if resposta.status_code != 200 and b"Fault" not in resposta.content:
            raise SefazTransporteError(
                f"SEFAZ respondeu HTTP {resposta.status_code} ({url}): {resposta.text[:300]}"
            )
        return resposta.content

    async def status_servico(
        self, uf: str, ambiente: AmbienteEnum, c_uf: str, modelo: int = 55,
    ) -> RespostaStatus:
        """Consulta se o autorizador está em operação (cStat 107). Não emite
        nada: serve para testar certificado, cadeia TLS e endereço."""
        corpo = (
            f'<consStatServ xmlns="{NFE_NS}" versao="4.00"><tpAmb>{_tp_amb(ambiente)}</tpAmb>'
            f"<cUF>{c_uf}</cUF><xServ>STATUS</xServ></consStatServ>"
        ).encode()
        conteudo = await self._chamar(uf, ambiente, "status_servico", corpo, modelo)
        ret = _ler_retorno(conteudo, "retConsStatServ")
        c_stat = _texto(ret, "cStat")
        return RespostaStatus(
            em_operacao=c_stat == "107", c_stat=c_stat, x_motivo=_texto(ret, "xMotivo"),
            bruta=conteudo.decode("utf-8", "replace"),
        )

    async def autorizar(
        self, xml_nfe_assinado: bytes, uf: str, ambiente: AmbienteEnum, modelo: int = 55,
    ) -> RespostaAutorizacao:
        """Envia UMA NF-e/NFC-e assinada em lote síncrono (indSinc=1)."""
        corpo = (
            f'<enviNFe xmlns="{NFE_NS}" versao="4.00"><idLote>{_id_lote()}</idLote><indSinc>1</indSinc>'
        ).encode() + _sem_declaracao(xml_nfe_assinado) + b"</enviNFe>"
        conteudo = await self._chamar(uf, ambiente, "autorizacao", corpo, modelo)
        ret = _ler_retorno(conteudo, "retEnviNFe")
        return _resposta_com_protocolo(RespostaAutorizacao, ret, conteudo)

    async def consultar_protocolo(
        self, chave_acesso: str, uf: str, ambiente: AmbienteEnum, modelo: int = 55,
    ) -> RespostaConsulta:
        corpo = (
            f'<consSitNFe xmlns="{NFE_NS}" versao="4.00"><tpAmb>{_tp_amb(ambiente)}</tpAmb>'
            f"<xServ>CONSULTAR</xServ><chNFe>{chave_acesso}</chNFe></consSitNFe>"
        ).encode()
        conteudo = await self._chamar(uf, ambiente, "consulta_protocolo", corpo, modelo)
        ret = _ler_retorno(conteudo, "retConsSitNFe")
        resposta = _resposta_com_protocolo(RespostaConsulta, ret, conteudo)
        # 101 = cancelamento homologado; 151 = cancelamento fora de prazo homologado.
        resposta.cancelada = _texto(ret, "cStat") in ("101", "151")
        return resposta

    async def registrar_evento(
        self, env_evento_assinado: bytes, uf: str, ambiente: AmbienteEnum, modelo: int = 55,
        url: str | None = None,
    ) -> RespostaEvento:
        # `url` explicita: eventos do Ambiente Nacional (ex.: Ciencia da Operacao).
        conteudo = await self._chamar(uf, ambiente, "recepcao_evento", env_evento_assinado, modelo, url=url)
        ret = _ler_retorno(conteudo, "retEnvEvento")
        ret_evento = ret.find(f"{{{NFE_NS}}}retEvento")
        inf = ret_evento.find(f"{{{NFE_NS}}}infEvento") if ret_evento is not None else None
        if inf is None:
            # Lote recusado inteiro (ex.: 215 falha de schema): o status mora no topo.
            return RespostaEvento(
                registrado=False, c_stat=_texto(ret, "cStat"), x_motivo=_texto(ret, "xMotivo"),
                bruta=conteudo.decode("utf-8", "replace"),
            )
        c_stat = _texto(inf, "cStat")
        return RespostaEvento(
            # 135 = evento registrado e vinculado; 136 = registrado sem vínculo;
            # 155 = cancelamento homologado fora de prazo.
            registrado=c_stat in ("135", "136", "155"),
            c_stat=c_stat,
            x_motivo=_texto(inf, "xMotivo"),
            protocolo=_texto(inf, "nProt"),
            ret_evento=etree.tostring(ret_evento),
            bruta=conteudo.decode("utf-8", "replace"),
        )


def _resposta_com_protocolo(classe, ret: etree._Element, conteudo: bytes):
    """Lê cStat/xMotivo da NF-e em si (protNFe/infProt), não do envelope.

    No retorno síncrono os campos do TOPO são do LOTE (ex.: 104 "Lote
    processado"); o status da NF-e (100, ou a rejeição dela) fica em
    protNFe/infProt. Sem protNFe (erro de lote, NF-e inexistente na consulta
    -- 217) vale o topo, único status que existe."""
    prot = ret.find(f"{{{NFE_NS}}}protNFe")
    inf_prot = prot.find(f"{{{NFE_NS}}}infProt") if prot is not None else None
    c_stat = _texto(inf_prot, "cStat") or _texto(ret, "cStat")
    x_motivo = _texto(inf_prot, "xMotivo") or _texto(ret, "xMotivo")
    return classe(
        autorizada=c_stat == "100",
        c_stat=c_stat,
        x_motivo=x_motivo,
        protocolo=_texto(inf_prot, "nProt"),
        prot_nfe=etree.tostring(prot) if prot is not None else None,
        bruta=conteudo.decode("utf-8", "replace"),
    )


def montar_proc(raiz: str, documento_assinado: bytes, retorno: bytes, versao: str) -> bytes:
    """Junta o documento assinado e o retorno da SEFAZ no XML de
    distribuição (`nfeProc` = NFe + protNFe; `procEventoNFe` = evento +
    retEvento), sem re-serializar o conteúdo assinado."""
    return (
        f'<?xml version="1.0" encoding="UTF-8"?><{raiz} xmlns="{NFE_NS}" versao="{versao}">'.encode()
        + _sem_declaracao(documento_assinado)
        + _sem_declaracao(retorno)
        + f"</{raiz}>".encode()
    )
