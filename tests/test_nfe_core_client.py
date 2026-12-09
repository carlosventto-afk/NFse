"""SefazClient: envelope SOAP 1.2, endereço por UF/ambiente e leitura das respostas."""
import httpx
import pytest
from lxml import etree

from nfe_core.client import SOAP12_NS, AmbienteEnum, SefazClient, SefazTransporteError, montar_proc
from nfe_core.nfe import NFE_NS
from nfe_core.webservices import AUTORIZADOR_POR_UF, url_servico

CHAVE = "15261212345678000199550010000000011000000014"


def _soap(corpo: str) -> bytes:
    return (
        f'<?xml version="1.0" encoding="utf-8"?><soap:Envelope xmlns:soap="{SOAP12_NS}"><soap:Body>'
        f'<nfeResultMsg xmlns="http://www.portalfiscal.inf.br/nfe/wsdl/X">{corpo}</nfeResultMsg>'
        "</soap:Body></soap:Envelope>"
    ).encode()


class _Gravador:
    """Transport falso: guarda a requisição e devolve uma resposta pronta."""

    def __init__(self, corpo: bytes, status: int = 200):
        self.corpo, self.status, self.requisicoes = corpo, status, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requisicoes.append(request)
        return httpx.Response(self.status, content=self.corpo)

    def cliente(self) -> SefazClient:
        return SefazClient(transport=httpx.MockTransport(self))


def _ret_envi(c_stat_lote="104", c_stat="100", motivo="Autorizado o uso da NF-e", n_prot="115260000000001"):
    prot = (
        f'<protNFe versao="4.00"><infProt><tpAmb>2</tpAmb><chNFe>{CHAVE}</chNFe>'
        f"<nProt>{n_prot}</nProt><cStat>{c_stat}</cStat><xMotivo>{motivo}</xMotivo></infProt></protNFe>"
        if c_stat else ""
    )
    return _soap(
        f'<retEnviNFe xmlns="{NFE_NS}" versao="4.00"><tpAmb>2</tpAmb><cStat>{c_stat_lote}</cStat>'
        f"<xMotivo>Lote processado</xMotivo>{prot}</retEnviNFe>"
    )


def test_toda_uf_tem_autorizador_com_os_quatro_servicos_nos_dois_ambientes():
    assert len(AUTORIZADOR_POR_UF) == 27
    for uf in AUTORIZADOR_POR_UF:
        for ambiente in ("producao", "homologacao"):
            for servico in ("autorizacao", "consulta_protocolo", "status_servico", "recepcao_evento"):
                assert url_servico(uf, ambiente, servico).startswith("https://")


def test_para_usa_o_svrs_conforme_portal_nacional():
    assert url_servico("PA", "homologacao", "autorizacao") == (
        "https://nfe-homologacao.svrs.rs.gov.br/ws/NfeAutorizacao/NFeAutorizacao4.asmx"
    )
    assert url_servico("pa", "producao", "recepcao_evento") == (
        "https://nfe.svrs.rs.gov.br/ws/recepcaoevento/recepcaoevento4.asmx"
    )


def test_url_publicada_com_wsdl_e_postada_sem_a_consulta():
    assert url_servico("GO", "producao", "autorizacao") == "https://nfe.sefaz.go.gov.br/nfe/services/NFeAutorizacao4"


def test_uf_desconhecida_erra_com_mensagem():
    with pytest.raises(ValueError, match="UF do emitente"):
        url_servico("", "producao", "autorizacao")


