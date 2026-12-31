-- =====================================================================
-- SIGMA-FROTA | GESTAO DE MANUTENCAO DE ATIVOS DE FROTA
-- 03 - Views analiticas de KPI (PostgreSQL 13+)
--
-- Formulas (as mesmas documentadas no README):
-- - Disponibilidade: janela movel de 30 dias, base de 720h (24h x 30),
--   downtime apenas de OS abertas na janela e nao canceladas,
--   resultado limitado ao intervalo [0, 100].
-- - MTBF_km: (hodometro_atual - menor hodometro de abertura das
--   corretivas concluidas da janela) / numero de falhas corretivas
--   concluidas na janela. E uma aproximacao defensavel sem tabela de
--   telemetria: mede o km rodado desde a primeira falha da janela.
--   NULL quando nao houve falha (sem denominador).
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
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW manutencao.vw_confiabilidade_ativo AS
SELECT
    a.id_ativo,
    a.codigo_ativo,
    a.placa,
    (now() - INTERVAL '30 days') AS janela_inicio,
    now()                        AS janela_fim,
    COUNT(os.id_os)              AS falhas_corretivas_concluidas,
    CASE
        WHEN COUNT(os.id_os) = 0 THEN NULL
        WHEN a.hodometro_atual - MIN(os.hodometro_abertura) <= 0 THEN NULL
        ELSE ROUND((a.hodometro_atual - MIN(os.hodometro_abertura))
                   / COUNT(os.id_os), 2)
    END AS mtbf_km,
    CASE
        WHEN COUNT(os.id_os) = 0 THEN NULL
        ELSE ROUND(AVG(os.horas_parado_oficina), 2)
    END AS mttr_horas
FROM manutencao.ativo_frota a
LEFT JOIN manutencao.ordem_servico os
       ON os.id_ativo = a.id_ativo
      AND os.tipo_manutencao IN ('corretiva_interna', 'corretiva_externa')
      AND os.status_os = 'concluida'
      AND os.data_abertura >= now() - INTERVAL '30 days'
      AND os.data_abertura <= now()
GROUP BY a.id_ativo, a.codigo_ativo, a.placa, a.hodometro_atual;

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
