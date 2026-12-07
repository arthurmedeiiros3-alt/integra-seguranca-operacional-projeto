# INTEGRA | Segurança Operacional Conectada

Versão 1.1 — Segurança e Privacidade, de desenvolvimento local — aplicação funcional com servidor Python/FastAPI, interface HTML renderizada no servidor, CSS e identidade visual reaproveitados do ZIP `integra atual(2).zip`, e banco relacional SQLite persistente. O código anterior permanece em `legacy/` apenas como referência e para os testes de regressão; não é servido pela aplicação.

## Iniciar no Windows

1. Instale Python 3.12 ou 3.13 (marque a opção do Python Launcher). É necessária internet na primeira instalação de dependências.
2. Extraia o ZIP por completo.
3. Execute `iniciar.bat`. O script cria um ambiente virtual, instala as dependências, cria o banco com dados fictícios e inicia o servidor na porta 8000.
4. Abra http://127.0.0.1:8000 no navegador. Se abrir antes de o servidor iniciar, recarregue a página. Mantenha o terminal aberto. Ctrl+C encerra.

**Não use Live Server nem abra `legacy/index.html` para iniciar esta versão.** O servidor é necessário para autenticação, banco e regras de negócio.

### Comandos manuais (PowerShell)

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe setup_db.py --demo
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Linux/macOS: `python3 -m venv .venv`, `.venv/bin/python -m pip install -r requirements.txt`, `.venv/bin/python setup_db.py --demo`, `.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8000`.

### Contas locais de teste

Todas as contas abaixo usam a senha **`Integra-local-2026!`**. São contas reais no banco com registros exclusivamente fictícios. Não utilize essas contas em ambiente empresarial.

| Perfil | E-mail | Cenário |
|---|---|---|
| SST/Admin | `sst@integra.test` | Gerencia a operação fictícia |
| Portaria | `portaria@integra.test` | Verifica requisitos |
| Trabalhador | `marina@integra.test` | ASO vencido |
| Trabalhador | `carlos@integra.test` | Requisitos atendidos na Torre B |
| Trabalhador | `paulo@integra.test` | NR-35 ausente |
| Trabalhador | `ana@integra.test` | ASO perto do vencimento |

## Fluxo recomendado para validação manual

- Entre como Marina, abra Minhas solicitações e envie Exame ocupacional, selecionando ASO. Opcionalmente anexe PDF fictício.
- Saia. Entre como SST, abra Pendências e solicitações, mude o status para Em análise e depois Aprovada. Agende data futura, local e responsável.
- Entre novamente como Marina; confira agenda e notificações. Verifique que `/app/workers` retorna 403.
- Entre como Portaria, selecione Marina e Torre B. Resultado NÃO APTO. A aprovação e o agendamento não modificam a validade do ASO.
- SST registra o ASO atualizado em Documentos, com referência, emissão, validade e resultado de conferência. Se efetivamente válido e os demais requisitos forem atendidos, a nova verificação da Portaria retorna APTO.
- Feche e reabra o servidor: solicitações e verificações permanecem no arquivo SQLite.

## Implementação

