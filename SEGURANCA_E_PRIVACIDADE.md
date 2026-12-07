# INTEGRA 1.1 — Segurança e Privacidade

Ambiente de desenvolvimento local, com dados fictícios. Não constitui declaração de conformidade à LGPD, certificação ou autorização para uso com dados reais.

## Iniciar e atualizar

Execute `iniciar.bat` no Windows, como na v1.0. A primeira execução instala `cryptography` e cria a chave de criptografia. O login principal mantém os campos, identidade visual e credenciais fictícias anteriores. MFA é opcional no modo local e não altera a tela inicial; quando habilitado, solicita o código após a primeira validação da senha.

Para preservar os dados fictícios de uma instalação v1.0: pare o servidor, faça uma cópia de segurança protegida da pasta `data` antiga, extraia a v1.1 em nova pasta e copie `data` para ela antes de iniciar. Não copie banco enquanto houver processos escrevendo nele. A inicialização aplica as migrações 1 e 2, cifrando anexos antigos e adicionando tabelas e colunas. A migração é idempotente; `secure_delete` e checkpoint WAL são usados, mas não garantem eliminação física de cópias antigas, snapshots, páginas de disco ou backups. Descarte de cópias deve seguir política aprovada. Não há reversão automática para a v1.0. Use apenas banco de teste.

## 1. Criptografia de anexos e backups

- AES-256-GCM por meio da biblioteca `cryptography`, nonce aleatório a cada gravação e autenticação vinculada ao tipo, organização e ID do registro. Anexo adulterado ou movido a outro registro é recusado. A chave não é incluída no ZIP ou no backup cifrado.
- Chave de 32 bytes gerada localmente, padrão `data/integra.key`, ou caminho absoluto definido por `INTEGRA_KEY_FILE`. Preserve a chave em separado do backup. Não compartilhe ou versione a chave; para produção, mantenha-a fora do volume do banco, com controle de acesso e gestão de segredos. Se a chave for perdida, os anexos e backups não poderão ser recuperados; a aplicação não gera substituição automática para base migrada.
- **A base SQLite ativa não é integralmente criptografada**: nomes, metadados, referências, observações, dados de saúde ocupacional e registros de auditoria permanecem em texto claro no arquivo de banco. A proteção integral precisa de volume/disco criptografado (por exemplo BitLocker ou LUKS), permissões de sistema e procedimento de gestão de chaves. No Windows, `chmod` não substitui ACLs NTFS.
- Não armazene diagnósticos, laudos clínicos detalhados nem resultados de exames desnecessários. Os formulários incluem aviso; não é possível garantir que um usuário não os digite.
- Download continua condicionado ao perfil, titularidade e organização. Portaria não recebe anexos.

## 2. Backup e restauração

Com o ambiente virtual ativado (`.venv\Scripts\activate` no Windows):

```text
python backup.py
python backup.py --restore data/backups/ARQUIVO.sqlite3.enc --destination data/restauracao.sqlite3
```

Substitua ARQUIVO pelo nome real. A restauração exige a chave original, verifica autenticidade, integridade SQLite e chaves estrangeiras, invalida sessões e cria um novo banco e chave correspondente. Nunca sobrescreve o banco em uso. Para verificar o banco restaurado, inicie em outra porta com `INTEGRA_DB` apontando para o novo caminho e, se necessário, `INTEGRA_KEY_FILE` correspondente. Um backup usa snapshot temporário em claro no diretório temporário do sistema; mantenha também essa área em volume protegido. O backup é lido em memória, apropriado para pequenas bases de desenvolvimento, não uma solução de backup empresarial de grande porte. Defina rotina, retenção, cópias externas, custódia de chave e teste de recuperação antes de um piloto. Backups anteriores à v1.1 podem estar em claro.

## 3. Autenticação em dois fatores

Acesso ao terminal do servidor deve ser limitado ao operador autorizado. Ative o ambiente virtual e execute:

```text
python privacy_admin.py mfa-enroll --email sst@integra.test
```

Adicione a chave exibida a um aplicativo autenticador (TOTP SHA-1, 6 dígitos, período de 30 s), e confirme o código atual. Não compartilhe o segredo. Após cadastrar, as sessões são revogadas. Aguarde o próximo código para o primeiro login, pois o código de cadastro não pode ser reutilizado. O segredo é criptografado e o servidor impede reutilização do mesmo intervalo. Em caso de perda do autenticador, o operador autorizado pode usar `mfa-reset --email ...`, confirmar RESET e cadastrar novo segredo. Não há recuperação automática nem códigos de recuperação. Defina `INTEGRA_REQUIRE_MFA=1` para bloquear SST/Portaria que ainda não tenham MFA. Modo local fictício mantém a opção desativada por padrão. Não use contas de demonstração em produção.

## 4. HTTPS e verificação de arquivos