async def test_autorizar_envia_envelope_soap12_com_a_nfe_dentro_do_envinfe():
    gravador = _Gravador(_ret_envi())
    nfe = f'<?xml version="1.0" encoding="UTF-8"?><NFe xmlns="{NFE_NS}"><infNFe Id="NFe{CHAVE}"/></NFe>'.encode()

    await gravador.cliente().autorizar(nfe, uf="PA", ambiente=AmbienteEnum.homologacao)

    req = gravador.requisicoes[0]
    assert str(req.url) == url_servico("PA", "homologacao", "autorizacao")
    assert req.headers["content-type"].startswith("application/soap+xml")
    assert 'action="http://www.portalfiscal.inf.br/nfe/wsdl/NFeAutorizacao4/nfeAutorizacaoLote"' in req.headers["content-type"]
    envelope = etree.fromstring(req.content)
    envi = envelope.find(f".//{{{NFE_NS}}}enviNFe")
    assert envi.findtext(f"{{{NFE_NS}}}indSinc") == "1"
    assert envi.find(f"{{{NFE_NS}}}NFe/{{{NFE_NS}}}infNFe").get("Id") == f"NFe{CHAVE}"
    # a declaracao XML da NF-e nao pode ir pra dentro do envelope
    assert req.content.count(b"<?xml") == 1


async def test_autorizar_le_cstat_da_nfe_em_protnfe_e_nao_o_do_lote():
    resposta = await _Gravador(_ret_envi()).cliente().autorizar(b"<NFe/>", "PA", AmbienteEnum.homologacao)
    assert resposta.autorizada is True
    assert (resposta.c_stat, resposta.protocolo) == ("100", "115260000000001")
    assert etree.fromstring(resposta.prot_nfe).tag == f"{{{NFE_NS}}}protNFe"


async def test_autorizar_rejeicao_da_nfe_dentro_de_lote_processado():
    resposta = await _Gravador(_ret_envi(c_stat="225", motivo="Rejeicao: Falha no Schema XML")).cliente().autorizar(
        b"<NFe/>", "PA", AmbienteEnum.homologacao,
    )
    assert resposta.autorizada is False
    assert resposta.c_stat == "225"
    assert "Schema" in resposta.x_motivo


async def test_autorizar_lote_recusado_sem_protnfe_usa_o_status_do_topo():
    resposta = await _Gravador(_ret_envi(c_stat_lote="215", c_stat=None)).cliente().autorizar(
        b"<NFe/>", "PA", AmbienteEnum.homologacao,
    )
    assert resposta.autorizada is False
    assert resposta.c_stat == "215"
    assert resposta.prot_nfe is None


async def test_soap_fault_vira_erro_de_transporte():
    fault = (
        f'<soap:Envelope xmlns:soap="{SOAP12_NS}"><soap:Body><soap:Fault><soap:Reason>'
        "<soap:Text>Server was unable to process request</soap:Text></soap:Reason></soap:Fault>"
        "</soap:Body></soap:Envelope>"
    ).encode()
    with pytest.raises(SefazTransporteError, match="unable to process"):
        await _Gravador(fault, status=500).cliente().autorizar(b"<NFe/>", "PA", AmbienteEnum.homologacao)


async def test_http_403_vira_erro_de_transporte():
    with pytest.raises(SefazTransporteError, match="403"):
        await _Gravador(b"Forbidden", status=403).cliente().autorizar(b"<NFe/>", "PA", AmbienteEnum.homologacao)


async def test_consulta_de_nota_cancelada_marca_cancelada_e_mantem_autorizacao_original():
    corpo = _soap(
        f'<retConsSitNFe xmlns="{NFE_NS}" versao="4.00"><cStat>101</cStat><xMotivo>Cancelamento homologado</xMotivo>'
        f"<protNFe versao=\"4.00\"><infProt><nProt>115260000000001</nProt><cStat>100</cStat>"
        "<xMotivo>Autorizado o uso da NF-e</xMotivo></infProt></protNFe></retConsSitNFe>"
    )
    gravador = _Gravador(corpo)
    resposta = await gravador.cliente().consultar_protocolo(CHAVE, "PA", AmbienteEnum.producao)
    assert resposta.autorizada is True and resposta.cancelada is True
    envio = etree.fromstring(gravador.requisicoes[0].content)
    assert envio.findtext(f".//{{{NFE_NS}}}tpAmb") == "1"
    assert envio.findtext(f".//{{{NFE_NS}}}chNFe") == CHAVE


