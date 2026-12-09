# Backlog

## Múltiplos serviços por empresa + emissão simplificada

Registrado em 2026-12-08.

### 1. Cadastro de mais de um serviço por empresa
- No cadastro da empresa, permitir cadastrar N serviços (hoje é um só).
- **Decisão (2026-12-08):** levar todos os dados fiscais de serviço para dentro de cada serviço,
  e não só código, descrição e alíquota. Assim cada nota sai certa conforme o serviço escolhido.
- Campos que saem de `Empresa` ([app/models.py](../app/models.py)) e vão para a nova tabela `servicos`
  (com `empresa_id`, `nome`, `ativo`):
  - `codigo_tributacao` (cTribNac)
  - `codigo_tributacao_municipal` (cTribMun)
  - `cnae`
  - `nbs_code`
  - `aliquota_iss`
  - `ibs_cbs_cst`, `ibs_cbs_classificacao`, `ibs_cbs_codigo_indicador_operacao`
  - `descricao_servico_padrao`
- Ficam na empresa: regime tributário, `regime_apuracao_sn`, ambiente, certificado etc.
- Migração: para cada empresa existente, criar um serviço "Serviço principal" copiando os campos
  atuais. Remover as colunas da empresa só depois que DPS builder, Spedy payload, worker, CSV/Stone
  e telas estiverem lendo de `servicos`.
- `Emissao` passa a guardar `servico_id`. CSV/Stone e webhook sem serviço indicado usam o serviço
  padrão da empresa (marcar um como padrão).
- `ModeloDescricao` pode opcionalmente ser vinculado a um serviço.

### 2. Tela de nota simplificada
Fluxo em etapas:
1. **Serviço** — escolher entre os serviços cadastrados. Se a empresa tiver só um, pular esta etapa.
2. **Valor** — informar o valor da nota.
3. **Destinatário/cliente** — selecionar ou informar o tomador.
4. **Validação** — mostrar o resumo da nota para conferência.
5. **Confirmação** — emitir.

### 3. (Próximo passo) Emissão via WhatsApp
- Reaproveitar o mesmo fluxo da nota simplificada (serviço → valor → cliente → validação → confirmação) em conversa no WhatsApp.
- Depende de 1 e 2.
