# 🛠️ **SIGMA-Frota | Sistema Integrado de Gestão de Manutenção & Ativos**

Arquitetura ponta a ponta de **Engenharia de Confiabilidade Mecânica, Controladoria de Ativos e Governança de Custos de Frota**. O projeto substitui a manutenção reativa e o descontrole de oficinas terceirizadas por um modelo relacional auditável, automações preventivas baseadas em hodômetro/telemetria e um motor rigoroso de auditoria de orçamentos e TCO (*Total Cost of Ownership*).

---

### 🚨 **O Desafio Econômico no Transporte Rodoviário**

Em frotas pesadas, a manutenção mal gerida corrói silenciosamente a margem operacional:

* **O Custo do "Dia Parado" (*Downtime*):** Cada dia de um conjunto cavalo + carreta parado na oficina custa cerca de **R$ 716 em custos fixos e afundados** (sem gerar receita e consumindo capital).
* **O Abismo Reativo:** Enquanto uma frota com gestão preventiva gasta entre **R$ 0,30 e R$ 0,50/km**, uma quebra corretiva em rota (socorro emergencial, guincho, transbordo e diária) custa até **5× mais**, destruindo o **OTIF** e o fluxo de caixa.
* **Cegueira em Orçamentos:** A ausência de cotações comparativas obrigatórias (*Three-Way Match*) e auditoria de Tempario (Homem-Hora) abre espaço para sobrepreço em oficinas terceiras e perda de prazos de **garantia de peças**.

---

### 🏗️ **Arquitetura Integrada da Solução (Modern Data Stack)**

O ecossistema foi desenhado conectando a operação diária à diretoria executiva:

1. **Camada de Captura & Automação (`apps_script/` & Google Sheets):**
   * Lançamento ágil de ordens de serviço e cotações na ponta.
   * Varredura diária disparando alertas preventivos automáticos de hodômetro e travando alçadas de aprovação financeira.
2. **Camada de Dados Relacional (`sql/` & PostgreSQL):**
   * Modelagem normalizada imutável (`ativo_frota`, `plano_preventivo`, `ordem_servico`, `orcamento_pecas_servicos`, `pneu_historico`).
   * *Views* analíticas calculando em tempo real Uptime, MTBF, MTTR, CPK de Pneus e *Saving*.
3. **Camada de Inteligência (`python/`):**
   * Motor automatizado de *Three-Way Match*, validação de prazos de garantia e modelagem de TCO.
---

### 📂 **Estrutura do Repositório**

```text
gestao-manutencao-ativos-frota/
├── README.md
├── LICENSE
├── requirements.txt
├── sql/
│   ├── 01_schema_manutencao_ddl.sql       # Schema relacional, chaves estrangeiras e restrições
│   ├── 02_seed_operacao_frota.sql         # Massa de dados operacionais para testes e simulações
│   └── 03_views_kpi_confiabilidade.sql    # Views analíticas (MTBF, MTTR, Disponibilidade, CPK, Saving)
├── apps_script/
│   └── alertas_preventiva_orcamento.gs    # Gatilho de hodômetro e fluxo de aprovação de alçadas
└── python/
    └── auditoria_orcamentos_tco.py        # Motor de auditoria de cotações, garantia e cálculo de TCO
```

---

### 📊 **Dicionário de Indicadores (KPIs de Manutenção)**

| Indicador | Regra de Negócio & Fórmula | Meta de Classe Mundial | Impacto no Negócio |
| :--- | :--- | :--- | :--- |
| **Disponibilidade Mecânica** | (Horas Totais − Horas Parado) ÷ Horas Totais × 100 | ≥ 95% | Assegura capacidade instalada para atender a malha sem recorrer a fretes terceirizados de alto custo. |
| **MTBF** *(Tempo Médio Entre Falhas)* | KM Total Rodado ÷ Nº de Falhas em Rota | > 45.000 km | Mensura a confiabilidade estrutural da frota e a eficácia da manutenção preventiva. |
| **MTTR** *(Tempo Médio Para Reparo)* | Horas Totais de Reparo ÷ Nº de Ocorrências | < 6 horas | Avalia a agilidade da oficina, disponibilidade de peças críticas e eficiência da mão de obra. |
| **PMC** *(Preventive Maintenance Compliance)* | Revisões Realizadas no Prazo ÷ Total Planejado × 100 | ≥ 90% | Inverte a curva de custos operacionais, eliminando surpresas e socorros rodoviários. |
| **CPK de Manutenção & Pneus** | (Peças + Mão de Obra + Pneus + Socorros) ÷ KM Rodado | Benchmark por frota | Alimenta diretamente o modelo de formação de preço de frete e margem de contribuição. |

---

## Licença

MIT. Veja o arquivo [LICENSE](LICENSE).