async def test_consulta_de_chave_inexistente_devolve_217():
    corpo = _soap(f'<retConsSitNFe xmlns="{NFE_NS}" versao="4.00"><cStat>217</cStat><xMotivo>NF-e nao consta</xMotivo></retConsSitNFe>')
    resposta = await _Gravador(corpo).cliente().consultar_protocolo(CHAVE, "PA", AmbienteEnum.homologacao)
    assert resposta.autorizada is False and resposta.c_stat == "217"


async def test_status_servico_em_operacao():
    corpo = _soap(f'<retConsStatServ xmlns="{NFE_NS}" versao="4.00"><cStat>107</cStat><xMotivo>Servico em Operacao</xMotivo></retConsStatServ>')
    gravador = _Gravador(corpo)
    resposta = await gravador.cliente().status_servico("PA", AmbienteEnum.homologacao, c_uf="15")
    assert resposta.em_operacao is True
    envio = etree.fromstring(gravador.requisicoes[0].content)
    assert envio.findtext(f".//{{{NFE_NS}}}cUF") == "15"
    assert envio.findtext(f".//{{{NFE_NS}}}tpAmb") == "2"


async def test_evento_registrado_devolve_protocolo_e_retevento():
    corpo = _soap(
        f'<retEnvEvento xmlns="{NFE_NS}" versao="1.00"><cStat>128</cStat><xMotivo>Lote de Evento Processado</xMotivo>'
        '<retEvento versao="1.00"><infEvento><cStat>135</cStat><xMotivo>Evento registrado e vinculado a NF-e</xMotivo>'
        "<nProt>115260000000002</nProt></infEvento></retEvento></retEnvEvento>"
    )
    resposta = await _Gravador(corpo).cliente().registrar_evento(b"<envEvento/>", "PA", AmbienteEnum.homologacao)
    assert resposta.registrado is True
    assert (resposta.c_stat, resposta.protocolo) == ("135", "115260000000002")
    assert etree.fromstring(resposta.ret_evento).tag == f"{{{NFE_NS}}}retEvento"


async def test_evento_rejeitado_nao_registra():
    corpo = _soap(
        f'<retEnvEvento xmlns="{NFE_NS}" versao="1.00"><cStat>128</cStat><xMotivo>ok</xMotivo>'
        '<retEvento versao="1.00"><infEvento><cStat>501</cStat><xMotivo>Rejeicao: Prazo de cancelamento superior ao previsto</xMotivo>'
        "</infEvento></retEvento></retEnvEvento>"
    )
    resposta = await _Gravador(corpo).cliente().registrar_evento(b"<envEvento/>", "PA", AmbienteEnum.homologacao)
    assert resposta.registrado is False and resposta.c_stat == "501"


def test_montar_proc_junta_documento_e_retorno_sem_declaracoes_internas():
    proc = montar_proc(
        "nfeProc", f'<?xml version="1.0"?><NFe xmlns="{NFE_NS}"/>'.encode(),
        f'<protNFe xmlns="{NFE_NS}"/>'.encode(), "4.00",
    )
    raiz = etree.fromstring(proc)
    assert raiz.tag == f"{{{NFE_NS}}}nfeProc"
    assert [filho.tag.split("}")[1] for filho in raiz] == ["NFe", "protNFe"]


def test_sem_certificado_e_sem_transport_recusa():
    with pytest.raises(ValueError, match="certificado"):
        SefazClient()


async def test_nfce_vai_para_o_servidor_da_nfce_em_todos_os_servicos():
    gravador = _Gravador(_ret_envi())
    cliente = gravador.cliente()
    await cliente.autorizar(b"<NFe/>", "AP", AmbienteEnum.homologacao, modelo=65)
    with pytest.raises(SefazTransporteError):  # resposta enlatada é de autorização; só a URL importa
        await cliente.consultar_protocolo(CHAVE, "AP", AmbienteEnum.homologacao, modelo=65)
    urls = [str(r.url) for r in gravador.requisicoes]
    assert urls == [
        url_servico("AP", "homologacao", "autorizacao", modelo=65),
        url_servico("AP", "homologacao", "consulta_protocolo", modelo=65),
    ]
    assert all("nfce-homologacao.svrs" in u for u in urls)
