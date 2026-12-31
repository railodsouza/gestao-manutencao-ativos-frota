-- =====================================================================
-- SIGMA-FROTA | GESTAO DE MANUTENCAO DE ATIVOS DE FROTA
-- 03 - Views analiticas de KPI generalizadas (PostgreSQL 13+)
--
-- Formulas (as mesmas documentadas no README), agora por segmento,
-- tipo de ativo e unidade de uso (km, horas ou ciclos):
-- - Disponibilidade: janela movel de 30 dias; a base de horas e a
--   jornada do segmento (horas_operacao_dia x 30; 720h nos segmentos
--   de operacao continua, menos no last mile/mudancas). Downtime =
--   horas_parado_oficina de OS abertas na janela e nao canceladas.
--   Resultado limitado a [0, 100] e comparado a meta do segmento.
-- - MTBF: na unidade principal do ativo (mtbf_uso + unidade_uso).
--   Com 2+ falhas corretivas concluidas na janela, e a media dos
--   intervalos de uso entre falhas consecutivas (metodo
--   'intervalos_entre_falhas'). Com 1 falha, cai para o uso desde a
--   falha ('desde_unica_falha', limite inferior censurado). NULL sem
--   falha. mtbf_km e o espelho legado, preenchido so para ativo em km.
-- - MTTR_h: media de horas_parado_oficina das corretivas concluidas.
-- - PMC: execucoes conformes / planejadas vencidas. Conforme =
--   executada dentro da tolerancia de uso (na unidade do plano) E de
--   dias. Por ativo, por segmento, por tipo e geral.
-- - Auditoria: saving = (menor cotacao - aprovado) * quantidade;
--   desvio percentual comparado a tolerancia do segmento.
-- - CPK: custo total do pneu / uso acumulado, na unidade do pneu
--   (km em veiculo, horas em empilhadeira). NULL com uso = 0.
-- - TCO de manutencao (90 dias): custo aprovado de OS nao canceladas
--   da janela dividido pelo uso rodado estimado na janela
--   (uso_atual - menor uso de abertura de OS da janela). E uma
--   aproximacao sem telemetria; NULL quando nao da para estimar.
-- =====================================================================

-- ---------------------------------------------------------------------
-- 1. Disponibilidade mecanica por ativo (janela de 30 dias), com a
--    base de horas e a meta do segmento do ativo.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW manutencao.vw_disponibilidade_ativo AS
SELECT
    a.id_ativo,
    a.codigo_ativo,
    a.placa,
    a.tipo_ativo,
    (now() - INTERVAL '30 days') AS janela_inicio,
    now()                        AS janela_fim,
    ROUND(s.horas_operacao_dia * 30, 2) AS horas_base_janela,
    COUNT(os.id_os)              AS total_ordens_servico,
    COALESCE(SUM(os.horas_parado_oficina), 0) AS total_horas_parado,
    LEAST(100.00, GREATEST(0.00,
        ROUND((s.horas_operacao_dia * 30
               - COALESCE(SUM(os.horas_parado_oficina), 0))
              / (s.horas_operacao_dia * 30) * 100, 2)
    )) AS percentual_disponibilidade,
    a.segmento_codigo,
    s.nome AS segmento,
    a.tipo_ativo_codigo,
    a.unidade_uso_principal,
    s.meta_disponibilidade_pct,
    LEAST(100.00, GREATEST(0.00,
        ROUND((s.horas_operacao_dia * 30
               - COALESCE(SUM(os.horas_parado_oficina), 0))
              / (s.horas_operacao_dia * 30) * 100, 2)
    )) >= s.meta_disponibilidade_pct AS atingiu_meta_disponibilidade
FROM manutencao.ativo_frota a
JOIN manutencao.segmento_transporte s
  ON s.codigo_segmento = a.segmento_codigo
LEFT JOIN manutencao.ordem_servico os
       ON os.id_ativo = a.id_ativo
      AND os.status_os <> 'cancelada'
      AND os.data_abertura >= now() - INTERVAL '30 days'
      AND os.data_abertura <= now()
GROUP BY a.id_ativo, a.codigo_ativo, a.placa, a.tipo_ativo,
         a.segmento_codigo, s.nome, a.tipo_ativo_codigo,
         a.unidade_uso_principal, s.horas_operacao_dia,
         s.meta_disponibilidade_pct;

-- ---------------------------------------------------------------------
-- 2. Confiabilidade por ativo: MTBF na unidade do ativo (km, horas
--    ou ciclos) e MTTR em horas, janela de 30 dias. Somente
--    corretivas concluidas contam como falha.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW manutencao.vw_confiabilidade_ativo AS
WITH falhas AS (
    SELECT
        os.id_ativo,
        os.uso_abertura,
        os.horas_parado_oficina,
        LAG(os.uso_abertura) OVER (
            PARTITION BY os.id_ativo
            ORDER BY os.uso_abertura, os.data_abertura, os.id_os
        ) AS uso_falha_anterior
    FROM manutencao.ordem_servico os
    JOIN manutencao.ativo_frota a ON a.id_ativo = os.id_ativo
    WHERE os.tipo_manutencao IN ('corretiva_interna', 'corretiva_externa')
      AND os.status_os = 'concluida'
      AND os.unidade_uso = a.unidade_uso_principal
      AND os.data_abertura >= now() - INTERVAL '30 days'
      AND os.data_abertura <= now()
),
resumo AS (
    SELECT
        id_ativo,
        COUNT(*)                                        AS falhas,
        AVG(horas_parado_oficina)                       AS mttr_horas,
        AVG(uso_abertura - uso_falha_anterior)
            FILTER (WHERE uso_falha_anterior IS NOT NULL
                      AND uso_abertura > uso_falha_anterior)
                                                        AS mtbf_intervalos,
        COUNT(*) FILTER (WHERE uso_falha_anterior IS NOT NULL
                           AND uso_abertura > uso_falha_anterior)
                                                        AS intervalos_medidos,
        MAX(uso_abertura)                               AS uso_ultima_falha
    FROM falhas
    GROUP BY id_ativo
),
calc AS (
    SELECT
        a.*,
        r.falhas, r.mttr_horas, r.intervalos_medidos,
        CASE
            WHEN r.intervalos_medidos > 0
                THEN ROUND(r.mtbf_intervalos, 2)
            WHEN r.falhas = 1
                 AND manutencao.uso_atual(a) - r.uso_ultima_falha > 0
                THEN ROUND(manutencao.uso_atual(a) - r.uso_ultima_falha, 2)
            ELSE NULL
        END AS mtbf_uso,
        CASE
            WHEN r.intervalos_medidos > 0 THEN 'intervalos_entre_falhas'
            WHEN r.falhas = 1
                 AND manutencao.uso_atual(a) - r.uso_ultima_falha > 0
                THEN 'desde_unica_falha'
            ELSE NULL
        END AS mtbf_metodo
    FROM manutencao.ativo_frota a
    LEFT JOIN resumo r ON r.id_ativo = a.id_ativo
)
SELECT
    id_ativo,
    codigo_ativo,
    placa,
    (now() - INTERVAL '30 days') AS janela_inicio,
    now()                        AS janela_fim,
    COALESCE(falhas, 0)          AS falhas_corretivas_concluidas,
    COALESCE(intervalos_medidos, 0) AS intervalos_entre_falhas,
    -- Espelho legado em km: so faz sentido para ativo medido em km.
    CASE WHEN unidade_uso_principal = 'km' THEN mtbf_uso END AS mtbf_km,
    mtbf_metodo,
    CASE
        WHEN falhas IS NULL THEN NULL
        ELSE ROUND(mttr_horas, 2)
    END AS mttr_horas,
    segmento_codigo,
    tipo_ativo_codigo,
    unidade_uso_principal AS unidade_uso,
    mtbf_uso
