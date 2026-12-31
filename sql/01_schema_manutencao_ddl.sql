-- =====================================================================
-- SIGMA-FROTA | GESTAO DE MANUTENCAO DE ATIVOS DE FROTA
-- 01 - Schema relacional generalizado (PostgreSQL 13+)
--
-- Adequado a todos os tipos e segmentos do transporte rodoviario de
-- cargas e a frota de apoio:
-- - Tabela de referencia `segmento_transporte` (carga geral,
--   fracionado, granel solido, granel liquido/combustiveis,
--   refrigerado, conteiner, carga perigosa, veiculos/cegonha,
--   mudancas, e-commerce/last mile, frota propria, TAC/agregado)
--   com parametros proprios: unidade de uso predominante, metas de
--   disponibilidade e PMC, tolerancia de desvio de orcamento e
--   jornada operacional diaria (base da disponibilidade).
-- - Tabela de referencia `tipo_ativo_ref` (cavalo mecanico,
--   caminhao rigido, carreta, implemento, empilhadeira, gerador,
--   unidade de refrigeracao, van, utilitario) com unidade de uso
--   padrao e flags de placa/pneus.
-- - Unidade de uso generica em todo o modelo: 'km', 'horas' ou
--   'ciclos'. Hodometro, horimetro e ciclimetro coexistem no ativo;
--   planos, OS, execucoes, garantia e pneus registram o uso na
--   unidade aplicavel, e as views calculam MTBF/PMC/CPK nessa
--   unidade. Colunas *_km legadas foram mantidas onde faz sentido
--   (hodometro_abertura, km_rodado_acumulado) para compatibilidade.
-- - Status e tipos validados por CHECK/FK com valores canonicos em
--   snake_case sem acento (estaveis para integracoes e BI).
-- - Cotacoes normalizadas na tabela `cotacao`; `valor_total_aprovado`
--   e coluna gerada. FKs NOT NULL com ON DELETE RESTRICT.
-- - Placa e anulavel: empilhadeira, gerador e unidade de
--   refrigeracao nao tem placa; quando informada, o formato e
--   validado. A unicidade ignora NULLs (padrao do PostgreSQL).
-- =====================================================================

CREATE SCHEMA IF NOT EXISTS manutencao;

CREATE OR REPLACE FUNCTION manutencao.valida_cnpj(p_cnpj TEXT)
RETURNS BOOLEAN
LANGUAGE plpgsql IMMUTABLE STRICT
AS $$
DECLARE
    d TEXT := regexp_replace(p_cnpj, '[^0-9]', '', 'g');
    pesos CONSTANT INT[] := ARRAY[6,5,4,3,2,9,8,7,6,5,4,3,2];
    soma INT;
    resto INT;
    i INT;
BEGIN
    IF length(d) <> 14 OR d ~ '^(.)\1{13}$' THEN
        RETURN FALSE;
    END IF;
    soma := 0;
    FOR i IN 1..12 LOOP
        soma := soma + substr(d, i, 1)::INT * pesos[i + 1];
    END LOOP;
    resto := soma % 11;
    IF (CASE WHEN resto < 2 THEN 0 ELSE 11 - resto END)
       <> substr(d, 13, 1)::INT THEN
        RETURN FALSE;
    END IF;
    soma := 0;
    FOR i IN 1..13 LOOP
        soma := soma + substr(d, i, 1)::INT * pesos[i];
    END LOOP;
    resto := soma % 11;
    RETURN (CASE WHEN resto < 2 THEN 0 ELSE 11 - resto END)
           = substr(d, 14, 1)::INT;
END;
$$;

