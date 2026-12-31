# SIGMA-Frota | Gestão de Manutenção de Ativos de Frota

[![CI](https://github.com/railodsouza/gestao-manutencao-ativos-frota/actions/workflows/ci.yml/badge.svg)](https://github.com/railodsouza/gestao-manutencao-ativos-frota/actions/workflows/ci.yml)

![Painel de KPIs de confiabilidade gerado das views sobre o seed generalizado](docs/painel-kpis.svg)

**Demonstração:** [dashboard de confiabilidade](https://railodsouza.github.io/gestao-manutencao-ativos-frota/)
(GitHub Pages, a partir de `docs/index.html`; detalhes em
[Dashboard](#dashboard-github-pages)). Abas do dashboard, com endereço
próprio:

- [Visão geral](https://railodsouza.github.io/gestao-manutencao-ativos-frota/#visao-geral)
- [Alertas preditivos](https://railodsouza.github.io/gestao-manutencao-ativos-frota/#alertas-preditivos)
- [Por segmento e tipo de ativo](https://railodsouza.github.io/gestao-manutencao-ativos-frota/#segmentos-tipos)
- [Simuladores (TCO e auditoria)](https://railodsouza.github.io/gestao-manutencao-ativos-frota/#simuladores)
- [Metodologia](https://railodsouza.github.io/gestao-manutencao-ativos-frota/#metodologia)

Projeto de portfólio de **gestão de manutenção de frota adequado a todos os
tipos e segmentos do transporte**: modelo relacional em PostgreSQL com
parâmetros por segmento, tipos de ativo além do caminhão (carreta,
implemento, empilhadeira, gerador, unidade de refrigeração, van,
utilitário) e unidade de uso genérica (km, horas ou ciclos). KPIs de
confiabilidade (disponibilidade, MTBF, MTTR, PMC, CPK e auditoria de
orçamentos) são calculados em views, por ativo, por segmento e por tipo.
Sobre a mesma base, o **alerta preditivo** projeta a próxima preventiva
pelo uso médio diário, sinaliza MTBF em queda entre períodos e CPK acima
da meta do segmento, em lista ordenada por urgência; e o **comparativo
de período e meta** confronta os últimos 30 dias com os 30 anteriores e
o realizado com a meta de cada segmento, com variação em pontos
percentuais e semáforo.
O motor em Python (somente biblioteca padrão) faz auditoria de cotações,
garantia e TCO parametrizáveis por segmento e tipo, e o Apps Script alerta
preventivas e aplica alçadas de aprovação.

Todos os dados do seed são fictícios. O seed é gerado por script
reprodutível com semente fixa (`python/gerar_seed.py`), simulando cerca de
90 dias de operação; as datas são relativas a `CURRENT_DATE`/`now()`, então
as views de janela retornam dados em qualquer dia de execução.

## O seed em números (saída real das views)

Snapshot da geração atual do seed (os valores de janela variam levemente
com o dia da consulta, porque as datas são relativas):

| Indicador | Valor |
| --- | --- |
| Ativos / segmentos / tipos de ativo | 34 / 12 / 9 |
| Ordens de serviço (cerca de 90 dias) | 151 |
| Orçamentos auditados / cotações | 63 / 189 |
| Execuções preventivas / pneus controlados | 123 / 72 |
| Disponibilidade média (30 dias) | 95,58% (26 de 34 ativos na meta do segmento) |
| PMC geral | 77,78% |
| Desvios de orçamento | 34 de 63 acima da menor cotação, 21 fora da tolerância do segmento |
| Saving líquido da auditoria | -R$ 3.726,20 (negativo = sobrepreço) |
| Alertas preditivos | 22 (9 preventivas vencidas, 2 MTBF em queda, 8 CPK acima da meta, 3 preventivas próximas) |
| Comparativo geral (30d x 30d anteriores) | Disponibilidade 95,58% x 97,10% (-1,52 p.p., amarelo); PMC 71,43% x 79,49% (-8,06 p.p., vermelho) |

## Estrutura

```text
gestao-manutencao-ativos-frota/
|-- README.md
|-- LICENSE
|-- requirements.txt                    # sem dependências: só stdlib
|-- sql/
|   |-- 01_schema_manutencao_ddl.sql    # tabelas de referência, CHECKs, FKs
|   |-- 02_seed_operacao_frota.sql      # seed gerado (não editar à mão)
|   `-- 03_views_kpi_confiabilidade.sql # views de KPI por ativo/segmento/tipo
|-- python/
|   |-- auditoria_orcamentos_tco.py     # auditoria, garantia, TCO, metas
|   |-- preditivo_comparativo.py        # alerta preditivo e comparativo
|   |-- gerar_seed.py                   # gera o seed (semente fixa 42)
|   `-- gerar_dashboard.py              # exporta views p/ dashboard e painel
|-- tests/
|   |-- test_auditoria_tco.py           # unittest (stdlib)
|   |-- test_preditivo_comparativo.py   # alerta preditivo e comparativo
|   `-- test_segmentos_tipos_unidades.py # segmentos, tipos, km/horas/ciclos
|-- docs/
|   |-- index.html                      # dashboard estático (GitHub Pages)
|   `-- painel-kpis.svg                 # painel gerado das views
|-- apps_script/
|   `-- alertas_preventiva_orcamento.gs # alertas + alçadas (Google Sheets)
|-- scripts/
|   `-- smoke_test.sh                   # sobe schema+seed+views e consulta
`-- .github/workflows/ci.yml            # testes Python + PostgreSQL no CI
```

## Matriz de segmentos

Parâmetros em `manutencao.segmento_transporte` (SQL) e em `SEGMENTOS`
(Python). A jornada define a base de horas da disponibilidade
(`horas_operacao_dia x 30`); a tolerância define quando um desvio de
orçamento vira alerta.

| Segmento | Unidade predominante | Meta disponibilidade | Meta PMC | Tolerância desvio | Jornada (h/dia) | Meta CPK (R$/km) | Meta CPK (R$/hora) | Licença especial |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Carga geral | km | 92% | 90% | 3% | 24 | 0,0900 | 0,8500 | não |
| Fracionado | km | 93% | 92% | 3% | 18 | 0,0600 | 0,8500 | não |
| Granel sólido | km | 90% | 88% | 4% | 24 | 0,1000 | 0,8500 | não |
| Granel líquido e combustíveis | km | 94% | 95% | 2% | 24 | 0,1000 | 0,8500 | sim |
| Refrigerado | horas | 95% | 95% | 2% | 24 | 0,0750 | 0,8500 | não |
| Contêiner | km | 91% | 90% | 3% | 20 | 0,1200 | 0,8500 | não |
| Carga perigosa | km | 95% | 97% | 1% | 24 | 0,1000 | 0,8500 | sim |
| Veículos (cegonha) | km | 92% | 90% | 3% | 20 | 0,0900 | 0,8500 | não |
| Mudanças | km | 90% | 85% | 5% | 12 | 0,0600 | 0,8500 | não |
| E-commerce / last mile | km | 94% | 92% | 3% | 14 | 0,0500 | 0,8500 | não |
| Frota própria | km | 93% | 90% | 3% | 16 | 0,0600 | 0,8500 | não |
| TAC / agregado | km | 90% | 85% | 5% | 24 | 0,1000 | 0,8500 | não |

A meta de CPK existe nas duas unidades porque um mesmo segmento mistura
veículo em km com empilhadeira em horas, e CPK de unidades diferentes
não é comparável; ativo em ciclos não tem pneu e não entra no alerta de
CPK. Como as demais metas, são pontos de partida de portfólio, não
benchmarks de mercado.

## Tipos de ativo

Parâmetros em `manutencao.tipo_ativo_ref` (SQL) e em `TIPOS_ATIVO`
(Python). Placa é anulável: equipamento sem placa é identificado por
número de série.

| Tipo de ativo | Unidade padrão | Placa | Pneus (CPK) | Exemplo de plano preventivo |
| --- | --- | --- | --- | --- |
| Cavalo mecânico | km | sim | sim | Revisão A a cada 20.000 km / 90 dias |
| Caminhão rígido | km | sim | sim | Revisão A a cada 15.000 km / 90 dias |
| Carreta / semirreboque | km | sim | sim | Eixos e cubos a cada 30.000 km |
| Implemento | ciclos | não | não | Inspeção de estrutura a cada 300 ciclos |
| Empilhadeira | horas | não | sim (em horas) | Revisão a cada 500 h |
| Gerador | horas | não | não | Revisão a cada 250 h |
| Unidade de refrigeração | horas | não | não | Revisão a cada 1.000 h |
| Van / furgão | km | sim | sim | Revisão A a cada 10.000 km |
| Utilitário / pickup | km | sim | sim | Revisão A a cada 10.000 km |

Planos preventivos são por tipo de ativo e, opcionalmente, por segmento
(`segmento_codigo NULL` vale para todos): por exemplo, inspeção de kit de
emergência só para cavalo de carga perigosa e inspeção de bomba/tomada de
força só para granel líquido. O intervalo é na unidade do plano
(km, horas ou ciclos) e/ou por dias; vence o primeiro.

## Como configurar os parâmetros

As views leem os parâmetros das tabelas de referência, não de constantes.
Para calibrar metas e tolerâncias da sua operação:

```sql
-- Exemplo: apertar a meta de PMC do refrigerado e a tolerância do TAC
UPDATE manutencao.segmento_transporte
   SET meta_pmc_pct = 96.00
 WHERE codigo_segmento = 'refrigerado';

UPDATE manutencao.segmento_transporte
   SET tolerancia_desvio_orcamento_pct = 4.00,
       horas_operacao_dia = 20
 WHERE codigo_segmento = 'tac_agregado';

-- Novo plano preventivo específico de segmento
INSERT INTO manutencao.plano_preventivo
    (tipo_ativo_codigo, segmento_codigo, nome_revisao, unidade_uso,
     intervalo_uso, tolerancia_uso, intervalo_dias, tolerancia_dias)
VALUES
    ('van', 'ecommerce_last_mile', 'Inspecao semanal de rota',
     'km', 2500, 150, 7, 1);
```

No Python, os mesmos parâmetros vivem em `SEGMENTOS` e `TIPOS_ATIVO` em
`python/auditoria_orcamentos_tco.py`; mantenha os dois lados alinhados.

## Modelo de dados

```mermaid
erDiagram
    SEGMENTO_TRANSPORTE ||--o{ ATIVO_FROTA : classifica
    TIPO_ATIVO_REF ||--o{ ATIVO_FROTA : classifica
    TIPO_ATIVO_REF ||--o{ PLANO_PREVENTIVO : define
    SEGMENTO_TRANSPORTE |o--o{ PLANO_PREVENTIVO : "refina (opcional)"
    ATIVO_FROTA ||--o{ ORDEM_SERVICO : recebe
    ORDEM_SERVICO ||--o{ ORCAMENTO_PECAS_SERVICOS : gera
    ORCAMENTO_PECAS_SERVICOS ||--o{ COTACAO : compara
    PLANO_PREVENTIVO ||--o{ EXECUCAO_PREVENTIVA : agenda
    ATIVO_FROTA ||--o{ EXECUCAO_PREVENTIVA : cumpre
    ATIVO_FROTA ||--o{ PNEU_HISTORICO : usa
```

- `segmento_transporte` / `tipo_ativo_ref`: referência com parâmetros
  (unidade predominante/padrão, metas, tolerância, jornada, placa/pneus).
- `ativo_frota`: segmento + tipo + modelo livre, placa validada quando
  houver, hodômetro/horímetro/ciclimetro coexistindo e
  `unidade_uso_principal` dizendo qual contador manda no MTBF/PMC/TCO.
- `plano_preventivo`: por tipo e segmento opcional, intervalo e tolerância
  na unidade do plano e em dias.
- `ordem_servico`: preventiva ou corretiva (interna/externa),
  `uso_abertura` na unidade do ativo e `hodometro_abertura` como espelho
  legado em km (NULL para horas/ciclos).
- `orcamento_pecas_servicos`: item aprovado de uma OS;
  `valor_total_aprovado` é coluna gerada; garantia por meses e por uso
  (`garantia_uso` + `unidade_garantia`).
- `cotacao`: uma linha por fornecedor e orçamento, CNPJ com dígitos
  verificadores validados (`manutencao.valida_cnpj`, módulo 11).
- `execucao_preventiva`: planejado x executado em data e uso (base do PMC).
- `pneu_historico`: pneu por número de fogo; CPK em km ou em horas
  (empilhadeira) via `uso_acumulado` + `unidade_uso`.

FKs são `NOT NULL` com `ON DELETE RESTRICT` e índice próprio. Status e
códigos usam snake_case sem acento, validados por CHECK/FK. Chaves são
`GENERATED BY DEFAULT AS IDENTITY` e instantes usam `TIMESTAMPTZ`.

## Como rodar o SQL (PostgreSQL 13+)

```bash
psql -v ON_ERROR_STOP=1 -f sql/01_schema_manutencao_ddl.sql
psql -v ON_ERROR_STOP=1 -f sql/02_seed_operacao_frota.sql
psql -v ON_ERROR_STOP=1 -f sql/03_views_kpi_confiabilidade.sql

psql -c "SELECT * FROM manutencao.vw_disponibilidade_ativo;"
psql -c "SELECT * FROM manutencao.vw_confiabilidade_ativo;"
psql -c "SELECT * FROM manutencao.vw_confiabilidade_segmento;"
psql -c "SELECT * FROM manutencao.vw_confiabilidade_tipo_ativo;"
psql -c "SELECT * FROM manutencao.vw_pmc;"
psql -c "SELECT * FROM manutencao.vw_auditoria_orcamentos;"
psql -c "SELECT * FROM manutencao.vw_cpk_pneus;"
psql -c "SELECT * FROM manutencao.vw_tco_manutencao_ativo;"
psql -c "SELECT * FROM manutencao.vw_alertas_preditivos
          ORDER BY prioridade, dias_para_vencer NULLS LAST,
                   variacao_mtbf_pct NULLS LAST,
                   excesso_cpk_pct DESC NULLS LAST, codigo_ativo;"
psql -c "SELECT * FROM manutencao.vw_comparativo_periodo_segmento;"
psql -c "SELECT * FROM manutencao.vw_comparativo_periodo_geral;"
```

Ou de uma vez, com as variáveis padrão do libpq
(`PGHOST`, `PGPORT`, `PGUSER`, `PGPASSWORD`, `PGDATABASE`):

```bash
bash scripts/smoke_test.sh
```

Para regenerar o seed (mesma saída, semente fixa) e o dashboard/painel a
partir de um banco com as views aplicadas:

```bash
python python/gerar_seed.py        # regrava sql/02_seed_operacao_frota.sql
python python/gerar_dashboard.py   # injeta JSON em docs/index.html e painel
```

## Fórmulas dos KPIs (views)

| KPI | View | Fórmula e regras |
| --- | --- | --- |
| Disponibilidade | `vw_disponibilidade_ativo` | Janela móvel de 30 dias; base = jornada do segmento x 30 (720h na operação contínua, 420h no last mile, 360h em mudanças). Downtime = `horas_parado_oficina` de OS abertas na janela e não canceladas. Limitada a [0, 100] e comparada à meta do segmento. |
| MTBF | `vw_confiabilidade_ativo` | Na unidade principal do ativo (`mtbf_uso` + `unidade_uso`: km, horas ou ciclos). Com 2+ falhas corretivas concluídas na janela: média dos intervalos de uso entre falhas (`intervalos_entre_falhas`). Com 1 falha: uso desde a falha (`desde_unica_falha`, censurado). NULL sem falha. `mtbf_km` é o espelho legado, só para ativo em km. |
| MTTR (h) | `vw_confiabilidade_ativo` | Média de `horas_parado_oficina` das corretivas concluídas da janela. NULL sem falha. |
| PMC | `vw_pmc`, `vw_pmc_segmento`, `vw_pmc_tipo_ativo` | Conformes / planejadas vencidas (não canceladas) x 100, por ativo, segmento, tipo e geral. Conforme = executada dentro da tolerância de uso (na unidade do plano) **e** de dias. Comparado à meta de PMC do segmento. |
| Confiabilidade agregada | `vw_confiabilidade_segmento`, `vw_confiabilidade_tipo_ativo` | Ativos, falhas, MTBF médio dos intervalos na unidade predominante/padrão, MTTR médio, disponibilidade média e PMC do grupo. |
| Auditoria / saving | `vw_auditoria_orcamentos` | Compara o aprovado com a **menor** cotação. `saving = (menor - aprovado) x quantidade` (negativo = sobrepreço). `desvio_percentual` e `dentro_tolerancia_segmento` aplicam a tolerância do segmento; `flag_desvio` mantém a regra estrita. |
| CPK de pneus | `vw_cpk_pneus` | `(custo_aquisicao + custo_recapagens) / uso_acumulado`, em R$/km ou R$/hora conforme o pneu, com desgaste de sulco em %. NULL com uso = 0. |
| TCO de manutenção | `vw_tco_manutencao_ativo` | Custo aprovado em OS não canceladas de 90 dias dividido pelo uso rodado estimado na janela (uso atual - menor uso de abertura de OS). Aproximação sem telemetria; NULL quando não dá para estimar. |
| Uso médio diário | `vw_uso_medio_diario_ativo` | (Uso atual - menor uso de abertura de OS não cancelada dos últimos 90 dias, na unidade principal) / dias decorridos desde essa OS (mínimo 1 dia). Em horas, limitado a 24 h/dia. NULL sem OS na janela ou sem avanço de contador. |
| Próxima preventiva projetada | `vw_proxima_preventiva_ativo` | Por ativo e plano aplicável, da última execução executada: vencimento por uso = uso executado + intervalo de uso, convertido em data pelo uso médio diário (só quando a unidade do plano é a unidade principal do ativo); vencimento por dias = data executada + intervalo em dias. Vale o primeiro (`criterio_vencimento`). Plano sem execução anterior fica sem projeção. |
| MTBF por período | `vw_mtbf_periodos_ativo` | MTBF dos últimos 30 dias e dos 30 dias anteriores, média dos intervalos de uso entre falhas corretivas concluídas em cada janela, com a variação percentual entre os períodos. Sem intervalo medido em um período, o MTBF dele é NULL. |
| CPK do ativo x meta | `vw_cpk_ativo` | CPK médio dos pneus em uso do ativo, na unidade principal, contra a meta de CPK do segmento para essa unidade, com o excesso percentual. Sem pneu em uso na unidade (ou ativo em ciclos): NULL. |
| Alertas preditivos | `vw_alertas_preditivos` | Um alerta por ativo e tipo, com severidade e prioridade de urgência (regras na seção seguinte). |
| Comparativo de período e meta | `vw_comparativo_periodo_segmento`, `vw_comparativo_periodo_geral` | Últimos 30 dias contra os 30 anteriores e realizado atual contra a meta do segmento, variação em pontos percentuais e semáforo (regras na seção seguinte). Disponibilidade é a média dos ativos do segmento em cada janela; PMC do período conta as preventivas com data planejada na janela. |

## Alerta preditivo e comparativo: regras

**Alerta preditivo** (`vw_alertas_preditivos`, espelhado em
`python/preditivo_comparativo.py`), um alerta por ativo e tipo:

- **Preventiva próxima**: o plano aplicável mais urgente do ativo vence
  em até 15 dias ou já venceu, pela projeção da view
  `vw_proxima_preventiva_ativo`. Severidade **crítica** se vencida,
  **alta** se vence em até 7 dias, **média** entre 8 e 15 dias.
- **MTBF em queda**: variação do MTBF (últimos 30 dias contra os 30
  anteriores) de -20% ou mais, com intervalo entre falhas medido nos
  dois períodos. **Alta** com queda de 50% ou mais, **média** entre 20%
  e 50%.
- **CPK acima da meta**: CPK médio do ativo estritamente acima da meta
  de CPK do segmento para a unidade do ativo. **Alta** com excesso de
  50% ou mais, **média** abaixo disso.

A lista é ordenada por urgência pela coluna `prioridade`: 1 preventiva
vencida, 2 preventiva em até 7 dias, 3 alerta alto de MTBF/CPK,
4 preventiva entre 8 e 15 dias, 5 alerta médio de MTBF/CPK. Dentro da
prioridade: menor `dias_para_vencer`, maior queda de MTBF e maior
excesso de CPK primeiro (ORDER BY na seção de como rodar o SQL). No
snapshot do seed são 22 alertas: 9 preventivas vencidas, 3 preventivas
próximas, 2 de MTBF em queda (EMP-603, -91,76%, e CM-008, -76,50%) e 8
de CPK acima da meta (o maior excesso é o CRT-103, +92,17% sobre a meta
do contêiner).

**Comparativo de período e meta**
(`vw_comparativo_periodo_segmento` e `vw_comparativo_periodo_geral`):
período atual (últimos 30 dias) contra o período anterior (30 dias
antes), variação em **pontos percentuais (p.p.)**, e realizado atual
contra a meta do segmento. Semáforo contra a meta: **verde** realizado
na meta ou acima; **amarelo** a menos de 2 p.p. abaixo da meta;
**vermelho** 2 p.p. ou mais abaixo; **sem_dados** sem base no período.
Na frota inteira não há meta única (a meta é por segmento), então o
semáforo geral lê a variação: verde sem queda, amarelo com queda menor
que 2 p.p., vermelho com queda de 2 p.p. ou mais. No snapshot do seed,
a frota cai nos dois indicadores (disponibilidade -1,52 p.p., amarelo;
PMC -8,06 p.p., vermelho), e o detalhe por segmento está na aba
[Por segmento e tipo de ativo](https://railodsouza.github.io/gestao-manutencao-ativos-frota/#segmentos-tipos)
do dashboard.

## Python: auditoria, garantia, TCO e metas

```bash
python python/auditoria_orcamentos_tco.py   # exemplo executável
python python/preditivo_comparativo.py      # exemplo executável
python -m unittest discover -s tests -v     # suíte de testes (76 testes)
```

- `auditar_orcamentos(itens, segmento=None, tolerancia_desvio_pct=None)`:
  compara cada item com a menor cotação. Com segmento (no item ou na
  chamada), desvio percentual dentro da tolerância do segmento não alerta
  (`desvio_dentro_tolerancia_segmento`); sem segmento, a tolerância é zero
  e qualquer desvio alerta, como na regra original. Sem cotação gera
  alerta `sem_cotacao`. Valores <= 0 e códigos desconhecidos levantam
  `ValueError`.
- `verificar_garantia(...)`: garantia clássica em km.
  `verificar_garantia_uso(..., unidade_uso="horas"|"ciclos"|"km")`: mesma
  regra em qualquer unidade - dentro somente se dentro do prazo em meses
  **e** do limite de uso, limites inclusivos.
- `calcular_tco(ComponentesTCO(...), km_rodado=...)`: TCO por km clássico.
  Generalizado: `calcular_tco(comp, uso_periodo=4200, segmento="refrigerado",
  tipo_ativo_codigo="unidade_refrigeracao")` devolve R$/hora, com a unidade
  vinda do tipo, depois do segmento, depois "km". Componentes incluem
  depreciação, manutenção, pneus, combustível/energia, seguros e impostos
  e outros.
- `avaliar_metas_segmento(segmento, disponibilidade_pct, pmc_pct)`:
  compara o realizado com as metas do segmento.
- `SEGMENTOS` / `TIPOS_ATIVO`: catálogos espelhando as tabelas de
  referência do SQL, incluindo a meta de CPK por segmento e unidade
  (`ParametrosSegmento.meta_cpk(unidade)`; `None` em ciclos).

`python/preditivo_comparativo.py` espelha as regras do alerta preditivo
e do comparativo em funções puras, sem banco:

- `uso_medio_diario(uso_atual, uso_inicio_janela, dias_janela,
  unidade_uso)`: estimativa da janela, com teto de 24 h/dia em horas e
  `None` sem avanço de contador.
- `projetar_proxima_preventiva(...)`: vencimento por uso projetado pelo
  uso médio diário contra vencimento por dias; vale o primeiro, com
  severidade e prioridade do alerta. Sem execução anterior, sem base
  de projeção.
- `avaliar_queda_mtbf(mtbf_atual, mtbf_anterior)` e
  `avaliar_cpk(cpk_medio, segmento, unidade_uso)`: variação/excesso
  percentual, alerta, severidade e prioridade nos limiares das views.
- `ordenar_alertas(alertas)`: a ordem de urgência da lista.
- `comparativo_periodo(atual_pct, anterior_pct, meta_pct=None)`,
  `semaforo_meta(...)` e `semaforo_variacao(...)`: variação em p.p. e
  semáforo contra a meta (faixa amarela de 2 p.p.) ou da variação.

Dinheiro usa `Decimal`; nenhuma função imprime ou altera as entradas.

## Dashboard (GitHub Pages)

`docs/index.html` é um dashboard estático em HTML/CSS/JS puro, sem
dependência externa ou paga, organizado em cinco abas acessíveis
(navegação por teclado, endereço próprio via hash e layout responsivo):
**Visão geral** (`#visao-geral`, cartões de KPI, comparativo geral de
período e ativos com menor disponibilidade), **Alertas preditivos**
(`#alertas-preditivos`, lista de alertas ordenada por urgência, com o
detalhe calculado de cada um), **Por segmento e tipo de ativo**
(`#segmentos-tipos`, comparativo de período e meta por segmento com
semáforo, gráficos de disponibilidade e PMC por segmento contra a meta
e confiabilidade por tipo de ativo), **Simuladores** (`#simuladores`,
simuladores interativos de TCO e de auditoria de orçamentos, com os
presets de tolerância/unidade de cada segmento) e **Metodologia**
(`#metodologia`, fórmulas, premissas e limites). Os dados ficam
embutidos em JSON gerado das views por `python/gerar_dashboard.py`.

A demonstração está publicada em
https://railodsouza.github.io/gestao-manutencao-ativos-frota/
via GitHub Pages (branch `main`, pasta `/docs`).

## Apps Script: alertas e alçadas

`apps_script/alertas_preventiva_orcamento.gs` lê a aba **Frota** de uma
planilha Google Sheets pelos cabeçalhos
`codigo, km_atual, proxima_revisao_km, tolerancia_km, ultimo_alerta`:

- revisão **vencida** e revisão **próxima** geram e-mails distintos;
- após alertar, grava a data em `ultimo_alerta` e não realerta o mesmo
  ativo por 7 dias (configurável em `CONFIG`);
- erro em uma linha é registrado e não interrompe as demais;
- `validarAlcadaOrcamento(valor)` rejeita valor <= 0, NaN ou não finito
  e classifica o orçamento nos tetos de supervisor/gerente/diretoria.

Ajuste `CONFIG.destinatario` e os tetos, e agende
`verificarAlertasPreventivas` em um acionador diário. Observação: o Apps
Script continua orientado a km (planilha de veículos); ativos em
horas/ciclos são acompanhados pelo SQL/Python.

## CI

O CI está ativo (`.github/workflows/ci.yml`, GitHub Actions) e roda em
push/PR: exemplo e testes Python com `unittest` e, com um serviço
PostgreSQL 16, aplica os SQL 01 a 03, consulta as views de KPI e confere a
validação de CNPJ e o MTBF por intervalos do ativo 2 (8.000 km).

## Limitações conhecidas

- MTBF usa os contadores de abertura das OS corretivas: com 2+ falhas na
  janela é a média dos intervalos; com 1 falha é o uso desde a falha
  (censurado). Sem telemetria, intervalos começados antes da janela não
  entram, e o contador depende do lançamento correto na abertura da OS.
  MTBF de unidades diferentes (km x horas x ciclos) não é comparável.
- Disponibilidade usa a jornada do segmento como base, sem calendário
  operacional fino (feriados, escala) nem prorrateio de OS começada antes
  da janela.
- TCO de manutenção da view estima o uso da janela a partir das OS, sem
  telemetria nem custos fora de orçamento aprovado (combustível, pneus e
  depreciação entram pelo motor Python, não pela view).
- `fornecedor_homologado` é texto livre; um cadastro mestre de
  fornecedores com CNPJ único é o próximo passo natural.
- CNPJ é validado quanto a formato e dígitos verificadores. Isso não
  comprova existência nem situação cadastral na Receita.
- Pneu em estoque continua vinculado a um ativo; um estoque central
  pediria FK anulável ou tabela de movimentação de pneus.
- Os parâmetros por segmento (metas, tolerâncias, jornadas) são pontos de
  partida de portfólio, não benchmarks de mercado; calibre com o histórico
  da operação antes de usar como meta contratual.
- A projeção preditiva usa o uso médio diário estimado das OS, sem
  telemetria: mudança de rota, sazonalidade ou ativo parado distorcem a
  data projetada, e plano sem execução anterior não projeta. O alerta de
  MTBF em queda exige intervalo entre falhas nos dois períodos; com
  poucas falhas, uma única quebra move o indicador.
- No comparativo, o PMC por segmento em 30 dias tem poucas preventivas
  planejadas por janela (no seed, de 1 a 9 por segmento); a variação em
  p.p. oscila com uma ou duas execuções. A view e o dashboard mostram a
  quantidade de planejadas ao lado do percentual.
- O dashboard mostra um snapshot do seed fictício, não dados ao vivo;
  regere com `python/gerar_dashboard.py` após reaplicar o SQL.

## Estudo de caso

**Problema.** Em operação de frota pesada, manutenção corretiva sem registro
estruturado vira custo invisível: orçamento aprovado acima da menor cotação,
preventiva vencida sem alerta e pneu sem custo por km conhecido. Na minha
experiência como supervisor de torre de controle multirregional (cerca de
120 veículos, 14 bases, 35.000 m³/mês) e com auditoria de fretes, o padrão
se repete: o que não é medido com regra explícita não é auditável. E a
operação real não é só cavalo e carreta em km: tem empilhadeira e
frigorífico contando horas, implemento contando ciclos, e segmentos com
exigências muito diferentes, da carga perigosa ao last mile.

**Decisão.** Modelar o domínio em PostgreSQL com regras no banco, não na
planilha: tabelas de referência de segmento e tipo de ativo com metas,
tolerâncias e jornada próprias; unidade de uso genérica (km, horas,
ciclos) em planos, OS, execuções, garantia e pneus; cotações normalizadas
com auditoria contra a menor cotação e tolerância por segmento; KPIs em
views por ativo, segmento e tipo. Python audita cotações, garantia e TCO
na unidade de cada ativo; Apps Script alerta preventiva e aplica alçadas;
um dashboard estático publica o resultado.

**Resultado.** Um recorte executável e testado dessas regras: schema, seed
reprodutível de cerca de 90 dias com 34 ativos de 12 segmentos e 9 tipos,
views e 76 testes Python rodando no CI com PostgreSQL real. Sobre a
mesma base, o alerta preditivo e o comparativo de período e meta
transformam o KPI em decisão: no snapshot do seed são 22 alertas
ordenados por urgência e uma frota em queda nos dois indicadores do
comparativo geral, tudo calculado dos dados fictícios do seed, sem
número inventado. No snapshot do
seed, a disponibilidade média é de 95,58% e o PMC geral de 77,78%, e a
auditoria aponta 21 orçamentos com desvio fora da tolerância do segmento.
Os dados são fictícios e servem para demonstrar o cálculo, não são
resultados de uma operação real. O painel no topo e o dashboard mostram a
saída real das views sobre esse seed.

## Licença

MIT. Veja o arquivo [LICENSE](LICENSE).