FROM calc;

-- ---------------------------------------------------------------------
-- 3. PMC por ativo e geral (linha GERAL com id_ativo NULL), com
--    segmento/tipo do ativo e a meta de PMC do segmento.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW manutencao.vw_pmc AS
WITH base AS (
    SELECT
        e.id_ativo,
        (e.status = 'executada'
         AND e.data_executada <= e.data_planejada + p.tolerancia_dias
         AND e.uso_executado  <= e.uso_planejado  + p.tolerancia_uso) AS conforme
    FROM manutencao.execucao_preventiva e
    JOIN manutencao.plano_preventivo p ON p.id_plano = e.id_plano
    WHERE e.status <> 'cancelada'
      AND e.data_planejada <= CURRENT_DATE
)
SELECT
    a.id_ativo,
    a.codigo_ativo,
    COUNT(b.id_ativo)                                  AS planejadas_vencidas,
    COUNT(*) FILTER (WHERE b.conforme)                 AS executadas_no_prazo,
    CASE WHEN COUNT(b.id_ativo) = 0 THEN NULL
         ELSE ROUND(COUNT(*) FILTER (WHERE b.conforme)::NUMERIC
                    / COUNT(b.id_ativo) * 100, 2)
    END AS pmc_percentual,
    a.segmento_codigo,
    a.tipo_ativo_codigo,
    s.meta_pmc_pct,
    CASE WHEN COUNT(b.id_ativo) = 0 THEN NULL
         ELSE ROUND(COUNT(*) FILTER (WHERE b.conforme)::NUMERIC
                    / COUNT(b.id_ativo) * 100, 2) >= s.meta_pmc_pct
    END AS atingiu_meta_pmc
FROM manutencao.ativo_frota a
JOIN manutencao.segmento_transporte s
  ON s.codigo_segmento = a.segmento_codigo
LEFT JOIN base b ON b.id_ativo = a.id_ativo
GROUP BY a.id_ativo, a.codigo_ativo, a.segmento_codigo,
         a.tipo_ativo_codigo, s.meta_pmc_pct

UNION ALL

SELECT
    NULL,
    'GERAL',
    COUNT(*),
    COUNT(*) FILTER (WHERE conforme),
    CASE WHEN COUNT(*) = 0 THEN NULL
         ELSE ROUND(COUNT(*) FILTER (WHERE conforme)::NUMERIC / COUNT(*) * 100, 2)
    END,
    NULL,
    NULL,
    NULL,
    NULL
FROM base;

-- ---------------------------------------------------------------------
-- 3b. PMC agregado por segmento e por tipo de ativo.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW manutencao.vw_pmc_segmento AS
WITH base AS (
    SELECT
        a.segmento_codigo,
        (e.status = 'executada'
         AND e.data_executada <= e.data_planejada + p.tolerancia_dias
         AND e.uso_executado  <= e.uso_planejado  + p.tolerancia_uso) AS conforme
    FROM manutencao.execucao_preventiva e
    JOIN manutencao.plano_preventivo p ON p.id_plano = e.id_plano
    JOIN manutencao.ativo_frota a ON a.id_ativo = e.id_ativo
    WHERE e.status <> 'cancelada'
      AND e.data_planejada <= CURRENT_DATE
)
SELECT
    s.codigo_segmento,
    s.nome AS segmento,
    COUNT(b.segmento_codigo)        AS planejadas_vencidas,
    COUNT(*) FILTER (WHERE b.conforme) AS executadas_no_prazo,
    CASE WHEN COUNT(b.segmento_codigo) = 0 THEN NULL
         ELSE ROUND(COUNT(*) FILTER (WHERE b.conforme)::NUMERIC
                    / COUNT(b.segmento_codigo) * 100, 2)
    END AS pmc_percentual,
    s.meta_pmc_pct
FROM manutencao.segmento_transporte s
LEFT JOIN base b ON b.segmento_codigo = s.codigo_segmento
GROUP BY s.codigo_segmento, s.nome, s.meta_pmc_pct;

CREATE OR REPLACE VIEW manutencao.vw_pmc_tipo_ativo AS
WITH base AS (
    SELECT
        a.tipo_ativo_codigo,
        (e.status = 'executada'
         AND e.data_executada <= e.data_planejada + p.tolerancia_dias
         AND e.uso_executado  <= e.uso_planejado  + p.tolerancia_uso) AS conforme
    FROM manutencao.execucao_preventiva e
    JOIN manutencao.plano_preventivo p ON p.id_plano = e.id_plano
    JOIN manutencao.ativo_frota a ON a.id_ativo = e.id_ativo
    WHERE e.status <> 'cancelada'
      AND e.data_planejada <= CURRENT_DATE
)
SELECT
    t.codigo_tipo,
    t.nome AS tipo_ativo,
    t.unidade_uso_padrao,
    COUNT(b.tipo_ativo_codigo)      AS planejadas_vencidas,
    COUNT(*) FILTER (WHERE b.conforme) AS executadas_no_prazo,
    CASE WHEN COUNT(b.tipo_ativo_codigo) = 0 THEN NULL
         ELSE ROUND(COUNT(*) FILTER (WHERE b.conforme)::NUMERIC
                    / COUNT(b.tipo_ativo_codigo) * 100, 2)
    END AS pmc_percentual
FROM manutencao.tipo_ativo_ref t
LEFT JOIN base b ON b.tipo_ativo_codigo = t.codigo_tipo
GROUP BY t.codigo_tipo, t.nome, t.unidade_uso_padrao;