-- ---------------------------------------------------------------------
-- 0a. Segmentos do transporte e seus parametros de gestao.
--     Ajuste as metas e tolerancias com UPDATE: as views leem daqui,
--     nao de constantes no codigo.
-- ---------------------------------------------------------------------
CREATE TABLE manutencao.segmento_transporte (
    codigo_segmento              VARCHAR(40) PRIMARY KEY,
    nome                         VARCHAR(80) NOT NULL,
    descricao                    TEXT NOT NULL,
    unidade_uso_predominante     VARCHAR(10) NOT NULL,
    meta_disponibilidade_pct     NUMERIC(5,2) NOT NULL,
    meta_pmc_pct                 NUMERIC(5,2) NOT NULL,
    tolerancia_desvio_orcamento_pct NUMERIC(5,2) NOT NULL DEFAULT 0,
    horas_operacao_dia           NUMERIC(4,1) NOT NULL DEFAULT 24,
    -- Meta de CPK (custo de pneu por unidade de uso) do segmento, em
    -- R$/km e em R$/hora: as duas porque um mesmo segmento mistura
    -- veiculo em km com empilhadeira em horas, e CPK de unidades
    -- diferentes nao e comparavel. Ativo em ciclos nao tem pneu.
    meta_cpk_reais_por_km        NUMERIC(10,4) NOT NULL,
    meta_cpk_reais_por_hora      NUMERIC(10,4) NOT NULL,
    exige_licenca_especial       BOOLEAN NOT NULL DEFAULT FALSE,
    observacao                   TEXT,

    CONSTRAINT ck_seg_unidade
        CHECK (unidade_uso_predominante IN ('km', 'horas', 'ciclos')),
    CONSTRAINT ck_seg_meta_disponibilidade
        CHECK (meta_disponibilidade_pct BETWEEN 0 AND 100),
    CONSTRAINT ck_seg_meta_pmc
        CHECK (meta_pmc_pct BETWEEN 0 AND 100),
    CONSTRAINT ck_seg_tolerancia_desvio
        CHECK (tolerancia_desvio_orcamento_pct BETWEEN 0 AND 100),
    CONSTRAINT ck_seg_horas_operacao
        CHECK (horas_operacao_dia > 0 AND horas_operacao_dia <= 24),
    CONSTRAINT ck_seg_meta_cpk
        CHECK (meta_cpk_reais_por_km > 0 AND meta_cpk_reais_por_hora > 0)
);

INSERT INTO manutencao.segmento_transporte
    (codigo_segmento, nome, descricao, unidade_uso_predominante,
     meta_disponibilidade_pct, meta_pmc_pct,
     tolerancia_desvio_orcamento_pct, horas_operacao_dia,
     meta_cpk_reais_por_km, meta_cpk_reais_por_hora,
     exige_licenca_especial, observacao)
VALUES
    ('carga_geral', 'Carga geral',
     'Carga seca paletizada ou solta em bau, sider ou grade baixa.',
     'km', 92.00, 90.00, 3.00, 24, 0.0900, 0.8500, FALSE,
     'Segmento base: metas e tolerancias de referencia.'),
    ('fracionado', 'Fracionado',
     'Coleta e distribuicao de volumes de varios embarcadores, com muitas paradas.',
     'km', 93.00, 92.00, 3.00, 18, 0.0600, 0.8500, FALSE,
     'Uso intenso de freios e embreagem pelo anda-e-para urbano.'),
    ('granel_solido', 'Granel solido',
     'Graos, minerio, cimento e similares em cacamba, graneleiro ou silo.',
     'km', 90.00, 88.00, 4.00, 24, 0.1000, 0.8500, FALSE,
     'Poeira e sobrecarga aceleram desgaste de suspensao e lonas.'),
    ('granel_liquido_combustiveis', 'Granel liquido e combustiveis',
     'Tanques de combustiveis e liquidos a granel, com descarga por bomba.',
     'km', 94.00, 95.00, 2.00, 24, 0.1000, 0.8500, TRUE,
     'Exige licencas ambientais e de produtos perigosos; bomba e tomada de forca contam horas.'),
    ('refrigerado', 'Refrigerado',
     'Carga termossensivel em bau frigorifico com unidade de refrigeracao.',
     'horas', 95.00, 95.00, 2.00, 24, 0.0750, 0.8500, FALSE,
     'A unidade de refrigeracao trabalha por horas, mesmo com o veiculo parado.'),
    ('conteiner', 'Conteiner',
     'Transporte de conteineres entre porto, terminal e cliente.',
     'km', 91.00, 90.00, 3.00, 20, 0.1200, 0.8500, FALSE,
     'Filas em terminal inflam o tempo parado sem rodar km.'),
    ('carga_perigosa', 'Carga perigosa',
     'Produtos classificados (quimicos, gases, inflamaveis) fora do granel de combustiveis.',
     'km', 95.00, 97.00, 1.00, 24, 0.1000, 0.8500, TRUE,
     'Tolerancia minima: desvio e preventiva vencida viram risco regulatorio.'),
    ('veiculos_cegonha', 'Veiculos (cegonha)',
     'Transporte de veiculos novos e usados em plataformas cegonha.',
     'km', 92.00, 90.00, 3.00, 20, 0.0900, 0.8500, FALSE,
     'Hidraulica da plataforma e rampas pedem plano proprio por ciclos.'),
    ('mudancas', 'Mudancas',
     'Mudancas residenciais e comerciais, com equipe de carga e descarga.',
     'km', 90.00, 85.00, 5.00, 12, 0.0600, 0.8500, FALSE,
     'Jornada diurna e sazonalidade alta; meta de PMC mais flexivel.'),
    ('ecommerce_last_mile', 'E-commerce / last mile',
     'Entrega urbana de pacotes com vans e utilitarios, muitas paradas por rota.',
     'km', 94.00, 92.00, 3.00, 14, 0.0500, 0.8500, FALSE,
     'Disponibilidade diaria manda: veiculo parado perde a rota do dia.'),
    ('frota_propria', 'Frota propria',
     'Frota de embarcador ou industria para a propria operacao.',
     'km', 93.00, 90.00, 3.00, 16, 0.0600, 0.8500, FALSE,
     'Custo interno comparado ao frete de mercado via TCO.'),
    ('tac_agregado', 'TAC / agregado',
     'Transportador autonomo ou agregado com veiculo proprio a servico da operacao.',
     'km', 90.00, 85.00, 5.00, 24, 0.1000, 0.8500, FALSE,
     'Manutencao e do proprietario; a gestao acompanha disponibilidade e conformidade.');

