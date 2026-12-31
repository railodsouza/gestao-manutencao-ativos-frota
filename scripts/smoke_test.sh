#!/usr/bin/env bash
# Smoke test local: aplica schema, seed e views em um banco PostgreSQL
# vazio e consulta todas as views de KPI.
#
# Conexao pelas variaveis padrao do libpq, por exemplo:
#   PGHOST=localhost PGUSER=sigma PGPASSWORD=sigma PGDATABASE=sigma_frota \
#     bash scripts/smoke_test.sh
set -euo pipefail

cd "$(dirname "$0")/.."

psql -v ON_ERROR_STOP=1 -f sql/01_schema_manutencao_ddl.sql
psql -v ON_ERROR_STOP=1 -f sql/02_seed_operacao_frota.sql
psql -v ON_ERROR_STOP=1 -f sql/03_views_kpi_confiabilidade.sql

psql -v ON_ERROR_STOP=1 -c "SELECT * FROM manutencao.vw_disponibilidade_ativo ORDER BY codigo_ativo;"
psql -v ON_ERROR_STOP=1 -c "SELECT * FROM manutencao.vw_confiabilidade_ativo ORDER BY codigo_ativo;"
psql -v ON_ERROR_STOP=1 -c "SELECT * FROM manutencao.vw_pmc ORDER BY codigo_ativo;"
psql -v ON_ERROR_STOP=1 -c "SELECT * FROM manutencao.vw_auditoria_orcamentos ORDER BY id_orcamento;"
psql -v ON_ERROR_STOP=1 -c "SELECT * FROM manutencao.vw_cpk_pneus ORDER BY numero_fogo;"
psql -v ON_ERROR_STOP=1 -c "SELECT * FROM manutencao.vw_confiabilidade_segmento ORDER BY codigo_segmento;"
psql -v ON_ERROR_STOP=1 -c "SELECT * FROM manutencao.vw_confiabilidade_tipo_ativo ORDER BY codigo_tipo;"
psql -v ON_ERROR_STOP=1 -c "SELECT * FROM manutencao.vw_pmc_segmento ORDER BY codigo_segmento;"
psql -v ON_ERROR_STOP=1 -c "SELECT * FROM manutencao.vw_tco_manutencao_ativo ORDER BY codigo_ativo;"

psql -v ON_ERROR_STOP=1 -c "SELECT * FROM manutencao.vw_uso_medio_diario_ativo ORDER BY codigo_ativo;"
psql -v ON_ERROR_STOP=1 -c "SELECT * FROM manutencao.vw_proxima_preventiva_ativo ORDER BY codigo_ativo, id_plano;"
psql -v ON_ERROR_STOP=1 -c "SELECT * FROM manutencao.vw_mtbf_periodos_ativo ORDER BY codigo_ativo;"
psql -v ON_ERROR_STOP=1 -c "SELECT * FROM manutencao.vw_cpk_ativo ORDER BY codigo_ativo;"
psql -v ON_ERROR_STOP=1 -c "SELECT * FROM manutencao.vw_alertas_preditivos ORDER BY prioridade, dias_para_vencer NULLS LAST, variacao_mtbf_pct NULLS LAST, excesso_cpk_pct DESC NULLS LAST, codigo_ativo;"
psql -v ON_ERROR_STOP=1 -c "SELECT * FROM manutencao.vw_comparativo_periodo_segmento ORDER BY segmento;"
psql -v ON_ERROR_STOP=1 -c "SELECT * FROM manutencao.vw_comparativo_periodo_geral;"

psql -v ON_ERROR_STOP=1 -c "SELECT manutencao.valida_cnpj('11.111.111/0001-91') AS cnpj_valido, manutencao.valida_cnpj('11.111.111/1111-11') AS cnpj_repetido;"

echo "Smoke test OK."
