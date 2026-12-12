"""Endereços dos web services da NF-e 4.00 (modelo 55), por autorizador.

Fonte: relação oficial do Portal Nacional da NF-e, capturada em 2026-12-07
(cópia em docs/referencias/nfe-webservices-2026-12-07.md):
- produção:    https://www.nfe.fazenda.gov.br/portal/webServices.aspx
- homologação: https://hom.nfe.fazenda.gov.br/portal/webServices.aspx

Nem toda UF tem servidor próprio: a maioria delega a um ambiente virtual
compartilhado (SVRS, mantido pela SEFAZ-RS; SVAN, pelo Ambiente Nacional).
Quando o portal publicar mudança, atualizar a tabela e o documento de
referência juntos.

Algumas URLs do portal terminam em "?wsdl" (GO, MT, PE, PR). Para o POST SOAP
a consulta é descartada (`url_servico`): o "?wsdl" só serve para baixar a
descrição do serviço.
"""
from __future__ import annotations

from urllib.parse import urlsplit, urlunsplit

SERVICOS = ("autorizacao", "consulta_protocolo", "status_servico", "recepcao_evento")

# Código IBGE de cada UF (cUF dos serviços e da chave de acesso).
CODIGO_UF: dict[str, str] = {
    "RO": "11", "AC": "12", "AM": "13", "RR": "14", "PA": "15", "AP": "16", "TO": "17",
    "MA": "21", "PI": "22", "CE": "23", "RN": "24", "PB": "25", "PE": "26", "AL": "27",
    "SE": "28", "BA": "29", "MG": "31", "ES": "32", "RJ": "33", "SP": "35", "PR": "41",
    "SC": "42", "RS": "43", "MS": "50", "MT": "51", "GO": "52", "DF": "53",
}

# UF -> autorizador. UFs com servidor próprio apontam para si mesmas.
AUTORIZADOR_POR_UF: dict[str, str] = {
    "AM": "AM", "BA": "BA", "GO": "GO", "MG": "MG", "MS": "MS", "MT": "MT",
    "PE": "PE", "PR": "PR", "RS": "RS", "SP": "SP",
    "MA": "SVAN",
    "AC": "SVRS", "AL": "SVRS", "AP": "SVRS", "CE": "SVRS", "DF": "SVRS",
    "ES": "SVRS", "PA": "SVRS", "PB": "SVRS", "PI": "SVRS", "RJ": "SVRS",
    "RN": "SVRS", "RO": "SVRS", "RR": "SVRS", "SC": "SVRS", "SE": "SVRS",
    "TO": "SVRS",
}