-- ---------------------------------------------------------------------
-- 0b. Tipos de ativo e sua unidade de uso padrao.
-- ---------------------------------------------------------------------
CREATE TABLE manutencao.tipo_ativo_ref (
    codigo_tipo       VARCHAR(40) PRIMARY KEY,
    nome              VARCHAR(80) NOT NULL,
    unidade_uso_padrao VARCHAR(10) NOT NULL,
    possui_placa      BOOLEAN NOT NULL DEFAULT TRUE,
    possui_pneus      BOOLEAN NOT NULL DEFAULT TRUE,
    descricao         TEXT NOT NULL,

    CONSTRAINT ck_tipo_unidade
        CHECK (unidade_uso_padrao IN ('km', 'horas', 'ciclos'))
);

INSERT INTO manutencao.tipo_ativo_ref
    (codigo_tipo, nome, unidade_uso_padrao, possui_placa, possui_pneus, descricao)
VALUES
    ('cavalo_mecanico', 'Cavalo mecanico', 'km', TRUE, TRUE,
     'Unidade tratora para semirreboques (4x2, 6x2, 6x4).'),
    ('caminhao_rigido', 'Caminhao rigido', 'km', TRUE, TRUE,
     'Caminhao com carroceria fixa (bau, cacamba, tanque, plataforma).'),
    ('carreta', 'Carreta / semirreboque', 'km', TRUE, TRUE,
     'Semirreboque rebocado; uso pelo hubodometro.'),
    ('implemento', 'Implemento', 'ciclos', FALSE, FALSE,
     'Equipamento acoplado: plataforma cegonha, cacamba basculante, guindaste veicular. Uso por ciclos de operacao.'),
    ('empilhadeira', 'Empilhadeira', 'horas', FALSE, TRUE,
     'Movimentacao interna em CD e patio; uso pelo horimetro.'),
    ('gerador', 'Gerador', 'horas', FALSE, FALSE,
     'Grupo gerador estacionario ou movel; uso pelo horimetro.'),
    ('unidade_refrigeracao', 'Unidade de refrigeracao', 'horas', FALSE, FALSE,
     'Equipamento frigorifico do bau; uso pelo horimetro do compressor.'),
    ('van', 'Van / furgao', 'km', TRUE, TRUE,
     'Veiculo leve de carga para distribuicao e last mile.'),
    ('utilitario', 'Utilitario / pickup', 'km', TRUE, TRUE,
     'Pickup e utilitario de apoio, escolta e servicos.');

