# INTEGRA 1.1 — Entrega e validação

Base: `INTEGRA_v1_Funcional.zip`. Identidade visual, CSS, login padrão, fluxos de solicitações, SST e Portaria preservados. SQLite e interface server-side mantidos para execução local. A versão antiga está isolada em `legacy/` e não é servida.

## Resultado da validação desta entrega

- 10 testes HTTP originais aprovados: login, perfis, CSRF, fluxo trabalhador → SST → Portaria, documentos, persistência, isolamento, notificações e regras de aptidão.
- 12 testes adicionais de segurança aprovados: criptografia/adulteração, vínculo criptográfico ao registro, migração idempotente, chave ausente, backup/restauração e sessões revogadas, filtro PDF e falha fechada do scanner (retorno simulado), privacidade e auditoria, MFA/reutilização de código, retenção e hold, Portaria por empresa/unidade, HTTPS em TestClient, tamanho de corpo streaming.
- 10 testes Node.js originais de verificação aprovados.
- Total: 32 testes automatizados aprovados. Os testes trabalham em bases temporárias e dados fictícios.
- Não foi realizado novo teste visual no navegador. Não houve execução de `iniciar.bat`, Docker, ClamAV real, servidor HTTPS real ou auditoria independente. O teste TLS verifica comportamento da aplicação, não a instalação de certificados.

## Implementado nesta etapa

Criptografia AES-256-GCM de anexos e backups; chave fora do código; migrações; restauração em caminho novo; autenticação TOTP opcional; HTTPS obrigatório quando configurado; proteção de upload e ponto de integração ClamAV; limite de corpo; canal de privacidade; eventos de segurança; trilha seletiva antes/depois; política de anexos encerrados com prévia, proteção e confirmação; restrição configurável da Portaria. Consulte `SEGURANCA_E_PRIVACIDADE.md`.

## Pendências técnicas e limites

- Criptografia integral da base ativa e arquivos temporários por volume/disco; custódia e rotação de chaves; permissões NTFS/servidor; TLS real; instalação e teste de antivírus; recuperação empresarial; monitoramento externo. Não guardar dados reais antes da implantação segura.
- Subperfis de SST por unidade/contratada; auditoria de todas as alterações e trilha imutável externa; políticas jurídicas de retenção por categoria e ciclo de vida dos backups; atendimento integral aos direitos dos titulares. A política implementada cobre exclusivamente anexos de solicitações encerradas.
- Mantidos os limites funcionais anteriores: agenda em lista, alertas ao consultar e notificações internas; sem execução automática em segundo plano, sem comunicação externa; cadastro de empresas/unidades/atividades/requisitos ainda sem edição completa; SQLite em desenvolvimento e sem PostgreSQL para produção.
- Validação jurídica e organizacional, auditoria de segurança independente, testes com usuários reais, piloto empresarial, integração com clínicas e fornecedores, análise financeira e pitch permanecem reservados para depois conforme solicitado.

Verificação adicional: servidor Uvicorn iniciado com seed em banco temporário, retorno HTTP 200 e texto da tela de login confirmados. Logs em `test-results/`.