URLS_POR_AUTORIZADOR: dict[str, dict[str, dict[str, str]]] = {
    "AM": {
        "producao": {
            "autorizacao": "https://nfe.sefaz.am.gov.br/services2/services/NfeAutorizacao4",
            "consulta_protocolo": "https://nfe.sefaz.am.gov.br/services2/services/NfeConsulta4",
            "status_servico": "https://nfe.sefaz.am.gov.br/services2/services/NfeStatusServico4",
            "recepcao_evento": "https://nfe.sefaz.am.gov.br/services2/services/RecepcaoEvento4",
        },
        "homologacao": {
            "autorizacao": "https://homnfe.sefaz.am.gov.br/services2/services/NfeAutorizacao4",
            "consulta_protocolo": "https://homnfe.sefaz.am.gov.br/services2/services/NfeConsulta4",
            "status_servico": "https://homnfe.sefaz.am.gov.br/services2/services/NfeStatusServico4",
            "recepcao_evento": "https://homnfe.sefaz.am.gov.br/services2/services/RecepcaoEvento4",
        },
    },
    "BA": {
        "producao": {
            "autorizacao": "https://nfe.sefaz.ba.gov.br/webservices/NFeAutorizacao4/NFeAutorizacao4.asmx",
            "consulta_protocolo": "https://nfe.sefaz.ba.gov.br/webservices/NFeConsultaProtocolo4/NFeConsultaProtocolo4.asmx",
            "status_servico": "https://nfe.sefaz.ba.gov.br/webservices/NFeStatusServico4/NFeStatusServico4.asmx",
            "recepcao_evento": "https://nfe.sefaz.ba.gov.br/webservices/NFeRecepcaoEvento4/NFeRecepcaoEvento4.asmx",
        },
        "homologacao": {
            "autorizacao": "https://hnfe.sefaz.ba.gov.br/webservices/NFeAutorizacao4/NFeAutorizacao4.asmx",
            "consulta_protocolo": "https://hnfe.sefaz.ba.gov.br/webservices/NFeConsultaProtocolo4/NFeConsultaProtocolo4.asmx",
            "status_servico": "https://hnfe.sefaz.ba.gov.br/webservices/NFeStatusServico4/NFeStatusServico4.asmx",
            "recepcao_evento": "https://hnfe.sefaz.ba.gov.br/webservices/NFeRecepcaoEvento4/NFeRecepcaoEvento4.asmx",
        },
    },
    "GO": {
        "producao": {
            "autorizacao": "https://nfe.sefaz.go.gov.br/nfe/services/NFeAutorizacao4?wsdl",
            "consulta_protocolo": "https://nfe.sefaz.go.gov.br/nfe/services/NFeConsultaProtocolo4?wsdl",
            "status_servico": "https://nfe.sefaz.go.gov.br/nfe/services/NFeStatusServico4?wsdl",
            "recepcao_evento": "https://nfe.sefaz.go.gov.br/nfe/services/NFeRecepcaoEvento4?wsdl",
        },
        "homologacao": {
            "autorizacao": "https://homolog.sefaz.go.gov.br/nfe/services/NFeAutorizacao4?wsdl",
            "consulta_protocolo": "https://homolog.sefaz.go.gov.br/nfe/services/NFeConsultaProtocolo4?wsdl",
            "status_servico": "https://homolog.sefaz.go.gov.br/nfe/services/NFeStatusServico4?wsdl",
            "recepcao_evento": "https://homolog.sefaz.go.gov.br/nfe/services/NFeRecepcaoEvento4?wsdl",
        },
    },
    "MG": {
        "producao": {
            "autorizacao": "https://nfe.fazenda.mg.gov.br/nfe2/services/NFeAutorizacao4",
            "consulta_protocolo": "https://nfe.fazenda.mg.gov.br/nfe2/services/NFeConsultaProtocolo4",
            "status_servico": "https://nfe.fazenda.mg.gov.br/nfe2/services/NFeStatusServico4",
            "recepcao_evento": "https://nfe.fazenda.mg.gov.br/nfe2/services/NFeRecepcaoEvento4",
        },
        "homologacao": {
            "autorizacao": "https://hnfe.fazenda.mg.gov.br/nfe2/services/NFeAutorizacao4",
            "consulta_protocolo": "https://hnfe.fazenda.mg.gov.br/nfe2/services/NFeConsultaProtocolo4",
            "status_servico": "https://hnfe.fazenda.mg.gov.br/nfe2/services/NFeStatusServico4",
            "recepcao_evento": "https://hnfe.fazenda.mg.gov.br/nfe2/services/NFeRecepcaoEvento4",
        },
    },
    "MS": {
        "producao": {
            "autorizacao": "https://nfe.sefaz.ms.gov.br/ws/NFeAutorizacao4",
            "consulta_protocolo": "https://nfe.sefaz.ms.gov.br/ws/NFeConsultaProtocolo4",
            "status_servico": "https://nfe.sefaz.ms.gov.br/ws/NFeStatusServico4",
            "recepcao_evento": "https://nfe.sefaz.ms.gov.br/ws/NFeRecepcaoEvento4",
        },
        "homologacao": {
            "autorizacao": "https://hom.nfe.sefaz.ms.gov.br/ws/NFeAutorizacao4",
            "consulta_protocolo": "https://hom.nfe.sefaz.ms.gov.br/ws/NFeConsultaProtocolo4",
            "status_servico": "https://hom.nfe.sefaz.ms.gov.br/ws/NFeStatusServico4",
            "recepcao_evento": "https://hom.nfe.sefaz.ms.gov.br/ws/NFeRecepcaoEvento4",
        },
    },
    "MT": {
        "producao": {
            "autorizacao": "https://nfe.sefaz.mt.gov.br/nfews/v2/services/NfeAutorizacao4?wsdl",
            "consulta_protocolo": "https://nfe.sefaz.mt.gov.br/nfews/v2/services/NfeConsulta4?wsdl",
            "status_servico": "https://nfe.sefaz.mt.gov.br/nfews/v2/services/NfeStatusServico4?wsdl",
            "recepcao_evento": "https://nfe.sefaz.mt.gov.br/nfews/v2/services/RecepcaoEvento4?wsdl",
        },
        "homologacao": {
            "autorizacao": "https://homologacao.sefaz.mt.gov.br/nfews/v2/services/NfeAutorizacao4?wsdl",
            "consulta_protocolo": "https://homologacao.sefaz.mt.gov.br/nfews/v2/services/NfeConsulta4?wsdl",
            "status_servico": "https://homologacao.sefaz.mt.gov.br/nfews/v2/services/NfeStatusServico4?wsdl",
            "recepcao_evento": "https://homologacao.sefaz.mt.gov.br/nfews/v2/services/RecepcaoEvento4?wsdl",
        },
    },
    "PE": {
        "producao": {
            "autorizacao": "https://nfe.sefaz.pe.gov.br/nfe-service/services/NFeAutorizacao4",
            "consulta_protocolo": "https://nfe.sefaz.pe.gov.br/nfe-service/services/NFeConsultaProtocolo4",
            "status_servico": "https://nfe.sefaz.pe.gov.br/nfe-service/services/NFeStatusServico4",
            "recepcao_evento": "https://nfe.sefaz.pe.gov.br/nfe-service/services/NFeRecepcaoEvento4",
        },
        "homologacao": {
            "autorizacao": "https://nfehomolog.sefaz.pe.gov.br/nfe-service/services/NFeAutorizacao4?wsdl",
            "consulta_protocolo": "https://nfehomolog.sefaz.pe.gov.br/nfe-service/services/NFeConsultaProtocolo4?wsdl",
            "status_servico": "https://nfehomolog.sefaz.pe.gov.br/nfe-service/services/NFeStatusServico4?wsdl",
            "recepcao_evento": "https://nfehomolog.sefaz.pe.gov.br/nfe-service/services/NFeRecepcaoEvento4?wsdl",
        },
    },
    "PR": {
        "producao": {
            "autorizacao": "https://nfe.sefa.pr.gov.br/nfe/NFeAutorizacao4?wsdl",
            "consulta_protocolo": "https://nfe.sefa.pr.gov.br/nfe/NFeConsultaProtocolo4?wsdl",
            "status_servico": "https://nfe.sefa.pr.gov.br/nfe/NFeStatusServico4?wsdl",
            "recepcao_evento": "https://nfe.sefa.pr.gov.br/nfe/NFeRecepcaoEvento4?wsdl",
        },
        "homologacao": {
            "autorizacao": "https://homologacao.nfe.sefa.pr.gov.br/nfe/NFeAutorizacao4?wsdl",
            "consulta_protocolo": "https://homologacao.nfe.sefa.pr.gov.br/nfe/NFeConsultaProtocolo4?wsdl",
            "status_servico": "https://homologacao.nfe.sefa.pr.gov.br/nfe/NFeStatusServico4?wsdl",
            "recepcao_evento": "https://homologacao.nfe.sefa.pr.gov.br/nfe/NFeRecepcaoEvento4?wsdl",
        },
    },
    "RS": {
        "producao": {
            "autorizacao": "https://nfe.sefazrs.rs.gov.br/ws/NfeAutorizacao/NFeAutorizacao4.asmx",
            "consulta_protocolo": "https://nfe.sefazrs.rs.gov.br/ws/NfeConsulta/NfeConsulta4.asmx",
            "status_servico": "https://nfe.sefazrs.rs.gov.br/ws/NfeStatusServico/NfeStatusServico4.asmx",
            "recepcao_evento": "https://nfe.sefazrs.rs.gov.br/ws/recepcaoevento/recepcaoevento4.asmx",
        },
        "homologacao": {
            "autorizacao": "https://nfe-homologacao.sefazrs.rs.gov.br/ws/NfeAutorizacao/NFeAutorizacao4.asmx",
            "consulta_protocolo": "https://nfe-homologacao.sefazrs.rs.gov.br/ws/NfeConsulta/NfeConsulta4.asmx",
            "status_servico": "https://nfe-homologacao.sefazrs.rs.gov.br/ws/NfeStatusServico/NfeStatusServico4.asmx",
            "recepcao_evento": "https://nfe-homologacao.sefazrs.rs.gov.br/ws/recepcaoevento/recepcaoevento4.asmx",
        },
    },
    "SP": {
        "producao": {
            "autorizacao": "https://nfe.fazenda.sp.gov.br/ws/nfeautorizacao4.asmx",
            "consulta_protocolo": "https://nfe.fazenda.sp.gov.br/ws/nfeconsultaprotocolo4.asmx",
            "status_servico": "https://nfe.fazenda.sp.gov.br/ws/nfestatusservico4.asmx",
            "recepcao_evento": "https://nfe.fazenda.sp.gov.br/ws/nferecepcaoevento4.asmx",
        },
        "homologacao": {
            "autorizacao": "https://homologacao.nfe.fazenda.sp.gov.br/ws/nfeautorizacao4.asmx",
            "consulta_protocolo": "https://homologacao.nfe.fazenda.sp.gov.br/ws/nfeconsultaprotocolo4.asmx",
            "status_servico": "https://homologacao.nfe.fazenda.sp.gov.br/ws/nfestatusservico4.asmx",
            "recepcao_evento": "https://homologacao.nfe.fazenda.sp.gov.br/ws/nferecepcaoevento4.asmx",
        },
    },
    "SVAN": {
        "producao": {
            "autorizacao": "https://www.sefazvirtual.fazenda.gov.br/NFeAutorizacao4/NFeAutorizacao4.asmx",
            "consulta_protocolo": "https://www.sefazvirtual.fazenda.gov.br/NFeConsultaProtocolo4/NFeConsultaProtocolo4.asmx",
            "status_servico": "https://www.sefazvirtual.fazenda.gov.br/NFeStatusServico4/NFeStatusServico4.asmx",
            "recepcao_evento": "https://www.sefazvirtual.fazenda.gov.br/NFeRecepcaoEvento4/NFeRecepcaoEvento4.asmx",
        },
        "homologacao": {
            "autorizacao": "https://hom.sefazvirtual.fazenda.gov.br/NFeAutorizacao4/NFeAutorizacao4.asmx",
            "consulta_protocolo": "https://hom.sefazvirtual.fazenda.gov.br/NFeConsultaProtocolo4/NFeConsultaProtocolo4.asmx",
            "status_servico": "https://hom.sefazvirtual.fazenda.gov.br/NFeStatusServico4/NFeStatusServico4.asmx",
            "recepcao_evento": "https://hom.sefazvirtual.fazenda.gov.br/NFeRecepcaoEvento4/NFeRecepcaoEvento4.asmx",
        },
    },
    "SVRS": {
        "producao": {
            "autorizacao": "https://nfe.svrs.rs.gov.br/ws/NfeAutorizacao/NFeAutorizacao4.asmx",
            "consulta_protocolo": "https://nfe.svrs.rs.gov.br/ws/NfeConsulta/NfeConsulta4.asmx",
            "status_servico": "https://nfe.svrs.rs.gov.br/ws/NfeStatusServico/NfeStatusServico4.asmx",
            "recepcao_evento": "https://nfe.svrs.rs.gov.br/ws/recepcaoevento/recepcaoevento4.asmx",
        },
        "homologacao": {
            "autorizacao": "https://nfe-homologacao.svrs.rs.gov.br/ws/NfeAutorizacao/NFeAutorizacao4.asmx",
            "consulta_protocolo": "https://nfe-homologacao.svrs.rs.gov.br/ws/NfeConsulta/NfeConsulta4.asmx",
            "status_servico": "https://nfe-homologacao.svrs.rs.gov.br/ws/NfeStatusServico/NfeStatusServico4.asmx",
            "recepcao_evento": "https://nfe-homologacao.svrs.rs.gov.br/ws/recepcaoevento/recepcaoevento4.asmx",
        },
    },
}


