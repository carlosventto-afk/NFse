from datetime import datetime, timezone
from decimal import Decimal

from lxml import etree

from nfe_core import NFE_NS, NfeData, NfeItemData, build_nfe_xml, sign_nfe
from nfse_core.signer import DS_NS
from tests.nfe_dados import nfe_data
from tests.test_nfse_core_signer import _pfx_teste_base64


def _nfe_data() -> NfeData:
    return nfe_data()


def test_sign_nfe_anexa_signature_como_irma_de_infnfe():
    xml = build_nfe_xml(_nfe_data())

    assinado = sign_nfe(xml, _pfx_teste_base64(), "senha123")

    root = etree.fromstring(assinado)
    assert root.tag == f"{{{NFE_NS}}}NFe"
    inf = root.find(f"{{{NFE_NS}}}infNFe")
    signature = root.find(f"{{{DS_NS}}}Signature")
    assert signature is not None
    assert signature.getparent() is root
    assert inf.find(f".//{{{DS_NS}}}Signature") is None
    assert signature.find(f".//{{{DS_NS}}}Reference").get("URI") == f"#{inf.get('Id')}"
    assert inf.get("Id").startswith("NFe") and len(inf.get("Id")) == 47