-- ---------------------------------------------------------------------
-- 1. Ativos da frota (todos os tipos e segmentos)
--    tipo_ativo guarda o modelo/descricao livre (ex.: "Cavalo
--    Mecanico LS 6x4"); a classificacao vem de tipo_ativo_codigo.
-- ---------------------------------------------------------------------
CREATE TABLE manutencao.ativo_frota (
    id_ativo            BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    codigo_ativo        VARCHAR(30) NOT NULL UNIQUE,          -- ex.: CM-001
    placa               VARCHAR(8) UNIQUE,                    -- NULL p/ ativo sem placa
    numero_serie        VARCHAR(60) UNIQUE,                   -- chassi/serie de equipamento
    tipo_ativo_codigo   VARCHAR(40) NOT NULL
                        REFERENCES manutencao.tipo_ativo_ref (codigo_tipo) ON DELETE RESTRICT,
    segmento_codigo     VARCHAR(40) NOT NULL
                        REFERENCES manutencao.segmento_transporte (codigo_segmento) ON DELETE RESTRICT,
    tipo_ativo          VARCHAR(80) NOT NULL,                 -- modelo/descricao livre
    unidade_uso_principal VARCHAR(10) NOT NULL,               -- km, horas ou ciclos
    ano_fabricacao      INT NOT NULL,
    hodometro_atual     NUMERIC(12,2) NOT NULL DEFAULT 0,     -- km (hubodometro nas carretas)
    horimetro_atual     NUMERIC(12,2) NOT NULL DEFAULT 0,     -- horas (frigorificos, empilhadeiras)
    ciclimetro_atual    NUMERIC(12,2) NOT NULL DEFAULT 0,     -- ciclos (implementos)
    status_operacional  VARCHAR(30) NOT NULL DEFAULT 'disponivel',
    data_aquisicao      DATE NOT NULL,
    valor_aquisicao     NUMERIC(14,2) NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),

    -- Placa antiga (ABC-1234) ou Mercosul (ABC1D23), quando houver
    CONSTRAINT ck_ativo_placa_formato
        CHECK (placa IS NULL
               OR placa ~ '^[A-Z]{3}-[0-9]{4}$'
               OR placa ~ '^[A-Z]{3}[0-9][A-Z][0-9]{2}$'),
    CONSTRAINT ck_ativo_unidade_principal
        CHECK (unidade_uso_principal IN ('km', 'horas', 'ciclos')),
    CONSTRAINT ck_ativo_ano_valido
        CHECK (ano_fabricacao BETWEEN 1980 AND 2100),
    CONSTRAINT ck_ativo_hodometro_nao_negativo
        CHECK (hodometro_atual >= 0),
    CONSTRAINT ck_ativo_horimetro_nao_negativo
        CHECK (horimetro_atual >= 0),
    CONSTRAINT ck_ativo_ciclimetro_nao_negativo
        CHECK (ciclimetro_atual >= 0),
    CONSTRAINT ck_ativo_valor_aquisicao_positivo
        CHECK (valor_aquisicao > 0),
    CONSTRAINT ck_ativo_status
        CHECK (status_operacional IN ('disponivel', 'em_transito', 'em_manutencao', 'baixado'))
);

CREATE INDEX ix_ativo_segmento ON manutencao.ativo_frota (segmento_codigo);
CREATE INDEX ix_ativo_tipo     ON manutencao.ativo_frota (tipo_ativo_codigo);

-- Uso atual do ativo na sua unidade principal (km, horas ou ciclos).
CREATE OR REPLACE FUNCTION manutencao.uso_atual(a manutencao.ativo_frota)
RETURNS NUMERIC
LANGUAGE sql IMMUTABLE
AS $$
    SELECT CASE a.unidade_uso_principal
               WHEN 'km'     THEN a.hodometro_atual
               WHEN 'horas'  THEN a.horimetro_atual
               WHEN 'ciclos' THEN a.ciclimetro_atual
           END;
$$;

-- ---------------------------------------------------------------------
-- 2. Planos preventivos por tipo de ativo e segmento.
--    segmento_codigo NULL = plano vale para todos os segmentos
--    daquele tipo. O intervalo e na unidade de uso do plano
--    (km, horas ou ciclos) e/ou por tempo (dias): vence o primeiro.
-- ---------------------------------------------------------------------
CREATE TABLE manutencao.plano_preventivo (
    id_plano        BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    tipo_ativo_codigo VARCHAR(40) NOT NULL
                    REFERENCES manutencao.tipo_ativo_ref (codigo_tipo) ON DELETE RESTRICT,
    segmento_codigo VARCHAR(40)
                    REFERENCES manutencao.segmento_transporte (codigo_segmento) ON DELETE RESTRICT,
    nome_revisao    VARCHAR(120) NOT NULL,                    -- ex.: Revisao A (oleo e filtros)
    unidade_uso     VARCHAR(10) NOT NULL,
    intervalo_uso   NUMERIC(12,2) NOT NULL,                   -- ex.: 20000 km, 500 h, 300 ciclos
    tolerancia_uso  NUMERIC(12,2) NOT NULL DEFAULT 0,         -- margem de uso para o PMC
    intervalo_dias  INT NOT NULL,                             -- vence por tempo se nao atingir o uso
    tolerancia_dias INT NOT NULL DEFAULT 7,                   -- margem de dias para o PMC
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT ck_plano_unidade
        CHECK (unidade_uso IN ('km', 'horas', 'ciclos')),
    CONSTRAINT ck_plano_intervalo_uso_positivo   CHECK (intervalo_uso > 0),
    CONSTRAINT ck_plano_tolerancia_uso_valida    CHECK (tolerancia_uso >= 0),
    CONSTRAINT ck_plano_intervalo_dias_positivo  CHECK (intervalo_dias > 0),
    CONSTRAINT ck_plano_tolerancia_dias_valida   CHECK (tolerancia_dias >= 0)
);