-- ---------------------------------------------------------------------
-- 4. Auditoria de orcamentos contra a MENOR cotacao valida, com o
--    desvio percentual e a tolerancia do segmento do ativo.
--    flag_desvio = aprovado acima da menor cotacao (regra estrita);
--    dentro_tolerancia_segmento = desvio percentual aceitavel para
--    o segmento (ex.: 1% em carga perigosa, 5% em mudancas/TAC).
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW manutencao.vw_auditoria_orcamentos AS
SELECT
    orc.id_orcamento,
    os.numero_os,
    a.codigo_ativo,
    orc.descricao_item,
    orc.quantidade,
    orc.fornecedor_homologado,
    cot.qtd_cotacoes,
    cot.menor_cotacao,
    cot.fornecedor_menor_cotacao,
    orc.valor_unitario_aprovado,
    orc.valor_total_aprovado,
    CASE WHEN cot.menor_cotacao IS NULL THEN NULL
         ELSE ROUND(orc.valor_unitario_aprovado - cot.menor_cotacao, 2)
    END AS desvio_unitario_reais,
    CASE WHEN cot.menor_cotacao IS NULL THEN NULL
         ELSE ROUND((cot.menor_cotacao - orc.valor_unitario_aprovado)
                    * orc.quantidade, 2)
    END AS saving_reais,
    (cot.menor_cotacao IS NOT NULL
     AND orc.valor_unitario_aprovado > cot.menor_cotacao) AS flag_desvio,
    CASE
        WHEN cot.menor_cotacao IS NULL THEN 'sem_cotacao'
        WHEN orc.valor_unitario_aprovado > cot.menor_cotacao
            THEN 'desvio_acima_menor_cotacao'
        ELSE 'conforme'
    END AS status_auditoria,
    orc.status_aprovacao,
    a.segmento_codigo,
    a.tipo_ativo_codigo,
    CASE WHEN cot.menor_cotacao IS NULL OR cot.menor_cotacao = 0 THEN NULL
         ELSE ROUND((orc.valor_unitario_aprovado - cot.menor_cotacao)
                    / cot.menor_cotacao * 100, 2)
    END AS desvio_percentual,
    s.tolerancia_desvio_orcamento_pct,
    CASE WHEN cot.menor_cotacao IS NULL THEN NULL
         ELSE (orc.valor_unitario_aprovado - cot.menor_cotacao)
              / cot.menor_cotacao * 100
              <= s.tolerancia_desvio_orcamento_pct
    END AS dentro_tolerancia_segmento,
    orc.garantia_meses,
    orc.garantia_uso,
    orc.unidade_garantia
FROM manutencao.orcamento_pecas_servicos orc
JOIN manutencao.ordem_servico os ON os.id_os = orc.id_os
JOIN manutencao.ativo_frota a    ON a.id_ativo = os.id_ativo
JOIN manutencao.segmento_transporte s
  ON s.codigo_segmento = a.segmento_codigo
LEFT JOIN LATERAL (
    SELECT
        COUNT(*)             AS qtd_cotacoes,
        MIN(c.valor_unitario) AS menor_cotacao,
        (SELECT c2.fornecedor
           FROM manutencao.cotacao c2
          WHERE c2.id_orcamento = orc.id_orcamento
          ORDER BY c2.valor_unitario ASC, c2.id_cotacao ASC
          LIMIT 1)           AS fornecedor_menor_cotacao
    FROM manutencao.cotacao c
    WHERE c.id_orcamento = orc.id_orcamento
) cot ON TRUE;

-- ---------------------------------------------------------------------
-- 5. CPK de pneus na unidade do pneu (km ou horas), com segmento e
--    tipo do ativo vinculado. cpk_reais_por_km e o espelho legado.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW manutencao.vw_cpk_pneus AS
SELECT
    p.id_pneu,
    p.numero_fogo,
    p.marca,
    p.modelo,
    p.medida,
    p.vida_atual,
    a.codigo_ativo AS ativo_vinculado,
    p.posicao_eixo,
    p.status_pneu,
    p.km_rodado_acumulado,
    (p.custo_aquisicao + p.custo_recapagens) AS custo_total,
    CASE WHEN p.km_rodado_acumulado = 0 THEN NULL
         ELSE ROUND((p.custo_aquisicao + p.custo_recapagens)
                    / p.km_rodado_acumulado, 4)
    END AS cpk_reais_por_km,
    p.sulco_inicial_mm,
    p.sulco_atual_mm,
    ROUND((p.sulco_inicial_mm - p.sulco_atual_mm) / p.sulco_inicial_mm * 100, 2)
        AS desgaste_sulco_percentual,
    a.segmento_codigo,
    a.tipo_ativo_codigo,
    p.unidade_uso,
    p.uso_acumulado,
    CASE WHEN p.uso_acumulado = 0 THEN NULL
         ELSE ROUND((p.custo_aquisicao + p.custo_recapagens)
                    / p.uso_acumulado, 4)
    END AS custo_por_unidade_uso
FROM manutencao.pneu_historico p
JOIN manutencao.ativo_frota a ON a.id_ativo = p.id_ativo_atual;

-- ---------------------------------------------------------------------
-- 6. Confiabilidade agregada por segmento e por tipo de ativo
--    (janela de 30 dias). MTBF medio e a media dos intervalos de
--    uso entre falhas de todos os ativos do grupo; como a unidade
--    pode variar dentro do grupo, a coluna unidade_uso_predominante
--    indica a unidade de referencia e o MTBF so agrega intervalos
--    medidos nessa unidade.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW manutencao.vw_confiabilidade_segmento AS
WITH falhas AS (
    SELECT
        a.segmento_codigo,
        os.unidade_uso,
        os.uso_abertura
          - LAG(os.uso_abertura) OVER (
                PARTITION BY os.id_ativo
                ORDER BY os.uso_abertura, os.data_abertura, os.id_os)
            AS intervalo_uso,
        os.horas_parado_oficina
    FROM manutencao.ordem_servico os
    JOIN manutencao.ativo_frota a ON a.id_ativo = os.id_ativo
    WHERE os.tipo_manutencao IN ('corretiva_interna', 'corretiva_externa')
      AND os.status_os = 'concluida'
      AND os.unidade_uso = a.unidade_uso_principal
      AND os.data_abertura >= now() - INTERVAL '30 days'
      AND os.data_abertura <= now()
)
SELECT
    s.codigo_segmento,
    s.nome AS segmento,
    s.unidade_uso_predominante,
    (SELECT COUNT(*) FROM manutencao.ativo_frota a
      WHERE a.segmento_codigo = s.codigo_segmento) AS total_ativos,
    COUNT(f.segmento_codigo) AS falhas_corretivas_concluidas,
    ROUND(AVG(f.intervalo_uso) FILTER (
        WHERE f.intervalo_uso > 0
          AND f.unidade_uso = s.unidade_uso_predominante), 2)
        AS mtbf_medio_uso,
    ROUND(AVG(f.horas_parado_oficina), 2) AS mttr_medio_horas,
    (SELECT ROUND(AVG(d.percentual_disponibilidade), 2)
       FROM manutencao.vw_disponibilidade_ativo d
      WHERE d.segmento_codigo = s.codigo_segmento)
        AS disponibilidade_media_pct,
    s.meta_disponibilidade_pct,
    (SELECT p.pmc_percentual FROM manutencao.vw_pmc_segmento p
      WHERE p.codigo_segmento = s.codigo_segmento) AS pmc_percentual,
    s.meta_pmc_pct