- Modo local: HTTP em `127.0.0.1:8000`, sem exposição à rede. Não envie dados reais.
- Em futura implantação, configure certificado TLS e proxy reverso, limite o backend a uma rede privada/loopback, configure Uvicorn para aceitar cabeçalhos encaminhados somente de IPs confiáveis e ative `INTEGRA_HTTPS=1`. A aplicação recusa HTTP e envia cookies Secure e HSTS quando ativada. A emissão de certificados, a configuração de proxy e o teste TLS reais não foram feitos.
- Upload limitado a PDF de até 5 MB; corpo HTTP limitado a 6 MB mesmo em streaming. Verificação básica de cabeçalho, final do arquivo e nomes de recursos ativos/criptografados. O filtro é heurístico, pode recusar PDFs legítimos e não detecta toda forma de conteúdo malicioso.
- Instale e mantenha atualizado ClamAV em ambiente controlado. Configure `INTEGRA_CLAMSCAN` com o caminho do executável `clamscan` e `INTEGRA_REQUIRE_SCAN=1`. O upload falha quando o antivírus não está disponível, dá erro ou identifica ameaça. A integração chama o scanner por subprocesso sem shell e com limite de 30 segundos. A máquina de desenvolvimento não possui ClamAV: a política de erro e detecção foi testada com simulador do retorno, não com um antivírus real. Anexos anteriores à ativação não são reescaneados automaticamente.

## 5. Permissões e eventos de segurança

- Trabalhador vê apenas seus próprios registros; SST e Portaria são isolados por organização. A Portaria só pode verificar requisitos, sem acesso ao PDF/solicitações/privacidade.
- Restrição adicional para Portaria (IDs de empresa/unidade devem pertencer à organização): `python privacy_admin.py portaria-scope --email portaria@integra.test --company 1 --unit 1`. Pode repetir as opções. O comando substitui listas e revoga sessões. Lista vazia bloqueia todas as opções daquela dimensão. Sem configuração a Portaria continua com escopo da organização. O escopo vale para opções do formulário, API, checagens e histórico, incluindo a empresa/unidade registradas na data da verificação. Histórico anterior sem snapshot fica oculto para contas restritas. IDs 1 são apenas exemplo do seed fictício. Ainda não há subperfis SST por contratada ou unidade.
- Auditoria registra estados anteriores/novos em transições de solicitações, privacidade, agendamentos, alteração de vínculo/status de trabalhador e registro de documentos. Não registra senhas, anexos ou texto clínico no detalhamento. Ainda não registra todas as alterações possíveis e não é trilha imutável independente.
- Área Privacidade no SST mostra eventos conhecidos da organização, como credenciais recusadas, MFA, acesso recusado e adulteração de anexo. Não há alertas externos/SIEM, limitação distribuída de login, nem detecção completa de intrusões. Operadores locais consultam eventos por `python privacy_admin.py events --tenant 1`.

## 6. Atendimento de privacidade

No menu Privacidade, o trabalhador registra pedidos de acesso, correção, informações sobre tratamento ou revisão de retenção. SST recebe notificação e pode analisar e responder, com histórico. A ferramenta não entrega automaticamente cópias integrais de dados nem exclui informações sob obrigação de conservação. Responsável autorizado deve verificar identidade, escopo, prazo e encaminhamento; não envie informações clínicas nas respostas. Não é um procedimento jurídico completo.

## 7. Retenção de anexos — controle conservador

Desativada por padrão; nenhum prazo legal presumido. Após definição e aprovação do responsável, o operador pode configurar prazo para anexos de solicitações encerradas, usando a data conhecida de encerramento na auditoria. Exemplo exclusivamente de teste (90 dias NÃO é recomendação legal):

```text
python privacy_admin.py retention --tenant 1 --days 90 --enable
python privacy_admin.py hold --tenant 1 --request 3
python privacy_admin.py purge --tenant 1
```

O último comando gera somente a prévia. O comando hold protege o anexo da solicitação 3 (use ID existente). `--release` libera somente após autorização. A remoção requer revisão, backup aprovado e comando explícito `python privacy_admin.py purge --tenant 1 --apply --confirm EXCLUIR-ANEXOS`. Não apaga documentos ASO, solicitações abertas, cadastro, auditoria, metadados ou backups. Anexos encerrados sem evento conhecido não são elegíveis. A política não roda automaticamente. Revise retenção de backups e todos os demais registros posteriormente; a remoção lógica não garante eliminação física de cópias. Para desativar, use `retention` sem `--enable`.

## 8. Antes de utilizar dados reais

Continuam pendentes: validação jurídica e organizacional (responsabilidades, bases legais, direitos, retenção por categoria, incidentes, contratos), avaliação de segurança independente, criptografia do volume, TLS, gerenciamento de chaves em infraestrutura apropriada, ClamAV real, monitoramento e controles administrativos granulares, testes de carga, recuperação e validação com usuários reais. Integrações externas e implantação empresarial continuam fora desta etapa.