-- Um plano por (tipo, segmento, revisao); COALESCE trata o segmento
-- NULL (todos) como um valor unico, o que o UNIQUE comum nao faz.
CREATE UNIQUE INDEX uq_plano_tipo_segmento_revisao
    ON manutencao.plano_preventivo
       (tipo_ativo_codigo, COALESCE(segmento_codigo, '*'), nome_revisao);

-- ---------------------------------------------------------------------
-- 3. Ordens de servico (preventiva, corretiva interna/externa)
--    uso_abertura e o contador na unidade do ativo no momento da
--    abertura; hodometro_abertura e o espelho legado em km (NULL
--    para ativo medido em horas/ciclos).
-- ---------------------------------------------------------------------
CREATE TABLE manutencao.ordem_servico (
    id_os                BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    numero_os            VARCHAR(30) NOT NULL UNIQUE,
    id_ativo             BIGINT NOT NULL
                         REFERENCES manutencao.ativo_frota (id_ativo) ON DELETE RESTRICT,
    tipo_manutencao      VARCHAR(30) NOT NULL,
    status_os            VARCHAR(30) NOT NULL DEFAULT 'aberta',
    unidade_uso          VARCHAR(10) NOT NULL,
    uso_abertura         NUMERIC(12,2) NOT NULL,
    hodometro_abertura   NUMERIC(12,2),
    data_abertura        TIMESTAMPTZ NOT NULL,
    data_fechamento      TIMESTAMPTZ,
    horas_parado_oficina NUMERIC(8,2) NOT NULL DEFAULT 0,     -- downtime atribuido a OS
    relato_falha         TEXT NOT NULL,
    diagnostico_tecnico  TEXT,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT ck_os_tipo
        CHECK (tipo_manutencao IN ('preventiva', 'corretiva_interna', 'corretiva_externa')),
    CONSTRAINT ck_os_status
        CHECK (status_os IN ('aberta', 'em_andamento', 'aguardando_peca', 'concluida', 'cancelada')),
    CONSTRAINT ck_os_unidade
        CHECK (unidade_uso IN ('km', 'horas', 'ciclos')),
    CONSTRAINT ck_os_uso_nao_negativo
        CHECK (uso_abertura >= 0),
    CONSTRAINT ck_os_hodometro_nao_negativo
        CHECK (hodometro_abertura IS NULL OR hodometro_abertura >= 0),
    -- Em ativo medido em km, o hodometro legado acompanha o uso.
    CONSTRAINT ck_os_hodometro_km
        CHECK (unidade_uso <> 'km' OR hodometro_abertura IS NOT NULL),
    CONSTRAINT ck_os_horas_parado_nao_negativas
        CHECK (horas_parado_oficina >= 0),
    CONSTRAINT ck_os_fechamento_apos_abertura
        CHECK (data_fechamento IS NULL OR data_fechamento >= data_abertura),
    CONSTRAINT ck_os_concluida_tem_fechamento
        CHECK (status_os <> 'concluida' OR data_fechamento IS NOT NULL),
    CONSTRAINT ck_os_aberta_sem_fechamento
        CHECK (status_os NOT IN ('aberta', 'em_andamento', 'aguardando_peca')
               OR data_fechamento IS NULL)
);

CREATE INDEX ix_os_id_ativo      ON manutencao.ordem_servico (id_ativo);
CREATE INDEX ix_os_data_abertura ON manutencao.ordem_servico (data_abertura);
CREATE INDEX ix_os_status        ON manutencao.ordem_servico (status_os);