FROM manutencao.segmento_transporte s
LEFT JOIN falhas f ON f.segmento_codigo = s.codigo_segmento
GROUP BY s.codigo_segmento, s.nome, s.unidade_uso_predominante,
         s.meta_disponibilidade_pct, s.meta_pmc_pct;

CREATE OR REPLACE VIEW manutencao.vw_confiabilidade_tipo_ativo AS
WITH falhas AS (
    SELECT
        a.tipo_ativo_codigo,
        os.unidade_uso,
        os.uso_abertura
          - LAG(os.uso_abertura) OVER (
                PARTITION BY os.id_ativo
                ORDER BY os.uso_abertura, os.data_abertura, os.id_os)
            AS intervalo_uso,
        os.horas_parado_oficina
    FROM manutencao.ordem_servico os
    JOIN manutencao.ativo_frota a ON a.id_ativo = os.id_ativo
    WHERE os.tipo_manutencao IN ('corretiva_interna', 'corretiva_externa')
      AND os.status_os = 'concluida'
      AND os.unidade_uso = a.unidade_uso_principal
      AND os.data_abertura >= now() - INTERVAL '30 days'
      AND os.data_abertura <= now()
)
SELECT
    t.codigo_tipo,
    t.nome AS tipo_ativo,
    t.unidade_uso_padrao AS unidade_uso,
    (SELECT COUNT(*) FROM manutencao.ativo_frota a
      WHERE a.tipo_ativo_codigo = t.codigo_tipo) AS total_ativos,
    COUNT(f.tipo_ativo_codigo) AS falhas_corretivas_concluidas,
    ROUND(AVG(f.intervalo_uso) FILTER (
        WHERE f.intervalo_uso > 0
          AND f.unidade_uso = t.unidade_uso_padrao), 2)
        AS mtbf_medio_uso,
    ROUND(AVG(f.horas_parado_oficina), 2) AS mttr_medio_horas,
    (SELECT ROUND(AVG(d.percentual_disponibilidade), 2)
       FROM manutencao.vw_disponibilidade_ativo d
      WHERE d.tipo_ativo_codigo = t.codigo_tipo)
        AS disponibilidade_media_pct,
    (SELECT p.pmc_percentual FROM manutencao.vw_pmc_tipo_ativo p
      WHERE p.codigo_tipo = t.codigo_tipo) AS pmc_percentual
FROM manutencao.tipo_ativo_ref t
LEFT JOIN falhas f ON f.tipo_ativo_codigo = t.codigo_tipo
GROUP BY t.codigo_tipo, t.nome, t.unidade_uso_padrao;

-- ---------------------------------------------------------------------
-- 7. TCO de manutencao por ativo (janela de 90 dias): custo aprovado
--    em OS nao canceladas e custo por unidade de uso estimada.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW manutencao.vw_tco_manutencao_ativo AS
WITH janela AS (
    SELECT
        os.id_ativo,
        COUNT(DISTINCT os.id_os) AS total_os_90d,
        MIN(os.uso_abertura) FILTER (
            WHERE os.unidade_uso = a.unidade_uso_principal)
            AS uso_inicio_janela,
        COALESCE(SUM(orc.valor_total_aprovado)
                 FILTER (WHERE orc.status_aprovacao = 'aprovado'), 0)
            AS custo_manutencao_90d
    FROM manutencao.ordem_servico os
    JOIN manutencao.ativo_frota a ON a.id_ativo = os.id_ativo
    LEFT JOIN manutencao.orcamento_pecas_servicos orc
           ON orc.id_os = os.id_os
    WHERE os.status_os <> 'cancelada'
      AND os.data_abertura >= now() - INTERVAL '90 days'
      AND os.data_abertura <= now()
    GROUP BY os.id_ativo
)
SELECT
    a.id_ativo,
    a.codigo_ativo,
    a.segmento_codigo,
    a.tipo_ativo_codigo,
    a.unidade_uso_principal AS unidade_uso,
    COALESCE(j.total_os_90d, 0) AS total_os_90d,
    COALESCE(j.custo_manutencao_90d, 0) AS custo_manutencao_90d,
    CASE WHEN j.uso_inicio_janela IS NULL THEN NULL
         ELSE ROUND(manutencao.uso_atual(a) - j.uso_inicio_janela, 2)
    END AS uso_rodado_estimado_90d,
    CASE WHEN j.uso_inicio_janela IS NULL
              OR manutencao.uso_atual(a) - j.uso_inicio_janela <= 0
         THEN NULL
         ELSE ROUND(COALESCE(j.custo_manutencao_90d, 0)
                    / (manutencao.uso_atual(a) - j.uso_inicio_janela), 4)
    END AS custo_manutencao_por_unidade_uso
FROM manutencao.ativo_frota a
LEFT JOIN janela j ON j.id_ativo = a.id_ativo;