# --- NFC-e (modelo 65) ---
#
# Fonte: portal da NFC-e do ENCAT (nfce.encat.org/desenvolvedor), capturado
# em 2026-12-08, e a NFC-e real autorizada do cliente no Amapá (qrCode e
# urlChave de produção). Só entram UFs conferidas; as demais recusam com
# mensagem clara em vez de arriscar rejeição por endereço errado (a SEFAZ
# confere a URL do QR Code e a urlChave).
_SVRS_NFCE = {
    "producao": {
        "autorizacao": "https://nfce.svrs.rs.gov.br/ws/NfeAutorizacao/NFeAutorizacao4.asmx",
        "consulta_protocolo": "https://nfce.svrs.rs.gov.br/ws/NfeConsulta/NfeConsulta4.asmx",
        "status_servico": "https://nfce.svrs.rs.gov.br/ws/NfeStatusServico/NfeStatusServico4.asmx",
        "recepcao_evento": "https://nfce.svrs.rs.gov.br/ws/recepcaoevento/recepcaoevento4.asmx",
    },
    "homologacao": {
        "autorizacao": "https://nfce-homologacao.svrs.rs.gov.br/ws/NfeAutorizacao/NFeAutorizacao4.asmx",
        "consulta_protocolo": "https://nfce-homologacao.svrs.rs.gov.br/ws/NfeConsulta/NfeConsulta4.asmx",
        "status_servico": "https://nfce-homologacao.svrs.rs.gov.br/ws/NfeStatusServico/NfeStatusServico4.asmx",
        "recepcao_evento": "https://nfce-homologacao.svrs.rs.gov.br/ws/recepcaoevento/recepcaoevento4.asmx",
    },
}
# PA (2026-12-12): autoriza pela SVRS. QR Code do ENCAT
# (nfce.encat.org/desenvolvedor/qrcode); urlChave no padrão
# www.<sefaz>.<uf>.gov.br/nfce/consulta, igual ao do AP e ao da sped-nfe --
# a appnfc .../consultanfce.seam passa do limite de 85 caracteres.
URLS_NFCE_POR_UF: dict[str, dict[str, dict[str, str]]] = {"AP": _SVRS_NFCE, "PA": _SVRS_NFCE}