-- ---------------------------------------------------------------------
-- 4. Orcamentos de pecas/servicos vinculados a uma OS.
--    Garantia por tempo (meses) E por uso na unidade do ativo
--    (garantia_uso + unidade_garantia); 0 = sem margem no criterio.
-- ---------------------------------------------------------------------
CREATE TABLE manutencao.orcamento_pecas_servicos (
    id_orcamento            BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    id_os                   BIGINT NOT NULL
                            REFERENCES manutencao.ordem_servico (id_os) ON DELETE RESTRICT,
    descricao_item          VARCHAR(200) NOT NULL,
    quantidade              NUMERIC(10,2) NOT NULL,
    fornecedor_homologado   VARCHAR(150) NOT NULL,
    valor_unitario_aprovado NUMERIC(12,2) NOT NULL,
    valor_total_aprovado    NUMERIC(14,2)
                            GENERATED ALWAYS AS (quantidade * valor_unitario_aprovado) STORED,
    garantia_meses          INT NOT NULL DEFAULT 6,           -- 0 = sem garantia por tempo
    garantia_uso            NUMERIC(12,2) NOT NULL DEFAULT 50000, -- na unidade_garantia
    unidade_garantia        VARCHAR(10) NOT NULL DEFAULT 'km',
    status_aprovacao        VARCHAR(30) NOT NULL DEFAULT 'pendente',
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT ck_orc_quantidade_positiva     CHECK (quantidade > 0),
    CONSTRAINT ck_orc_valor_aprovado_positivo CHECK (valor_unitario_aprovado > 0),
    CONSTRAINT ck_orc_garantia_meses_valida   CHECK (garantia_meses >= 0),
    CONSTRAINT ck_orc_garantia_uso_valida     CHECK (garantia_uso >= 0),
    CONSTRAINT ck_orc_unidade_garantia
        CHECK (unidade_garantia IN ('km', 'horas', 'ciclos')),
    CONSTRAINT ck_orc_status_aprovacao
        CHECK (status_aprovacao IN ('pendente', 'aprovado', 'reprovado'))
);

CREATE INDEX ix_orc_id_os ON manutencao.orcamento_pecas_servicos (id_os);

-- ---------------------------------------------------------------------
-- 5. Cotacoes normalizadas: uma linha por fornecedor e orcamento.
--    A auditoria compara o aprovado com a MENOR cotacao valida.
-- ---------------------------------------------------------------------
CREATE TABLE manutencao.cotacao (
    id_cotacao     BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    id_orcamento   BIGINT NOT NULL
                   REFERENCES manutencao.orcamento_pecas_servicos (id_orcamento)
                   ON DELETE RESTRICT,
    fornecedor     VARCHAR(150) NOT NULL,
    cnpj           VARCHAR(18) NOT NULL,
    data_cotacao   DATE NOT NULL DEFAULT CURRENT_DATE,
    valor_unitario NUMERIC(12,2) NOT NULL,
    prazo_dias     INT NOT NULL DEFAULT 0,                    -- prazo de entrega/execucao
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT ck_cot_cnpj_valido
        CHECK ((cnpj ~ '^[0-9]{2}\.[0-9]{3}\.[0-9]{3}/[0-9]{4}-[0-9]{2}$'
                OR cnpj ~ '^[0-9]{14}$')
               AND manutencao.valida_cnpj(cnpj)),
    CONSTRAINT ck_cot_valor_positivo  CHECK (valor_unitario > 0),
    CONSTRAINT ck_cot_prazo_valido    CHECK (prazo_dias >= 0),
    CONSTRAINT uq_cot_orcamento_fornecedor UNIQUE (id_orcamento, fornecedor)
);

CREATE INDEX ix_cot_id_orcamento ON manutencao.cotacao (id_orcamento);