-- ---------------------------------------------------------------------
-- 8. Uso medio diario por ativo (base da projecao preditiva):
--    (uso atual - menor uso de abertura de OS nao cancelada dos
--    ultimos 90 dias, na unidade principal) / dias decorridos desde
--    essa OS (minimo 1 dia). Sem telemetria, e uma estimativa a
--    partir das OS; para ativo em horas o resultado e limitado a
--    24 h/dia (o horimetro nao anda mais que o relogio). NULL sem OS
--    na janela ou sem avanco de contador.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW manutencao.vw_uso_medio_diario_ativo AS
WITH base AS (
    SELECT
        os.id_ativo,
        MIN(os.uso_abertura)  AS uso_inicio,
        MIN(os.data_abertura) AS data_inicio,
        COUNT(*)              AS ordens_na_janela
    FROM manutencao.ordem_servico os
    JOIN manutencao.ativo_frota a ON a.id_ativo = os.id_ativo
    WHERE os.status_os <> 'cancelada'
      AND os.unidade_uso = a.unidade_uso_principal
      AND os.data_abertura >= now() - INTERVAL '90 days'
      AND os.data_abertura <= now()
    GROUP BY os.id_ativo
)
SELECT
    a.id_ativo,
    a.codigo_ativo,
    a.segmento_codigo,
    a.tipo_ativo_codigo,
    a.unidade_uso_principal AS unidade_uso,
    manutencao.uso_atual(a) AS uso_atual,
    COALESCE(b.ordens_na_janela, 0) AS ordens_na_janela,
    CASE
        WHEN b.id_ativo IS NULL
             OR manutencao.uso_atual(a) - b.uso_inicio <= 0 THEN NULL
        WHEN a.unidade_uso_principal = 'horas' THEN LEAST(24.00, ROUND(
            (manutencao.uso_atual(a) - b.uso_inicio)
            / GREATEST(EXTRACT(EPOCH FROM now() - b.data_inicio) / 86400, 1), 2))
        ELSE ROUND(
            (manutencao.uso_atual(a) - b.uso_inicio)
            / GREATEST(EXTRACT(EPOCH FROM now() - b.data_inicio) / 86400, 1), 2)
    END AS uso_medio_diario
FROM manutencao.ativo_frota a
LEFT JOIN base b ON b.id_ativo = a.id_ativo;

-- ---------------------------------------------------------------------
-- 9. Proxima preventiva projetada por ativo e plano aplicavel.
--    Base: ultima execucao executada do plano. Vencimento por uso =
--    uso_executado + intervalo_uso, projetado em data pelo uso medio
--    diario (so quando a unidade do plano e a unidade principal do
--    ativo); vencimento por dias = data_executada + intervalo_dias.
--    Vale o primeiro que vencer (criterio_vencimento). Plano sem
--    execucao anterior aparece com datas NULL (sem base de projecao).
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW manutencao.vw_proxima_preventiva_ativo AS
WITH ultima AS (
    SELECT DISTINCT ON (e.id_ativo, e.id_plano)
        e.id_ativo, e.id_plano, e.data_executada, e.uso_executado
    FROM manutencao.execucao_preventiva e
    WHERE e.status = 'executada'
    ORDER BY e.id_ativo, e.id_plano, e.data_executada DESC,
             e.uso_executado DESC
),
calc AS (
    SELECT
        a.id_ativo, a.codigo_ativo, a.segmento_codigo,
        a.tipo_ativo_codigo, p.id_plano, p.nome_revisao,
        p.unidade_uso AS unidade_plano,
        u.data_executada AS ultima_execucao_data,
        u.uso_executado  AS ultima_execucao_uso,
        CASE WHEN u.id_ativo IS NULL THEN NULL
             ELSE u.uso_executado + p.intervalo_uso END AS uso_vencimento,
        CASE WHEN u.id_ativo IS NULL OR p.intervalo_dias IS NULL THEN NULL
             ELSE u.data_executada + p.intervalo_dias END
            AS data_vencimento_dias,
        CASE WHEN u.id_ativo IS NULL
                  OR p.unidade_uso <> a.unidade_uso_principal
                  OR m.uso_medio_diario IS NULL OR m.uso_medio_diario <= 0
             THEN NULL
             ELSE CURRENT_DATE + CEIL(
                    (u.uso_executado + p.intervalo_uso
                     - manutencao.uso_atual(a)) / m.uso_medio_diario)::INT
        END AS data_projetada_uso,
        m.uso_medio_diario,
        a.unidade_uso_principal
    FROM manutencao.ativo_frota a
    JOIN manutencao.plano_preventivo p
      ON p.tipo_ativo_codigo = a.tipo_ativo_codigo
     AND (p.segmento_codigo IS NULL OR p.segmento_codigo = a.segmento_codigo)
    LEFT JOIN ultima u ON u.id_ativo = a.id_ativo AND u.id_plano = p.id_plano
    LEFT JOIN manutencao.vw_uso_medio_diario_ativo m ON m.id_ativo = a.id_ativo
)
SELECT
    id_ativo, codigo_ativo, segmento_codigo, tipo_ativo_codigo,
    id_plano, nome_revisao, unidade_plano,
    ultima_execucao_data, ultima_execucao_uso, uso_vencimento,
    data_vencimento_dias, data_projetada_uso,
    LEAST(data_vencimento_dias, data_projetada_uso) AS data_vencimento,
    CASE WHEN LEAST(data_vencimento_dias, data_projetada_uso) IS NULL THEN NULL
         ELSE LEAST(data_vencimento_dias, data_projetada_uso) - CURRENT_DATE
    END AS dias_para_vencer,
    CASE
        WHEN data_vencimento_dias IS NULL AND data_projetada_uso IS NULL
            THEN 'sem_base_projecao'
        WHEN data_projetada_uso IS NOT NULL
             AND (data_vencimento_dias IS NULL
                  OR data_projetada_uso <= data_vencimento_dias)
            THEN 'uso'
        ELSE 'dias'
    END AS criterio_vencimento,
    uso_medio_diario,
    unidade_uso_principal
FROM calc;

-- ---------------------------------------------------------------------
-- 10. MTBF por periodo (ultimos 30 dias x 30 dias anteriores), pelo
--     mesmo metodo de intervalos entre falhas da view 2, restrito a
--     cada janela. variacao_mtbf_pct negativa = MTBF em queda.
--     Sem intervalo medido em um dos periodos, o MTBF dele e NULL e
--     nao ha comparacao (ativo nao entra no alerta de queda).
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW manutencao.vw_mtbf_periodos_ativo AS
WITH falhas AS (
    SELECT
        os.id_ativo,
        CASE WHEN os.data_abertura >= now() - INTERVAL '30 days'
             THEN 'atual' ELSE 'anterior' END AS periodo,
        os.uso_abertura - LAG(os.uso_abertura) OVER (
            PARTITION BY os.id_ativo,
                CASE WHEN os.data_abertura >= now() - INTERVAL '30 days'
                     THEN 1 ELSE 0 END
            ORDER BY os.uso_abertura, os.data_abertura, os.id_os)
            AS intervalo_uso
    FROM manutencao.ordem_servico os
    JOIN manutencao.ativo_frota a ON a.id_ativo = os.id_ativo
    WHERE os.tipo_manutencao IN ('corretiva_interna', 'corretiva_externa')
      AND os.status_os = 'concluida'
      AND os.unidade_uso = a.unidade_uso_principal
      AND os.data_abertura >= now() - INTERVAL '60 days'
      AND os.data_abertura <= now()
),
resumo AS (
    SELECT
        id_ativo,
        COUNT(*) FILTER (WHERE periodo = 'atual')    AS falhas_atual,
        COUNT(*) FILTER (WHERE periodo = 'anterior') AS falhas_anterior,
        COUNT(intervalo_uso) FILTER (
            WHERE periodo = 'atual' AND intervalo_uso > 0)
            AS intervalos_atual,
        COUNT(intervalo_uso) FILTER (
            WHERE periodo = 'anterior' AND intervalo_uso > 0)
            AS intervalos_anterior,
        ROUND(AVG(intervalo_uso) FILTER (
            WHERE periodo = 'atual' AND intervalo_uso > 0), 2)
            AS mtbf_atual,
        ROUND(AVG(intervalo_uso) FILTER (
            WHERE periodo = 'anterior' AND intervalo_uso > 0), 2)
            AS mtbf_anterior
    FROM falhas
    GROUP BY id_ativo
)
SELECT
    a.id_ativo, a.codigo_ativo, a.segmento_codigo, a.tipo_ativo_codigo,
    a.unidade_uso_principal AS unidade_uso,
    COALESCE(r.falhas_atual, 0)       AS falhas_periodo_atual,
    COALESCE(r.falhas_anterior, 0)    AS falhas_periodo_anterior,
    COALESCE(r.intervalos_atual, 0)   AS intervalos_periodo_atual,
    COALESCE(r.intervalos_anterior, 0) AS intervalos_periodo_anterior,
    r.mtbf_atual,
    r.mtbf_anterior,
    CASE WHEN r.mtbf_atual IS NULL OR r.mtbf_anterior IS NULL
              OR r.mtbf_anterior = 0 THEN NULL
         ELSE ROUND((r.mtbf_atual - r.mtbf_anterior)
                    / r.mtbf_anterior * 100, 2)
    END AS variacao_mtbf_pct