# (URL do QR Code, URL de consulta por chave) por UF e ambiente.
QRCODE_NFCE_POR_UF: dict[str, dict[str, tuple[str, str]]] = {
    "AP": {
        "producao": ("https://www.sefaz.ap.gov.br/nfce/nfcep.php", "http://www.sefaz.ap.gov.br/nfce/consulta"),
        "homologacao": ("https://www.sefaz.ap.gov.br/nfcehml/nfce.php", "http://www.sefaz.ap.gov.br/nfce/consulta"),
    },
    "PA": {
        "producao": (
            "https://appnfc.sefa.pa.gov.br/portal/view/consultas/nfce/nfceForm.seam",
            "http://www.sefa.pa.gov.br/nfce/consulta",
        ),
        "homologacao": (
            "https://appnfc.sefa.pa.gov.br/portal-homologacao/view/consultas/nfce/nfceForm.seam",
            "http://www.sefa.pa.gov.br/nfce/consulta",
        ),
    },
}


def _uf_nfce(uf: str) -> str:
    sigla = (uf or "").strip().upper()
    if sigla not in URLS_NFCE_POR_UF:
        raise ValueError(
            f"emissão de NFC-e ainda não configurada para a UF '{uf}' "
            f"(disponível em: {', '.join(sorted(URLS_NFCE_POR_UF))})"
        )
    return sigla


