"""QR Code da NFC-e, versão 2 (emissão normal, online).

Formato (Manual de Especificações Técnicas do DANFE NFC-e e QR Code):

    <url da UF>?p=<chave>|2|<tpAmb>|<idCSC sem zeros à esquerda>|<hash>

onde hash = SHA-1 em hexadecimal maiúsculo de
"<chave>|2|<tpAmb>|<idCSC>" concatenado com o CSC. O CSC (código de
segurança do contribuinte) é gerado no portal da SEFAZ e nunca aparece no
QR Code, só no cálculo do hash.

A versão 3 (NT 2025.001) dispensa o CSC, mas a versão 2 continua aceita e é
a que a SEFAZ do Amapá autorizou nas notas reais do cliente.
"""
from __future__ import annotations

import hashlib
import re


def montar_qrcode_nfce(url_base: str, chave: str, tp_amb: int, id_csc: str, csc: str) -> str:
    csc = (csc or "").strip()
    if not csc:
        raise ValueError("NFC-e exige o CSC da empresa (cadastre em Configurações > NF-e > NFC-e)")
    digitos_id = re.sub(r"\D", "", id_csc or "")
    if not digitos_id:
        raise ValueError("NFC-e exige o ID do CSC da empresa (ex.: 000001)")
    parametros = f"{chave}|2|{tp_amb}|{int(digitos_id)}"
    hash_csc = hashlib.sha1(f"{parametros}{csc}".encode()).hexdigest().upper()
    return f"{url_base}?p={parametros}|{hash_csc}"
