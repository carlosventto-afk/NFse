# Push no master não coloca nada em produção

**Sintoma:** depois de vários pushes (07 a 08/12), o site em produção seguia
com o bundle de 04/12 — nenhuma das telas novas de NF-e/NFC-e no ar.

**Causa:** o deploy no Easypanel é disparado à mão (botão Deploy de cada
serviço). Além disso, até `b416311` a API não rodava as migrações ao subir:
um deploy sem `alembic upgrade head` no console deixava o código novo
consultando colunas inexistentes.

**Como conferir:** `curl https://nfse.gestaotecnologia.com/` → nome do
`/assets/index-*.js` → procurar no bundle um texto da tela nova; o header
`Last-Modified` do bundle diz de quando é o build.

**Fix permanente:**
- aplicado: CMD do Dockerfile roda `alembic upgrade head` antes do uvicorn
  (só a API; o worker tem comando próprio no Easypanel);
- pendente (no painel): ligar o deploy automático a cada push no Easypanel.