def urls_qrcode_nfce(uf: str, ambiente: str) -> tuple[str, str]:
    """(URL base do QR Code, URL de consulta por chave) da NFC-e na UF."""
    return QRCODE_NFCE_POR_UF[_uf_nfce(uf)][ambiente]


def autorizador_da_uf(uf: str) -> str:
    sigla = (uf or "").strip().upper()
    if sigla not in AUTORIZADOR_POR_UF:
        raise ValueError(f"UF do emitente inválida ou não informada: '{uf}'")
    return AUTORIZADOR_POR_UF[sigla]


def url_servico(uf: str, ambiente: str, servico: str, modelo: int = 55) -> str:
    """URL de POST do serviço SOAP para a UF do emitente no ambiente dado.

    NFC-e (modelo 65) usa servidores próprios (ex.: nfce.svrs), não os da NF-e."""
    if servico not in SERVICOS:
        raise ValueError(f"serviço desconhecido: {servico}")
    if ambiente not in ("producao", "homologacao"):
        raise ValueError(f"ambiente desconhecido: {ambiente}")
    if modelo == 65:
        url = URLS_NFCE_POR_UF[_uf_nfce(uf)][ambiente][servico]
    else:
        url = URLS_POR_AUTORIZADOR[autorizador_da_uf(uf)][ambiente][servico]
    partes = urlsplit(url)
    return urlunsplit((partes.scheme, partes.netloc, partes.path, "", ""))