- Autenticação por senha com scrypt, salt aleatório, token de sessão aleatório armazenado por hash, cookies HttpOnly/SameSite, expiração, logout e proteção CSRF. Limite simples de tentativas por processo. Sem escolha livre de perfil; o login mantém o estilo anterior, com um único botão de entrada.
- Portal do trabalhador: cadastro, documentos, solicitações de exame/treinamento/renovação/regularização, anexos PDF de até 5 MB, acompanhamento, correções, cancelamento, agenda, notificações.
- SST: cadastro e edição de trabalhadores e criação da conta, cadastro de empresas contratadas, unidades, tipos documentais, atividades e requisitos, gestão de solicitações, agendamento/reagendamento, registro de documento validado, histórico e auditoria.
- Portaria: verificação por trabalhador e atividade/área/unidade, histórico, resultado calculado somente pelo servidor. A Portaria não recebe arquivos ou informações clínicas. Requisitos ausentes/vencidos/não atendidos bloqueiam. Sem requisitos cadastrados, bloqueia por padrão. A aprovação de uma solicitação não valida o documento.
- Alertas: vencimentos e atrasos são calculados ao abrir o painel/central; notificações de eventos são persistidas imediatamente. Não há serviço de e-mail/SMS nem job em segundo plano.
- Banco: `schema.sql`, chaves estrangeiras, índices e transações. SQLite no diretório `data/`, fora dos arquivos públicos. `setup_db.py --demo` é idempotente; inicialização normal cria o esquema, sem dados de exemplo. Migrações incrementais de segurança executadas na inicialização, preservando dados existentes.
- API: `POST /api/checks` usa a mesma regra do backend com cookie e cabeçalho `X-CSRF-Token`; páginas e ações HTML usam rotas HTTP autenticadas. Não há uma API REST completa separada para cada módulo, pois o frontend é renderizado e integrado diretamente pelo servidor.
- Isolamento: uma organização cliente (tenant) possui empresas contratadas e unidades. SST e Portaria operam no escopo da organização, trabalhadores somente em seus registros. A Portaria pode ter acesso restrito a empresas e unidades por configuração local. SST ainda tem acesso à organização inteira; não há subperfis SST por unidade.

## Configuração e implantação futura

- `INTEGRA_DB`: caminho do banco. Padrão `data/integra.sqlite3`.
- `INTEGRA_HTTPS=1`: exige requisição HTTPS, cookies Secure e HSTS. Ative exclusivamente com TLS corretamente configurado e proxy confiável, conforme SEGURANCA_E_PRIVACIDADE.md. O padrão local é HTTP loopback.
- `python setup_db.py --tenant "Minha organização" --email admin@exemplo.com` cria organização e conta SST, solicitando senha em terminal.
- `python setup_db.py --tenant "Minha organização" --email portaria@exemplo.com --portaria` cria operador na organização existente.
- `python backup.py` gera backup SQLite criptografado e autenticado (`.sqlite3.enc`). A restauração exige a chave original e um caminho novo. Confira `SEGURANCA_E_PRIVACIDADE.md` para comandos e cuidados.
- Dockerfile/Compose incluídos como configuração opcional, **não executados neste ambiente**. Com Docker: `docker compose build`, `docker compose run --rm integra python setup_db.py --demo`, `docker compose up`. Porta local 8000, volume persistente.

## Testes

```bash
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```

Testes antigos (opcional, Node.js): `cd legacy` e `npm test`.

Teste de navegador fornecido em `tests/browser_smoke.py`: execute contra um banco **isolado** com seed novo e servidor na porta 8765. Instale Chromium via `python -m playwright install chromium` ou configure `CHROMIUM_PATH`. O teste altera o banco fictício. Neste ambiente, a política do Chromium bloqueou a navegação até o servidor local (`ERR_BLOCKED_BY_ADMINISTRATOR`); portanto não se afirma validação visual ou E2E em navegador. Os testes HTTP integrados passaram.

## Limites importantes

Não é uma solução certificada ou pronta para produção. Use apenas dados fictícios nesta fase. Não houve validação jurídica/LGPD, teste com trabalhadores reais, integração com clínicas ou fornecedores, teste de carga ou auditoria independente. Os anexos PDF e backups estão criptografados com AES-256-GCM. A base SQLite em operação continua com metadados em texto claro; requer proteção de disco/volume, custódia externa da chave e infraestrutura adequada. O filtro PDF não substitui antivírus; integração opcional com ClamAV depende de instalação e atualização de assinaturas. O ASO e exames dependem do profissional competente; não determina necessidade clínica nem substitui autorização de trabalho. PostgreSQL, subperfis administrativos, tarefas automáticas e monitoramento externo continuam para evolução.

Consulte `SEGURANCA_E_PRIVACIDADE.md` para ativar controles avançados e `PENDENCIAS_E_TESTES.md` para escopo verificado e tarefas adiadas.
