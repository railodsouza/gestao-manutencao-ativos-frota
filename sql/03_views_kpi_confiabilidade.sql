-- =====================================================================
-- SIGMA-FROTA | GESTAO DE MANUTENCAO DE ATIVOS DE FROTA
-- 03 - Views analiticas de KPI (PostgreSQL 13+)
--
-- Formulas (as mesmas documentadas no README):
-- - Disponibilidade: janela movel de 30 dias, base de 720h (24h x 30),
--   downtime apenas de OS abertas na janela e nao canceladas,
--   resultado limitado ao intervalo [0, 100].
-- - MTBF_km: com 2+ falhas corretivas concluidas na janela, e a media
--   dos intervalos de hodometro entre falhas consecutivas
--   (metodo 'intervalos_entre_falhas', o calculo classico). Com 1 falha,
--   cai para a aproximacao (hodometro_atual - hodometro da falha)
--   (metodo 'desde_unica_falha'): e um limite inferior censurado, pois
--   o proximo intervalo ainda nao terminou. NULL sem falha. A coluna
--   mtbf_metodo deixa explicito qual calculo gerou o numero.
-- - MTTR_h: media de horas_parado_oficina das corretivas concluidas
--   da janela. NULL quando nao houve falha.
-- - PMC: execucoes conformes / execucoes planejadas ja vencidas
--   (data_planejada <= hoje, nao canceladas). Conforme = executada
--   dentro da tolerancia de km E de dias do plano.
-- - Saving de auditoria: (menor cotacao - valor aprovado) * qtd.
--   Pode ser negativo: negativo significa que se pagou acima da
--   menor cotacao (desvio), nao e "saving" de verdade.
-- - CPK de pneu: (custo_aquisicao + custo_recapagens) / km rodado.
--   NULL quando km = 0.
-- =====================================================================

-- ---------------------------------------------------------------------
-- 1. Disponibilidade mecanica por ativo (janela de 30 dias)
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW manutencao.vw_disponibilidade_ativo AS
SELECT
    a.id_ativo,
    a.codigo_ativo,
    a.placa,
    a.tipo_ativo,
    (now() - INTERVAL '30 days') AS janela_inicio,
    now()                        AS janela_fim,
    720.00                       AS horas_base_janela,
    COUNT(os.id_os)              AS total_ordens_servico,
    COALESCE(SUM(os.horas_parado_oficina), 0) AS total_horas_parado,
    LEAST(100.00, GREATEST(0.00,
        ROUND((720.00 - COALESCE(SUM(os.horas_parado_oficina), 0)) / 720.00 * 100, 2)
    )) AS percentual_disponibilidade
FROM manutencao.ativo_frota a
LEFT JOIN manutencao.ordem_servico os
       ON os.id_ativo = a.id_ativo
      AND os.status_os <> 'cancelada'
      AND os.data_abertura >= now() - INTERVAL '30 days'
      AND os.data_abertura <= now()
GROUP BY a.id_ativo, a.codigo_ativo, a.placa, a.tipo_ativo;