FROM manutencao.ativo_frota a
LEFT JOIN resumo r ON r.id_ativo = a.id_ativo;

-- ---------------------------------------------------------------------
-- 11. CPK medio do ativo (pneus em uso, na unidade principal do
--     ativo) contra a meta de CPK do segmento para essa unidade
--     (meta_cpk_reais_por_km ou meta_cpk_reais_por_hora). Ativo sem
--     pneu em uso na unidade (gerador, refrigeracao, implemento) ou
--     em ciclos fica com CPK/meta NULL e nao gera alerta.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW manutencao.vw_cpk_ativo AS
WITH cpk AS (
    SELECT
        p.id_ativo_atual AS id_ativo,
        COUNT(*) AS pneus_em_uso,
        ROUND(AVG((p.custo_aquisicao + p.custo_recapagens)
                  / p.uso_acumulado), 4) AS cpk_medio
    FROM manutencao.pneu_historico p
    JOIN manutencao.ativo_frota a ON a.id_ativo = p.id_ativo_atual
    WHERE p.status_pneu = 'em_uso'
      AND p.uso_acumulado > 0
      AND p.unidade_uso = a.unidade_uso_principal
    GROUP BY p.id_ativo_atual
)
SELECT
    a.id_ativo, a.codigo_ativo, a.segmento_codigo, a.tipo_ativo_codigo,
    a.unidade_uso_principal AS unidade_uso,
    COALESCE(c.pneus_em_uso, 0) AS pneus_em_uso,
    c.cpk_medio,
    CASE a.unidade_uso_principal
        WHEN 'km'    THEN s.meta_cpk_reais_por_km
        WHEN 'horas' THEN s.meta_cpk_reais_por_hora
    END AS meta_cpk_segmento,
    CASE WHEN c.cpk_medio IS NULL
              OR a.unidade_uso_principal = 'ciclos' THEN NULL
         ELSE ROUND((c.cpk_medio
                     - CASE a.unidade_uso_principal
                           WHEN 'km' THEN s.meta_cpk_reais_por_km
                           ELSE s.meta_cpk_reais_por_hora END)
                    / CASE a.unidade_uso_principal
                          WHEN 'km' THEN s.meta_cpk_reais_por_km
                          ELSE s.meta_cpk_reais_por_hora END * 100, 2)
    END AS excesso_cpk_pct,
    (c.cpk_medio IS NOT NULL
     AND c.cpk_medio > CASE a.unidade_uso_principal
                           WHEN 'km' THEN s.meta_cpk_reais_por_km
                           WHEN 'horas' THEN s.meta_cpk_reais_por_hora
                       END) AS cpk_acima_meta
FROM manutencao.ativo_frota a
JOIN manutencao.segmento_transporte s
  ON s.codigo_segmento = a.segmento_codigo
LEFT JOIN cpk c ON c.id_ativo = a.id_ativo;

-- ---------------------------------------------------------------------
-- 12. Alertas preditivos unificados, um por ativo e tipo de alerta.
--     Regras (as mesmas do Python em python/preditivo_comparativo.py):
--     - preventiva_proxima: plano aplicavel mais urgente do ativo
--       vencendo em ate 15 dias (ou ja vencido). Severidade critica
--       se vencida, alta se vence em ate 7 dias, media entre 8 e 15.
--     - mtbf_em_queda: variacao do MTBF (30d x 30d anteriores)
--       <= -20%, com intervalo medido nos dois periodos. Alta se a
--       queda e de 50% ou mais, media entre 20% e 50%.
--     - cpk_acima_meta: CPK medio do ativo acima da meta do segmento
--       para a unidade. Alta se o excesso e de 50% ou mais.
--     prioridade ordena a lista por urgencia: 1 preventiva vencida,
--     2 preventiva em ate 7 dias, 3 alerta alto de MTBF/CPK,
--     4 preventiva entre 8 e 15 dias, 5 alerta medio de MTBF/CPK.
--     Dentro da prioridade: menor dias_para_vencer, maior queda de
--     MTBF e maior excesso de CPK primeiro (ver ORDER BY sugerido
--     no README/dashboard).
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW manutencao.vw_alertas_preditivos AS
WITH preventiva AS (
    SELECT DISTINCT ON (pp.id_ativo)
        pp.*
    FROM manutencao.vw_proxima_preventiva_ativo pp
    WHERE pp.dias_para_vencer IS NOT NULL
      AND pp.dias_para_vencer <= 15
    ORDER BY pp.id_ativo, pp.dias_para_vencer ASC, pp.id_plano ASC
)
SELECT
    'preventiva_proxima' AS tipo_alerta,
    p.id_ativo, p.codigo_ativo, p.segmento_codigo, p.tipo_ativo_codigo,
    CASE WHEN p.dias_para_vencer < 0 THEN 'critica'
         WHEN p.dias_para_vencer <= 7 THEN 'alta'
         ELSE 'media' END AS severidade,
    CASE WHEN p.dias_para_vencer < 0 THEN 1
         WHEN p.dias_para_vencer <= 7 THEN 2
         ELSE 4 END AS prioridade,
    p.nome_revisao AS plano_preventivo,
    p.data_vencimento,
    p.dias_para_vencer,
    p.criterio_vencimento,
    p.uso_medio_diario,
    p.unidade_uso_principal AS unidade_uso,
    NULL::NUMERIC AS mtbf_periodo_atual,
    NULL::NUMERIC AS mtbf_periodo_anterior,
    NULL::NUMERIC AS variacao_mtbf_pct,
    NULL::NUMERIC AS cpk_medio,
    NULL::NUMERIC AS meta_cpk_segmento,
    NULL::NUMERIC AS excesso_cpk_pct
