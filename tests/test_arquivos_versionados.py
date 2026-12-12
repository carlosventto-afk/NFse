import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent

# Arquivos que o codigo le em tempo de execucao. A imagem Docker e montada a
# partir do git: se um deles cair num padrao do .gitignore (ex.: *.pem), ele
# existe na maquina de quem desenvolve e falta em producao. Foi o que travou
# a primeira NFC-e: as raizes ICP-Brasil nunca chegaram ao servidor.
ARQUIVOS_DE_EXECUCAO = [
    "nfe_core/certs/icp-brasil-raizes.pem",
]


@pytest.mark.parametrize("caminho", ARQUIVOS_DE_EXECUCAO)
def test_arquivo_de_execucao_esta_no_git(caminho):
    rastreado = subprocess.run(
        ["git", "ls-files", "--error-unmatch", caminho], cwd=RAIZ, capture_output=True,
    )
    assert rastreado.returncode == 0, f"{caminho} nao esta versionado (confira o .gitignore)"