-- ---------------------------------------------------------------------
-- 2. Confiabilidade por ativo: MTBF (km) e MTTR (h), janela de 30 dias
--    Somente corretivas concluidas contam como falha.
--    MTBF com 2+ falhas = media dos intervalos de hodometro entre
--    falhas consecutivas. Com 1 falha = km desde a falha (censurado).
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW manutencao.vw_confiabilidade_ativo AS
WITH falhas AS (
    SELECT
        os.id_ativo,
        os.hodometro_abertura,
        os.horas_parado_oficina,
        LAG(os.hodometro_abertura) OVER (
            PARTITION BY os.id_ativo
            ORDER BY os.hodometro_abertura, os.data_abertura, os.id_os
        ) AS hodometro_falha_anterior
    FROM manutencao.ordem_servico os
    WHERE os.tipo_manutencao IN ('corretiva_interna', 'corretiva_externa')
      AND os.status_os = 'concluida'
      AND os.data_abertura >= now() - INTERVAL '30 days'
      AND os.data_abertura <= now()
),
resumo AS (
    SELECT
        id_ativo,
        COUNT(*)                                        AS falhas,
        AVG(horas_parado_oficina)                       AS mttr_horas,
        AVG(hodometro_abertura - hodometro_falha_anterior)
            FILTER (WHERE hodometro_falha_anterior IS NOT NULL
                      AND hodometro_abertura > hodometro_falha_anterior)
                                                        AS mtbf_intervalos_km,
        COUNT(*) FILTER (WHERE hodometro_falha_anterior IS NOT NULL
                           AND hodometro_abertura > hodometro_falha_anterior)
                                                        AS intervalos_medidos,
        MAX(hodometro_abertura)                         AS hodometro_ultima_falha
    FROM falhas
    GROUP BY id_ativo
)
SELECT
    a.id_ativo,
    a.codigo_ativo,
    a.placa,
    (now() - INTERVAL '30 days') AS janela_inicio,
    now()                        AS janela_fim,
    COALESCE(r.falhas, 0)        AS falhas_corretivas_concluidas,
    COALESCE(r.intervalos_medidos, 0) AS intervalos_entre_falhas,
    CASE
        WHEN r.intervalos_medidos > 0
            THEN ROUND(r.mtbf_intervalos_km, 2)
        WHEN r.falhas = 1
             AND a.hodometro_atual - r.hodometro_ultima_falha > 0
            THEN ROUND(a.hodometro_atual - r.hodometro_ultima_falha, 2)
        ELSE NULL
    END AS mtbf_km,
    CASE
        WHEN r.intervalos_medidos > 0 THEN 'intervalos_entre_falhas'
        WHEN r.falhas = 1
             AND a.hodometro_atual - r.hodometro_ultima_falha > 0
            THEN 'desde_unica_falha'
        ELSE NULL
    END AS mtbf_metodo,
    CASE
        WHEN r.falhas IS NULL THEN NULL
        ELSE ROUND(r.mttr_horas, 2)
    END AS mttr_horas
FROM manutencao.ativo_frota a
LEFT JOIN resumo r ON r.id_ativo = a.id_ativo;

-- ---------------------------------------------------------------------
-- 3. PMC (Preventive Maintenance Compliance) por ativo e geral.
--    A linha geral tem id_ativo NULL e codigo_ativo = 'GERAL'.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW manutencao.vw_pmc AS
WITH base AS (
    SELECT
        e.id_ativo,
        (e.status = 'executada'
         AND e.data_executada <= e.data_planejada + p.tolerancia_dias
         AND e.km_executado   <= e.km_planejado   + p.tolerancia_km) AS conforme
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
    END AS pmc_percentual
FROM manutencao.ativo_frota a
LEFT JOIN base b ON b.id_ativo = a.id_ativo
GROUP BY a.id_ativo, a.codigo_ativo

UNION ALL

SELECT
    NULL,
    'GERAL',
    COUNT(*),
    COUNT(*) FILTER (WHERE conforme),
    CASE WHEN COUNT(*) = 0 THEN NULL
         ELSE ROUND(COUNT(*) FILTER (WHERE conforme)::NUMERIC / COUNT(*) * 100, 2)
    END
FROM base;

-- ---------------------------------------------------------------------
-- 4. Auditoria de orcamentos contra a MENOR cotacao valida.
--    flag_desvio = true quando o aprovado superou a menor cotacao.
--    saving_reais negativo indica sobrepreco, nao economia.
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
    orc.status_aprovacao
FROM manutencao.orcamento_pecas_servicos orc
JOIN manutencao.ordem_servico os ON os.id_os = orc.id_os
JOIN manutencao.ativo_frota a    ON a.id_ativo = os.id_ativo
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
-- 5. CPK de pneus: custo total (aquisicao + recapagens) por km,
--    com desgaste de sulco. CPK NULL quando o pneu ainda nao rodou.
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
        AS desgaste_sulco_percentual
FROM manutencao.pneu_historico p
JOIN manutencao.ativo_frota a ON a.id_ativo = p.id_ativo_atual;
