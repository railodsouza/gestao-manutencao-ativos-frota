-- =====================================================================
-- SIGMA-FROTA | SISTEMA INTEGRADO DE GESTÃO DE MANUTENÇÃO & ATIVOS
-- Camada de Dados: Seed (Massa de Dados Operacionais para Testes e Simulações)
-- =====================================================================

-- 1. Inserção de Ativos da Frota (Cavalos Mecânicos e Implementos)
INSERT INTO manutencao.ativo_frota (codigo_ativo, placa, tipo_ativo, ano_fabricacao, hodometro_atual, horimetro_atual, status_operacional, data_aquisicao, valor_aquisicao) VALUES
('CM-001', 'ABC-1234', 'Cavalo Mecânico LS 6x4', 2023, 145200.00, 0.00, 'Em Trânsito', '2023-01-15', 850000.00),
('CM-002', 'DEF-5678', 'Cavalo Mecânico LS 6x4', 2023, 198500.00, 0.00, 'Em Manutenção', '2023-02-10', 850000.00),
('CM-003', 'GHI-9012', 'Cavalo Mecânico 4x2', 2024, 65000.00, 0.00, 'Disponível', '2024-05-20', 780000.00),
('CRT-101', 'XYZ-9876', 'Carreta Graneleira 3 Eixos', 2022, 0.00, 0.00, 'Disponível', '2022-11-05', 180000.00),
('CRT-102', 'WXY-5432', 'Carreta Baú Frigorífica', 2023, 0.00, 1250.50, 'Em Trânsito', '2023-03-12', 260000.00);

-- 2. Inserção de Planos Preventivos (Matriz de Revisão)
INSERT INTO manutencao.plano_preventivo (tipo_ativo, nome_revisao, intervalo_km, tolerancia_km, intervalo_dias) VALUES
('Cavalo Mecânico LS 6x4', 'Revisão A (Óleo e Filtros Básicos)', 20000, 500, 90),
('Cavalo Mecânico LS 6x4', 'Revisão B (Sistema de Freios e Suspensão)', 40000, 1000, 180),
('Cavalo Mecânico LS 6x4', 'Revisão C (Transmissão e Diferencial Completo)', 80000, 1500, 365),
('Carreta Graneleira 3 Eixos', 'Revisão Eixos e Cubos', 30000, 1000, 120);

-- 3. Inserção de Ordens de Serviço (OS)
INSERT INTO manutencao.numero_os, id_ativo, tipo_manutencao, status_os, hodometro_abertura, data_abertura, data_fechamento, horas_parado_oficina, relato_falha, diagnostico_tecnico) VALUES
-- OS Preventiva concluída com sucesso
('OS-2026-001', 1, 'Preventiva', 'Concluída', 140000.00, '2026-02-01 08:00:00', '2026-02-01 16:30:00', 8.50, 'Revisão programada de 140.000 km', 'Troca de óleo do motor, filtros de combustível e lubrificação geral realizadas sem anomalias.'),
-- OS Corretiva em andamento (Downtime ativo)
('OS-2026-002', 2, 'Corretiva Externa (Rota)', 'Aguardando Peça', 198500.00, '2026-02-25 14:15:00', NULL, 36.00, 'Falha no sistema de injeção e perda de potência em rodovia (Socorro acionado).', 'Bico injetor do cilindro 4 travado. Necessário substituição do conjunto e limpeza do rail.');

-- 4. Inserção de Governança de Orçamentos e Cotações (*Three-Way Match*)
INSERT INTO manutencao.orcamento_pecas_servicos (id_os, descricao_item, quantidade, fornecedor_1, valor_unitario_f1, fornecedor_2, valor_unitario_f2, fornecedor_3, valor_unitario_f3, fornecedor_homologado, valor_unitario_aprovado, valor_total_aprovado, garantia_meses, garantia_km, status_aprovacao) VALUES
(2, 'Kit Bico Injetor Common Rail', 1.00, 'Auto Peças Rodovia', 4500.00, 'Diesel Center Goiânia', 4200.00, 'Comercial Peças Brasil', 4350.00, 'Diesel Center Goiânia', 4200.00, 4200.00, 12, 50000, 'Aprovado'),
(2, 'Mão de Obra de Reparo em Injeção', 8.00, 'Oficina Terceira Rota', 150.00, 'Diesel Center Goiânia', 120.00, 'Centro Técnico Diesel', 130.00, 'Diesel Center Goiânia', 120.00, 960.00, 6, 20000, 'Aprovado');

-- 5. Inserção de Histórico de Pneus (Controle por Número de Fogo e CPK)
INSERT INTO manutencao.pneu_historico (numero_fogo, marca, modelo, medida, vida_atual, sulco_inicial_mm, sulco_atual_mm, id_ativo_atual, posicao_eixo, km_rodado_acumulado, status_pneu) VALUES
('FOG-8841', 'Michelin', 'X Multi Z', '295/80 R22.5', 1, 16.00, 12.50, 1, 'TDI-E1', 35000, 'Em Uso'),
('FOG-8842', 'Michelin', 'X Multi Z', '295/80 R22.5', 1, 16.00, 12.20, 1, 'TDI-D1', 35000, 'Em Uso'),
('FOG-7102', 'Bridgestone', 'R268', '295/80 R22.5', 2, 14.00, 4.50, 2, 'TRC-E1', 78000, 'Em Uso');
