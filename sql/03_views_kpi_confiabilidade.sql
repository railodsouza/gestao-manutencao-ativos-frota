-- =====================================================================
-- SIGMA-FROTA | SISTEMA INTEGRADO DE GESTÃO DE MANUTENÇÃO & ATIVOS
-- Camada de Dados: Views Analíticas (KPIs de Confiabilidade, Downtime e Custos)
-- =====================================================================

-- 1. View de Disponibilidade Mecânica e Downtime por Ativo
CREATE OR REPLACE VIEW manutencao.vw_disponibilidade_ativo AS
SELECT 
    a.id_ativo,
    a.codigo_ativo,
    a.placa,
    a.tipo_ativo,
    COUNT(os.id_os) AS total_ordens_servico,
    COALESCE(SUM(os.horas_parado_oficina), 0.00) AS total_horas_parado,
    -- Considerando uma base de 720 horas mensais por ativo (24h x 30 dias)
    ROUND(
        ((720.00 - COALESCE(SUM(os.horas_parado_oficina), 0.00)) / 720.00) * 100, 2
    ) AS percentual_disponibilidade_uptime
FROM manutencao.ativo_frota a
LEFT JOIN manutencao.ordem_servico os ON a.id_ativo = os.id_ativo
GROUP BY a.id_ativo, a.codigo_ativo, a.placa, a.tipo_ativo;

-- 2. View de Auditoria e Saving de Orçamentos (*Three-Way Match*)
CREATE OR REPLACE VIEW manutencao.vw_auditoria_orcamentos AS
SELECT 
    orc.id_orcamento,
    os.numero_os,
    a.codigo_ativo,
    orc.descricao_item,
    orc.quantidade,
    orc.fornecedor_homologado,
    -- Maior cotação recebida como referência de mercado
    GREATEST(COALESCE(orc.valor_unitario_f1, 0), COALESCE(orc.valor_unitario_f2, 0), COALESCE(orc.valor_unitario_f3, 0)) AS maior_cotacao_mercado,
    orc.valor_unitario_aprovado,
    orc.valor_total_aprovado,
    -- Cálculo do Saving Absoluto gerado pela negociação
    ROUND(
        (GREATEST(COALESCE(orc.valor_unitario_f1, 0), COALESCE(orc.valor_unitario_f2, 0), COALESCE(orc.valor_unitario_f3, 0)) - orc.valor_unitario_aprovado) * orc.quantidade, 2
    ) AS saving_absoluto_reais,
    orc.status_aprovacao
FROM manutencao.orcamento_pecas_servicos orc
JOIN manutencao.ordem_servico os ON orc.id_os = os.id_os
JOIN manutencao.ativo_frota a ON os.id_ativo = a.id_ativo;

-- 3. View de Desempenho e Custo por KM (CPK) de Pneus
CREATE OR REPLACE VIEW manutencao.vw_cpk_pneus AS
SELECT 
    p.id_pneu,
    p.numero_fogo,
    p.marca,
    p.modelo,
    p.vida_atual,
    p.km_rodado_acumulado,
    p.status_pneu,
    a.codigo_ativo AS ativo_vinculado
FROM manutencao.pneu_historico p
LEFT JOIN manutencao.ativo_frota a ON p.id_ativo_atual = a.id_ativo;