-- ---------------------------------------------------------------------
-- 6. Execucoes preventivas planejadas x realizadas (base do PMC),
--    com uso planejado/executado na unidade do plano.
-- ---------------------------------------------------------------------
CREATE TABLE manutencao.execucao_preventiva (
    id_execucao    BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    id_plano       BIGINT NOT NULL
                   REFERENCES manutencao.plano_preventivo (id_plano) ON DELETE RESTRICT,
    id_ativo       BIGINT NOT NULL
                   REFERENCES manutencao.ativo_frota (id_ativo) ON DELETE RESTRICT,
    data_planejada DATE NOT NULL,
    data_executada DATE,
    uso_planejado  NUMERIC(12,2) NOT NULL,
    uso_executado  NUMERIC(12,2),
    status         VARCHAR(30) NOT NULL DEFAULT 'planejada',
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT ck_exec_status
        CHECK (status IN ('planejada', 'executada', 'cancelada')),
    CONSTRAINT ck_exec_uso_planejado_nao_negativo CHECK (uso_planejado >= 0),
    CONSTRAINT ck_exec_uso_executado_nao_negativo
        CHECK (uso_executado IS NULL OR uso_executado >= 0),
    CONSTRAINT ck_exec_executada_completa
        CHECK (status <> 'executada'
               OR (data_executada IS NOT NULL AND uso_executado IS NOT NULL)),
    CONSTRAINT ck_exec_nao_executada_sem_realizacao
        CHECK (status = 'executada'
               OR (data_executada IS NULL AND uso_executado IS NULL)),
    CONSTRAINT uq_exec_plano_ativo_data UNIQUE (id_plano, id_ativo, data_planejada)
);

CREATE INDEX ix_exec_id_plano ON manutencao.execucao_preventiva (id_plano);
CREATE INDEX ix_exec_id_ativo ON manutencao.execucao_preventiva (id_ativo);

-- ---------------------------------------------------------------------
-- 7. Historico de pneus (custo total e CPK por numero de fogo).
--    Pneu de veiculo roda em km; pneu de empilhadeira, em horas:
--    uso_acumulado + unidade_uso generalizam o CPK, e
--    km_rodado_acumulado segue como espelho legado em km.
-- ---------------------------------------------------------------------
CREATE TABLE manutencao.pneu_historico (
    id_pneu              BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    numero_fogo          VARCHAR(50) NOT NULL UNIQUE,
    marca                VARCHAR(60) NOT NULL,
    modelo               VARCHAR(60) NOT NULL,
    medida               VARCHAR(30) NOT NULL,               -- ex.: 295/80 R22.5
    vida_atual           INT NOT NULL DEFAULT 1,              -- 1 = novo, 2 = 1a recapagem...
    sulco_inicial_mm     NUMERIC(5,2) NOT NULL DEFAULT 16.00,
    sulco_atual_mm       NUMERIC(5,2) NOT NULL,
    id_ativo_atual       BIGINT NOT NULL
                         REFERENCES manutencao.ativo_frota (id_ativo) ON DELETE RESTRICT,
    posicao_eixo         VARCHAR(30),                         -- ex.: TDI-E1
    unidade_uso          VARCHAR(10) NOT NULL DEFAULT 'km',
    uso_acumulado        NUMERIC(12,2) NOT NULL DEFAULT 0,
    km_rodado_acumulado  NUMERIC(12,2) NOT NULL DEFAULT 0,
    custo_aquisicao      NUMERIC(12,2) NOT NULL DEFAULT 0,
    custo_recapagens     NUMERIC(12,2) NOT NULL DEFAULT 0,    -- soma de todas as recapagens
    status_pneu          VARCHAR(30) NOT NULL DEFAULT 'em_uso',
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT ck_pneu_vida_valida        CHECK (vida_atual BETWEEN 1 AND 5),
    CONSTRAINT ck_pneu_sulco_inicial_positivo CHECK (sulco_inicial_mm > 0),
    CONSTRAINT ck_pneu_sulco_atual_valido
        CHECK (sulco_atual_mm >= 0 AND sulco_atual_mm <= sulco_inicial_mm),
    CONSTRAINT ck_pneu_unidade
        CHECK (unidade_uso IN ('km', 'horas', 'ciclos')),
    CONSTRAINT ck_pneu_uso_nao_negativo   CHECK (uso_acumulado >= 0),
    CONSTRAINT ck_pneu_km_nao_negativo    CHECK (km_rodado_acumulado >= 0),
    CONSTRAINT ck_pneu_custo_aquisicao_valido  CHECK (custo_aquisicao >= 0),
    CONSTRAINT ck_pneu_custo_recapagens_valido CHECK (custo_recapagens >= 0),
    CONSTRAINT ck_pneu_status
        CHECK (status_pneu IN ('em_uso', 'estoque', 'reformando', 'sucateado'))
);

CREATE INDEX ix_pneu_id_ativo_atual ON manutencao.pneu_historico (id_ativo_atual);