FROM preventiva p

UNION ALL

SELECT
    'mtbf_em_queda',
    m.id_ativo, m.codigo_ativo, m.segmento_codigo, m.tipo_ativo_codigo,
    CASE WHEN m.variacao_mtbf_pct <= -50 THEN 'alta' ELSE 'media' END,
    CASE WHEN m.variacao_mtbf_pct <= -50 THEN 3 ELSE 5 END,
    NULL, NULL, NULL, NULL, NULL,
    m.unidade_uso,
    m.mtbf_atual, m.mtbf_anterior, m.variacao_mtbf_pct,
    NULL, NULL, NULL
FROM manutencao.vw_mtbf_periodos_ativo m
WHERE m.variacao_mtbf_pct <= -20

UNION ALL

SELECT
    'cpk_acima_meta',
    c.id_ativo, c.codigo_ativo, c.segmento_codigo, c.tipo_ativo_codigo,
    CASE WHEN c.excesso_cpk_pct >= 50 THEN 'alta' ELSE 'media' END,
    CASE WHEN c.excesso_cpk_pct >= 50 THEN 3 ELSE 5 END,
    NULL, NULL, NULL, NULL, NULL,
    c.unidade_uso,
    NULL, NULL, NULL,
    c.cpk_medio, c.meta_cpk_segmento, c.excesso_cpk_pct
FROM manutencao.vw_cpk_ativo c
WHERE c.cpk_acima_meta;

-- ---------------------------------------------------------------------
-- 13. Comparativo de periodo e meta por segmento: ultimos 30 dias
--     (periodo atual) contra os 30 dias anteriores, e realizado
--     atual contra a meta do segmento. Variacao em pontos
--     percentuais (p.p.). Semaforo do realizado atual contra a meta:
--     verde >= meta; amarelo a menos de 2 p.p. abaixo da meta;
--     vermelho 2 p.p. ou mais abaixo; sem_dados sem base no periodo.
--     Disponibilidade: media dos ativos do segmento, mesma formula
--     da view 1 em cada janela. PMC: execucoes com data_planejada
--     na janela (atual: ultimos 30 dias ate hoje; anterior: os 30
--     dias antes disso), mesma regra de conformidade da view 3.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW manutencao.vw_comparativo_periodo_segmento AS
WITH disp_ativo AS (
    SELECT
        a.id_ativo, a.segmento_codigo,
        LEAST(100.00, GREATEST(0.00, ROUND(
            (s.horas_operacao_dia * 30 - COALESCE(SUM(os.horas_parado_oficina)
                FILTER (WHERE os.data_abertura >= now() - INTERVAL '30 days'), 0))
            / (s.horas_operacao_dia * 30) * 100, 2))) AS disp_atual,
        LEAST(100.00, GREATEST(0.00, ROUND(
            (s.horas_operacao_dia * 30 - COALESCE(SUM(os.horas_parado_oficina)
                FILTER (WHERE os.data_abertura < now() - INTERVAL '30 days'), 0))
            / (s.horas_operacao_dia * 30) * 100, 2))) AS disp_anterior
    FROM manutencao.ativo_frota a
    JOIN manutencao.segmento_transporte s
      ON s.codigo_segmento = a.segmento_codigo
    LEFT JOIN manutencao.ordem_servico os
           ON os.id_ativo = a.id_ativo
          AND os.status_os <> 'cancelada'
          AND os.data_abertura >= now() - INTERVAL '60 days'
          AND os.data_abertura <= now()
    GROUP BY a.id_ativo, a.segmento_codigo, s.horas_operacao_dia
),
disp AS (
    SELECT segmento_codigo,
           ROUND(AVG(disp_atual), 2)    AS disponibilidade_atual_pct,
           ROUND(AVG(disp_anterior), 2) AS disponibilidade_anterior_pct
    FROM disp_ativo
    GROUP BY segmento_codigo
),
pmc_base AS (
    SELECT
        a.segmento_codigo,
        CASE WHEN e.data_planejada > CURRENT_DATE - 30
             THEN 'atual' ELSE 'anterior' END AS periodo,
        (e.status = 'executada'
         AND e.data_executada <= e.data_planejada + p.tolerancia_dias
         AND e.uso_executado  <= e.uso_planejado  + p.tolerancia_uso)
            AS conforme
    FROM manutencao.execucao_preventiva e
    JOIN manutencao.plano_preventivo p ON p.id_plano = e.id_plano
    JOIN manutencao.ativo_frota a ON a.id_ativo = e.id_ativo
    WHERE e.status <> 'cancelada'
      AND e.data_planejada <= CURRENT_DATE
      AND e.data_planejada > CURRENT_DATE - 60
),
pmc AS (
    SELECT
        segmento_codigo,
        COUNT(*) FILTER (WHERE periodo = 'atual') AS pmc_planejadas_atual,
        COUNT(*) FILTER (WHERE periodo = 'anterior')
            AS pmc_planejadas_anterior,
        CASE WHEN COUNT(*) FILTER (WHERE periodo = 'atual') = 0 THEN NULL
             ELSE ROUND(COUNT(*) FILTER (WHERE periodo = 'atual' AND conforme)
                        ::NUMERIC
                        / COUNT(*) FILTER (WHERE periodo = 'atual') * 100, 2)
        END AS pmc_atual_pct,
        CASE WHEN COUNT(*) FILTER (WHERE periodo = 'anterior') = 0 THEN NULL
             ELSE ROUND(COUNT(*) FILTER (WHERE periodo = 'anterior' AND conforme)
                        ::NUMERIC
                        / COUNT(*) FILTER (WHERE periodo = 'anterior') * 100, 2)
        END AS pmc_anterior_pct
    FROM pmc_base
    GROUP BY segmento_codigo
)
SELECT
    s.codigo_segmento,
    s.nome AS segmento,
    d.disponibilidade_atual_pct,
    d.disponibilidade_anterior_pct,
    ROUND(d.disponibilidade_atual_pct - d.disponibilidade_anterior_pct, 2)
        AS variacao_disponibilidade_pp,
    s.meta_disponibilidade_pct,
    CASE WHEN d.disponibilidade_atual_pct IS NULL THEN 'sem_dados'
         WHEN d.disponibilidade_atual_pct >= s.meta_disponibilidade_pct
             THEN 'verde'
         WHEN d.disponibilidade_atual_pct >= s.meta_disponibilidade_pct - 2
             THEN 'amarelo'
         ELSE 'vermelho' END AS semaforo_disponibilidade,
    COALESCE(p.pmc_planejadas_atual, 0)    AS pmc_planejadas_atual,
    COALESCE(p.pmc_planejadas_anterior, 0) AS pmc_planejadas_anterior,
    p.pmc_atual_pct,
    p.pmc_anterior_pct,
    CASE WHEN p.pmc_atual_pct IS NULL OR p.pmc_anterior_pct IS NULL THEN NULL
         ELSE ROUND(p.pmc_atual_pct - p.pmc_anterior_pct, 2)
    END AS variacao_pmc_pp,
    s.meta_pmc_pct,
    CASE WHEN p.pmc_atual_pct IS NULL THEN 'sem_dados'
         WHEN p.pmc_atual_pct >= s.meta_pmc_pct THEN 'verde'
         WHEN p.pmc_atual_pct >= s.meta_pmc_pct - 2 THEN 'amarelo'
         ELSE 'vermelho' END AS semaforo_pmc
