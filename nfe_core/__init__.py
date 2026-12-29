"""Núcleo de emissão de NF-e modelo 55 (venda de mercadoria).

Espelha a organização de `nfse_core/` (ver docstring daquele pacote). Este
módulo nasce com a montagem do XML; tarefas seguintes do plano de NF-e
modelo 55 adicionam seus próprios arquivos aqui (assinatura, comunicação
com a SEFAZ, leitura de respostas, cancelamento) e acrescentam seus
próprios exports a este mesmo `__init__.py`.

    nfe.py    monta o XML da NF-e e calcula a chave de acesso
    client.py conversa com a SEFAZ (SOAP 1.2 + mTLS): status, autorização,
              consulta de protocolo e registro de evento
    webservices.py endereços oficiais por UF/autorizador
    signer.py assina o infNFe (reaproveita nfse_core.signer.sign_root_element)
"""

from nfe_core.ciencia import RespostaCiencia, build_evento_ciencia_xml, registrar_ciencia
from nfe_core.client import (
    AmbienteEnum, RespostaAutorizacao, RespostaConsulta, RespostaEvento, RespostaStatus, SefazClient,
    SefazTransporteError, montar_proc,
)
from nfe_core.distribuicao import DistribuicaoClient, DocumentoDistribuido, RespostaDistribuicao
from nfe_core.error_catalog import CATALOGO_CSTAT, eh_autorizado, eh_denegado, nao_encontrada
from nfe_core.evento import (
    EventoCancelamentoNfeData, build_evento_cancelamento_nfe_xml, envelopar_evento, sign_evento_nfe,
)
from nfe_core.nfe import NFE_NS, NfeData, NfeItemData, build_nfe_xml, chave_de_acesso
from nfe_core.signer import CertificateError, sign_nfe

__all__ = [
    "RespostaCiencia", "build_evento_ciencia_xml", "registrar_ciencia",
    "DistribuicaoClient", "DocumentoDistribuido", "RespostaDistribuicao",
    # montagem
    "NfeData", "NfeItemData", "build_nfe_xml", "chave_de_acesso", "NFE_NS",
    # comunicação
    "AmbienteEnum", "SefazClient", "SefazTransporteError", "RespostaAutorizacao", "RespostaConsulta",
    "RespostaEvento", "RespostaStatus", "montar_proc",
    # catálogo de cStat
    "CATALOGO_CSTAT", "eh_autorizado", "eh_denegado", "nao_encontrada",
    # assinatura
    "sign_nfe", "CertificateError",
    # evento de cancelamento
    "EventoCancelamentoNfeData", "build_evento_cancelamento_nfe_xml", "envelopar_evento", "sign_evento_nfe",
]
