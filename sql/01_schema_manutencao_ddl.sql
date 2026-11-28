-- =====================================================================
-- SIGMA-FROTA | SISTEMA INTEGRADO DE GESTÃO DE MANUTENÇÃO & ATIVOS
-- Camada de Dados: DDL (Schema Relacional, Ativos, OS, Orçamentos e Pneus)
-- =====================================================================

CREATE SCHEMA IF NOT EXISTS manutencao;

-- 1. Tabela de Ativos da Frota (Cavalos Mecânicos, Carretas, Implementos)
CREATE TABLE manutencao.ativo_frota (
    id_ativo SERIAL PRIMARY KEY,
    codigo_ativo VARCHAR(30) UNIQUE NOT NULL, -- Ex: CM-042 (Cavalo Mecânico 42)
    placa VARCHAR(10) UNIQUE NOT NULL,
    tipo_ativo VARCHAR(50) NOT NULL, -- Ex: Cavalo LS 6x4, Carreta Graneleira 3 Eixos
    ano_fabricacao INT NOT NULL,
    hodometro_atual NUMERIC(10,2) NOT NULL DEFAULT 0.00,
    horimetro_atual NUMERIC(10,2) DEFAULT 0.00, -- Para unidades frigoríficas / tomadas de força
    status_operacional VARCHAR(30) DEFAULT 'Disponível', -- Disponível, Em Trânsito, Em Manutenção, Baixado
    data_aquisicao DATE NOT NULL,
    valor_aquisicao NUMERIC(12,2) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 2. Tabela de Planos Preventivos (Matriz de Revisão por KM/Tempo)
CREATE TABLE manutencao.plano_preventivo (
    id_plano SERIAL PRIMARY KEY,
    tipo_ativo VARCHAR(50) NOT NULL,
    nome_revisao VARCHAR(50) NOT NULL, -- Ex: Revisão A (20.000 km), Revisão B (40.000 km)
    intervalo_km INT NOT NULL,
    tolerancia_km INT DEFAULT 500, -- Margem de tolerância para compliance (PMC)
    intervalo_dias INT NOT NULL,  -- Caso não atinja a KM, vence por tempo
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 3. Tabela de Ordens de Serviço (OS) - Preventiva, Corretiva, Emergencial
CREATE TABLE manutencao.ordem_servico (
    id_os SERIAL PRIMARY KEY,
    numero_os VARCHAR(30) UNIQUE NOT NULL,
    id_ativo INT REFERENCES manutencao.ativo_frota(id_ativo),
    tipo_manutencao VARCHAR(30) NOT NULL, -- Preventiva, Corretiva Interna, Corretiva Externa (Rota)
    status_os VARCHAR(30) DEFAULT 'Aberta', -- Aberta, Em Andamento, Aguardando Peça, Concluída, Cancelada
    hodometro_abertura NUMERIC(10,2) NOT NULL,
    data_abertura TIMESTAMP NOT NULL,
    data_fechamento TIMESTAMP,
    horas_parado_oficina NUMERIC(6,2) DEFAULT 0.00, -- Crucial para cálculo de Downtime
    relato_falha TEXT NOT NULL,
    diagnostico_tecnico TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 4. Tabela de Governança de Orçamentos e Cotações (*Three-Way Match* / Alçadas)
CREATE TABLE manutencao.orcamento_pecas_servicos (
    id_orcamento SERIAL PRIMARY KEY,
    id_os INT REFERENCES manutencao.ordem_servico(id_os),
    descricao_item VARCHAR(150) NOT NULL, -- Peça ou Serviço (Ex: Jogo de Pastilhas de Freio)
    quantidade NUMERIC(8,2) NOT NULL,
    
    -- Cotação com múltiplos fornecedores para auditoria e saving
    fornecedor_1 VARCHAR(100),
    valor_unitario_f1 NUMERIC(10,2),
    
    fornecedor_2 VARCHAR(100),
    valor_unitario_f2 NUMERIC(10,2),
    
    fornecedor_3 VARCHAR(100),
    valor_unitario_f3 NUMERIC(10,2),
    
    fornecedor_homologado VARCHAR(100) NOT NULL,
    valor_unitario_aprovado NUMERIC(10,2) NOT NULL,
    valor_total_aprovado NUMERIC(12,2) NOT NULL,
    
    garantia_meses INT DEFAULT 6,
    garantia_km INT DEFAULT 50000,
    status_aprovacao VARCHAR(30) DEFAULT 'Pendente', -- Pendente, Aprovado, Reprovado por Alçada
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 5. Tabela de Rastreamento de Pneus e CPK (Custo por KM)
CREATE TABLE manutencao.pneu_historico (
    id_pneu SERIAL PRIMARY KEY,
    numero_fogo VARCHAR(50) UNIQUE NOT NULL, -- Identificação gravada a fogo no pneu
    marca VARCHAR(50) NOT NULL,
    modelo VARCHAR(50) NOT NULL,
    medida VARCHAR(20) NOT NULL, -- Ex: 295/80 R22.5
    vida_atual INT DEFAULT 1, -- 1 = Novo, 2 = 1ª Recapagem, 3 = 2ª Recapagem
    sulco_inicial_mm NUMERIC(4,2) DEFAULT 16.00,
    sulco_atual_mm NUMERIC(4,2) NOT NULL,
    id_ativo_atual INT REFERENCES manutencao.ativo_frota(id_ativo),
    posicao_eixo VARCHAR(20), -- Ex: TDI-E1 (Tração Dianteira Esquerda Eixo 1)
    km_rodado_acumulado INT DEFAULT 0,
    status_pneu VARCHAR(30) DEFAULT 'Em Uso', -- Em Uso, Reformando, Sucateado
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