FROM manutencao.segmento_transporte s
LEFT JOIN disp d ON d.segmento_codigo = s.codigo_segmento
LEFT JOIN pmc p  ON p.segmento_codigo = s.codigo_segmento;

-- ---------------------------------------------------------------------
-- 14. Comparativo geral (frota inteira), mesmas janelas e formulas
--     da view 13. Sem meta unica de frota (a meta e por segmento),
--     o semaforo geral le a VARIACAO contra o periodo anterior:
--     verde variacao >= 0 p.p.; amarelo queda menor que 2 p.p.;
--     vermelho queda de 2 p.p. ou mais; sem_dados sem base.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW manutencao.vw_comparativo_periodo_geral AS
WITH disp_ativo AS (
    SELECT
        a.id_ativo,
        LEAST(100.00, GREATEST(0.00, ROUND(
            (s.horas_operacao_dia * 30 - COALESCE(SUM(os.horas_parado_oficina)
                FILTER (WHERE os.data_abertura >= now() - INTERVAL '30 days'), 0))
            / (s.horas_operacao_dia * 30) * 100, 2))) AS disp_atual,
        LEAST(100.00, GREATEST(0.00, ROUND(
            (s.horas_operacao_dia * 30 - COALESCE(SUM(os.horas_parado_oficina)
                FILTER (WHERE os.data_abertura < now() - INTERVAL '30 days'), 0))
            / (s.horas_operacao_dia * 30) * 100, 2))) AS disp_anterior
    FROM manutencao.ativo_frota a
    JOIN manutencao.segmento_transporte s
      ON s.codigo_segmento = a.segmento_codigo
    LEFT JOIN manutencao.ordem_servico os
           ON os.id_ativo = a.id_ativo
          AND os.status_os <> 'cancelada'
          AND os.data_abertura >= now() - INTERVAL '60 days'
          AND os.data_abertura <= now()
    GROUP BY a.id_ativo, s.horas_operacao_dia
),
pmc_base AS (
    SELECT
        CASE WHEN e.data_planejada > CURRENT_DATE - 30
             THEN 'atual' ELSE 'anterior' END AS periodo,
        (e.status = 'executada'
         AND e.data_executada <= e.data_planejada + p.tolerancia_dias
         AND e.uso_executado  <= e.uso_planejado  + p.tolerancia_uso)
            AS conforme
    FROM manutencao.execucao_preventiva e
    JOIN manutencao.plano_preventivo p ON p.id_plano = e.id_plano
    WHERE e.status <> 'cancelada'
      AND e.data_planejada <= CURRENT_DATE
      AND e.data_planejada > CURRENT_DATE - 60
),
agg AS (
    SELECT
        (SELECT ROUND(AVG(disp_atual), 2) FROM disp_ativo)
            AS disponibilidade_atual_pct,
        (SELECT ROUND(AVG(disp_anterior), 2) FROM disp_ativo)
            AS disponibilidade_anterior_pct,
        (SELECT COUNT(*) FROM pmc_base WHERE periodo = 'atual')
            AS pmc_planejadas_atual,
        (SELECT COUNT(*) FROM pmc_base WHERE periodo = 'anterior')
            AS pmc_planejadas_anterior,
        (SELECT CASE WHEN COUNT(*) = 0 THEN NULL
                     ELSE ROUND(COUNT(*) FILTER (WHERE conforme)::NUMERIC
                                / COUNT(*) * 100, 2) END
           FROM pmc_base WHERE periodo = 'atual') AS pmc_atual_pct,
        (SELECT CASE WHEN COUNT(*) = 0 THEN NULL
                     ELSE ROUND(COUNT(*) FILTER (WHERE conforme)::NUMERIC
                                / COUNT(*) * 100, 2) END
           FROM pmc_base WHERE periodo = 'anterior') AS pmc_anterior_pct
)
SELECT
    disponibilidade_atual_pct,
    disponibilidade_anterior_pct,
    ROUND(disponibilidade_atual_pct - disponibilidade_anterior_pct, 2)
        AS variacao_disponibilidade_pp,
    CASE WHEN disponibilidade_atual_pct IS NULL
              OR disponibilidade_anterior_pct IS NULL THEN 'sem_dados'
         WHEN disponibilidade_atual_pct - disponibilidade_anterior_pct >= 0
             THEN 'verde'
         WHEN disponibilidade_atual_pct - disponibilidade_anterior_pct > -2
             THEN 'amarelo'
         ELSE 'vermelho' END AS semaforo_variacao_disponibilidade,
    pmc_planejadas_atual,
    pmc_planejadas_anterior,
    pmc_atual_pct,
    pmc_anterior_pct,
    CASE WHEN pmc_atual_pct IS NULL OR pmc_anterior_pct IS NULL THEN NULL
         ELSE ROUND(pmc_atual_pct - pmc_anterior_pct, 2)
    END AS variacao_pmc_pp,
    CASE WHEN pmc_atual_pct IS NULL OR pmc_anterior_pct IS NULL
             THEN 'sem_dados'
         WHEN pmc_atual_pct - pmc_anterior_pct >= 0 THEN 'verde'
         WHEN pmc_atual_pct - pmc_anterior_pct > -2 THEN 'amarelo'
         ELSE 'vermelho' END AS semaforo_variacao_pmc
FROM agg;
