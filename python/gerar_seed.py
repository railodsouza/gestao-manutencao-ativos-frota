"""Gera sql/02_seed_operacao_frota.sql de forma reprodutivel.

Semente fixa (``SEMENTE = 42``): rodar de novo produz exatamente o
mesmo arquivo. A massa simula cerca de 90 dias de operacao de uma
frota ficticia com ativos de todos os tipos (cavalo mecanico,
caminhao rigido, carreta, implemento, empilhadeira, gerador,
unidade de refrigeracao, van, utilitario) e de todos os segmentos
do transporte, medidos em km, horas ou ciclos conforme o ativo.

Todos os dados sao ficticios (placas, CNPJs, valores e historicos
inventados). As datas do SQL gerado sao relativas a
CURRENT_DATE/now(), entao as views de janela de 30/90 dias retornam
dados em qualquer dia de execucao, inclusive no CI.

Casos ancora mantidos de proposito para leitura e teste:
- Ativo 2 (CM-002) com exatamente 2 falhas corretivas concluidas na
  janela de 30 dias, a 196.000 e 204.000 km: MTBF por intervalos de
  8.000 km (asserido no CI).
- OS cancelada com 100h parado (nao entra na disponibilidade).
- OS antiga fora da janela de 30 dias.
- Preventiva executada fora da tolerancia, vencida nao executada e
  futura (fora do PMC).
- Pneu com uso = 0 (CPK NULL) e pneu de empilhadeira em horas.

Uso:
    python python/gerar_seed.py            # regrava o seed SQL
    python python/gerar_seed.py --stdout   # imprime sem gravar
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

SEMENTE = 42
DIAS_SIMULACAO = 90

# (codigo, placa ou None, tipo, segmento, modelo, unidade, ano,
#  uso_atual, uso_por_dia, status, valor_aquisicao)
# uso_atual e o contador na unidade principal (km, horas ou ciclos).
ATIVOS = [
    ("CM-001", "ABC-1234", "cavalo_mecanico", "carga_geral",
     "Cavalo Mecanico LS 6x4", "km", 2023, 152000, 420, "em_transito", 850000),
    ("CM-002", "DEF5G78", "cavalo_mecanico", "granel_liquido_combustiveis",
     "Cavalo Mecanico LS 6x4", "km", 2023, 210000, 380, "disponivel", 850000),
    ("CM-003", "GHI-9012", "cavalo_mecanico", "fracionado",
     "Cavalo Mecanico 4x2", "km", 2024, 65000, 300, "em_manutencao", 780000),
    ("CRT-101", "JKL3M45", "carreta", "granel_solido",
     "Carreta Graneleira 3 Eixos", "km", 2022, 85000, 260, "disponivel", 180000),
    ("CRT-102", "XYZ-9876", "carreta", "refrigerado",
     "Carreta Bau Frigorifica", "km", 2023, 42000, 240, "em_transito", 260000),
    ("CM-004", "MNO4P56", "cavalo_mecanico", "conteiner",
     "Cavalo Mecanico 6x2", "km", 2022, 198000, 350, "em_transito", 790000),
    ("CM-005", "PQR7S89", "cavalo_mecanico", "carga_perigosa",
     "Cavalo Mecanico LS 6x4", "km", 2024, 54000, 320, "disponivel", 880000),
    ("CM-006", "STU1V23", "cavalo_mecanico", "veiculos_cegonha",
     "Cavalo Mecanico 6x2", "km", 2021, 264000, 400, "em_transito", 720000),
    ("IMP-201", None, "implemento", "veiculos_cegonha",
     "Plataforma Cegonha 11 Veiculos", "ciclos", 2021, 3850, 6, "em_transito", 310000),
    ("CRT-103", "VWX4Y56", "carreta", "conteiner",
     "Carreta Porta-Conteiner 40 pes", "km", 2020, 176000, 300, "disponivel", 145000),
    ("CRT-104", "YZA7B89", "carreta", "carga_perigosa",
     "Carreta Tanque Quimico Inox", "km", 2023, 61000, 280, "disponivel", 420000),
    ("CRT-105", "BCD1E23", "carreta", "granel_liquido_combustiveis",
     "Carreta Tanque Combustivel 45000L", "km", 2022, 118000, 340, "em_transito", 390000),
    ("CRG-301", "EFG4H56", "caminhao_rigido", "mudancas",
     "Caminhao Bau 3/4 Mudancas", "km", 2020, 132000, 140, "disponivel", 340000),
    ("CRG-302", "HIJ7K89", "caminhao_rigido", "frota_propria",
     "Caminhao Bau Toco", "km", 2023, 47000, 220, "em_transito", 460000),
    ("CRG-303", "KLM1N23", "caminhao_rigido", "granel_solido",
     "Caminhao Cacamba Basculante", "km", 2021, 158000, 260, "em_manutencao", 520000),
    ("VAN-401", "NOP4Q56", "van", "ecommerce_last_mile",
     "Van Furgao 12m3", "km", 2024, 38500, 180, "em_transito", 210000),
    ("VAN-402", "QRS7T89", "van", "ecommerce_last_mile",
     "Van Furgao 12m3", "km", 2023, 72000, 190, "disponivel", 205000),
    ("VAN-403", "TUV1W23", "van", "fracionado",
     "Van Furgao 9m3", "km", 2022, 96400, 210, "em_transito", 175000),
    ("UTL-501", "WXY4Z56", "utilitario", "frota_propria",
     "Pickup Cabine Dupla 4x4", "km", 2023, 58000, 160, "disponivel", 240000),
    ("UTL-502", "ZAB7C89", "utilitario", "ecommerce_last_mile",
     "Utilitario Bau Pequeno", "km", 2024, 21900, 150, "em_transito", 130000),
    ("EMP-601", None, "empilhadeira", "fracionado",
     "Empilhadeira Eletrica 2,5t", "horas", 2022, 6850, 11, "disponivel", 185000),
    ("EMP-602", None, "empilhadeira", "conteiner",
     "Empilhadeira Diesel 7t", "horas", 2020, 11200, 9, "em_manutencao", 340000),
    ("GER-701", None, "gerador", "refrigerado",
     "Gerador Diesel 150 kVA", "horas", 2021, 8940, 14, "disponivel", 160000),
    ("URF-801", None, "unidade_refrigeracao", "refrigerado",
     "Unidade Frigorifica -25C", "horas", 2023, 7260, 19, "em_transito", 98000),
    ("URF-802", None, "unidade_refrigeracao", "refrigerado",
     "Unidade Frigorifica -25C", "horas", 2022, 10980, 18, "disponivel", 95000),
    ("CM-007", "CDE1F23", "cavalo_mecanico", "tac_agregado",
     "Cavalo Mecanico 6x2 (agregado)", "km", 2019, 412000, 450, "em_transito", 480000),
    ("CRG-304", "FGH4I56", "caminhao_rigido", "tac_agregado",
     "Caminhao Bau Truck (agregado)", "km", 2020, 238000, 330, "disponivel", 390000),
    ("IMP-202", None, "implemento", "granel_solido",
     "Cacamba Basculante 25m3", "ciclos", 2022, 2640, 5, "disponivel", 150000),
    ("VAN-404", "IJK7L89", "van", "mudancas",
     "Van Bau Alongada", "km", 2021, 88400, 120, "disponivel", 165000),
    ("CM-008", "LMN1O23", "cavalo_mecanico", "refrigerado",
     "Cavalo Mecanico LS 6x2", "km", 2024, 39000, 360, "em_transito", 860000),
    ("CRT-106", "OPQ4R56", "carreta", "refrigerado",
     "Carreta Bau Frigorifica", "km", 2024, 31000, 300, "em_transito", 275000),
    ("EMP-603", None, "empilhadeira", "carga_geral",
     "Empilhadeira GLP 3t", "horas", 2023, 3980, 10, "disponivel", 150000),
    ("GER-702", None, "gerador", "carga_geral",
     "Gerador Diesel 80 kVA", "horas", 2022, 5210, 8, "disponivel", 110000),
    ("UTL-503", "RST7U89", "utilitario", "carga_perigosa",
     "Pickup Escolta Carga Perigosa", "km", 2023, 44100, 170, "disponivel", 235000),
]

# (tipo, segmento ou None=todos, nome, unidade, intervalo_uso,
#  tolerancia_uso, intervalo_dias, tolerancia_dias)
PLANOS = [
    ("cavalo_mecanico", None, "Revisao A (oleo e filtros)", "km", 20000, 500, 90, 7),
    ("cavalo_mecanico", None, "Revisao B (freios e suspensao)", "km", 40000, 1000, 180, 10),
    ("cavalo_mecanico", None, "Revisao C (transmissao e diferencial)", "km", 80000, 1500, 365, 15),
    ("cavalo_mecanico", "carga_perigosa", "Inspecao kit emergencia e sinalizacao", "km", 10000, 250, 30, 3),
    ("cavalo_mecanico", "granel_liquido_combustiveis", "Inspecao bomba e tomada de forca", "km", 15000, 400, 60, 5),
    ("carreta", None, "Revisao eixos e cubos", "km", 30000, 1000, 120, 10),
    ("carreta", None, "Revisao freios e suspensao pneumatica", "km", 60000, 1500, 180, 10),
    ("carreta", "refrigerado", "Inspecao vedacao e portas do bau", "km", 20000, 500, 90, 7),
    ("caminhao_rigido", None, "Revisao A (oleo e filtros)", "km", 15000, 400, 90, 7),
    ("caminhao_rigido", None, "Revisao B (freios e embreagem)", "km", 30000, 800, 180, 10),
    ("van", None, "Revisao A (oleo e filtros)", "km", 10000, 300, 90, 7),
    ("van", None, "Revisao freios e pneus", "km", 20000, 500, 180, 10),
    ("utilitario", None, "Revisao A (oleo e filtros)", "km", 10000, 300, 180, 10),
    ("empilhadeira", None, "Revisao 500h (oleo hidraulico e filtros)", "horas", 500, 25, 90, 7),
    ("empilhadeira", None, "Inspecao mastros e correntes", "horas", 1000, 50, 180, 10),
    ("gerador", None, "Revisao 250h (oleo e filtros)", "horas", 250, 10, 90, 7),
    ("gerador", None, "Teste de carga e baterias", "horas", 500, 20, 180, 10),
    ("unidade_refrigeracao", None, "Revisao 1000h (compressor e correias)", "horas", 1000, 50, 90, 7),
    ("unidade_refrigeracao", None, "Calibracao sensores e degelo", "horas", 2000, 100, 180, 10),
    ("implemento", None, "Inspecao estrutura e travas", "ciclos", 300, 15, 90, 7),
    ("implemento", None, "Revisao sistema hidraulico", "ciclos", 600, 30, 180, 10),
]

FALHAS_POR_TIPO = {
    "cavalo_mecanico": [
        ("Perda de potencia em rodovia", "Bico injetor substituido e rail limpo."),
        ("Vazamento de ar no circuito de freio", "Valvula de descarga substituida."),
        ("Ruido e vibracao na frenagem", "Pastilhas de freio substituidas."),
        ("Superaquecimento em subida", "Radiador desobstruido e termostatica trocada."),
        ("Falha no sensor de pressao do oleo", "Sensor substituido e chicote revisado."),
    ],
    "caminhao_rigido": [
        ("Embreagem patinando em carga", "Kit de embreagem substituido."),
        ("Vazamento no sistema de arrefecimento", "Mangueira e abracadeiras trocadas."),
        ("Freio de estacionamento nao segura", "Camaras de freio substituidas."),
    ],
    "carreta": [
        ("Cubo de roda aquecendo", "Rolamentos e retentor substituidos."),
        ("Vazamento na bolsa de suspensao pneumatica", "Bolsa substituida e altura recalibrada."),
        ("Lanterna e chicote traseiro intermitentes", "Chicote refeito e conectores trocados."),
    ],
    "implemento": [
        ("Cilindro hidraulico vazando", "Kit de vedacao do cilindro substituido."),
        ("Trava de plataforma nao engata", "Trava ajustada e pino substituido."),
        ("Mangueira hidraulica rompida", "Mangueira substituida e oleo completado."),
    ],
    "empilhadeira": [
        ("Perda de forca na elevacao", "Bomba hidraulica revisada."),
        ("Corrente do mastro com folga", "Correntes ajustadas e lubrificadas."),
        ("Bateria nao segura carga", "Banco de baterias substituido."),
    ],
    "gerador": [
        ("Nao parte na falha de rede", "Baterias de partida substituidas."),
        ("Alarme de baixa pressao de oleo", "Sensor e filtro de oleo trocados."),
        ("Oscilacao de frequencia sob carga", "Regulador de velocidade recalibrado."),
    ],
    "unidade_refrigeracao": [
        ("Temperatura nao atinge o setpoint", "Recarga de gas e troca do filtro secador."),
        ("Degelo nao completa o ciclo", "Resistencia de degelo substituida."),
        ("Correia do compressor rompida", "Correia substituida e tensao ajustada."),
    ],
    "van": [
        ("Partida dificil pela manha", "Velas aquecedoras substituidas."),
        ("Ruido na suspensao dianteira", "Bieletas e buchas substituidas."),
        ("Ar-condicionado sem gelar", "Compressor revisado e gas recarregado."),
    ],
    "utilitario": [
        ("Vazamento de oleo no carter", "Junta do carter substituida."),
        ("Amortecedor traseiro vazando", "Par de amortecedores substituido."),
    ],
}

# (descricao, preco base aproximado) por tipo de ativo
ITENS_POR_TIPO = {
    "cavalo_mecanico": [("Kit bico injetor common rail", 4200),
                        ("Jogo de pastilhas de freio", 420),
                        ("Valvula de descarga do freio", 175),
                        ("Radiador completo", 3900),
                        ("Sensor de pressao do oleo", 380)],
    "caminhao_rigido": [("Kit de embreagem", 2800), ("Camara de freio", 460),
                        ("Mangueira de arrefecimento", 210)],
    "carreta": [("Kit rolamento de cubo", 890), ("Bolsa de suspensao pneumatica", 1150),
                ("Chicote eletrico traseiro", 640)],
    "implemento": [("Kit vedacao cilindro hidraulico", 720),
                   ("Mangueira hidraulica 2 tramas", 390),
                   ("Pino e trava de plataforma", 260)],
    "empilhadeira": [("Bomba hidraulica", 3400), ("Banco de baterias tracionarias", 8900),
                     ("Jogo de correntes do mastro", 1250)],
    "gerador": [("Bateria de partida 100Ah", 780), ("Sensor de pressao de oleo", 240),
                ("Regulador de velocidade", 1650)],
    "unidade_refrigeracao": [("Compressor frigorifico", 6100),
                             ("Resistencia de degelo", 480),
                             ("Filtro secador e recarga de gas", 690)],
    "van": [("Jogo de velas aquecedoras", 520), ("Bieletas e buchas dianteiras", 430),
            ("Compressor de ar-condicionado", 2300)],
    "utilitario": [("Junta do carter", 180), ("Par de amortecedores traseiros", 860)],
}

FORNECEDORES = [
    ("Auto Pecas Rodovia", "11111111"),
    ("Diesel Center Goiania", "22222222"),
    ("Comercial Pecas Brasil", "33333333"),
    ("Oficina Terceira Rota", "44444444"),
    ("Centro Tecnico Diesel", "55555555"),
    ("Pecas e Servicos Cerrado", "66666666"),
    ("Distribuidora Anhanguera", "77777777"),
    ("Tecnica Frio Transporte", "88888888"),
]


def cnpj_ficticio(base8: str) -> str:
    """CNPJ ficticio com digitos verificadores validos (modulo 11)."""
    digitos = base8 + "0001"
    pesos = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    for pos in (12, 13):
        soma = sum(int(digitos[i]) * pesos[i + (13 - pos)] for i in range(pos))
        resto = soma % 11
        digitos += str(0 if resto < 2 else 11 - resto)
    return (f"{digitos[0:2]}.{digitos[2:5]}.{digitos[5:8]}/"
            f"{digitos[8:12]}-{digitos[12:14]}")


def _esc(texto: str) -> str:
    return "'" + texto.replace("'", "''") + "'"


def _num(valor) -> str:
    if isinstance(valor, float):
        return f"{valor:.2f}"
    return str(valor)


def _insert(tabela: str, colunas: str, linhas: list[str]) -> str:
    corpo = ",\n    ".join(linhas)
    return f"INSERT INTO manutencao.{tabela}\n    ({colunas})\nVALUES\n    {corpo};\n"


def gerar_sql() -> str:
    rng = random.Random(SEMENTE)
    ativos = {i + 1: a for i, a in enumerate(ATIVOS)}
    planos = {i + 1: p for i, p in enumerate(PLANOS)}

    # ------------------------------------------------------------- ativos
    linhas_ativos = []
    for id_ativo, (codigo, placa, tipo, segmento, modelo, unidade, ano,
                   uso, _uso_dia, status, valor) in ativos.items():
        hodometro = uso if unidade == "km" else 0
        horimetro = uso if unidade == "horas" else 0
        ciclimetro = uso if unidade == "ciclos" else 0
        if id_ativo == 5:  # carreta frigorifica: hubodometro + horimetro do frio
            horimetro = 1250.50
        serie = "NULL" if placa else _esc(f"SER-{id_ativo:04d}-FIC")
        linhas_ativos.append(
            f"({id_ativo}, {_esc(codigo)}, "
            f"{_esc(placa) if placa else 'NULL'}, {serie}, {_esc(tipo)}, "
            f"{_esc(segmento)}, {_esc(modelo)}, {_esc(unidade)}, {ano}, "
            f"{_num(hodometro)}, {_num(horimetro)}, {_num(ciclimetro)}, "
            f"{_esc(status)}, CURRENT_DATE - INTERVAL '{2026 - ano} years', "
            f"{valor}.00)"
        )

    # ------------------------------------------------------------- planos
    linhas_planos = []
    for id_plano, (tipo, segmento, nome, unidade, intervalo, tolerancia,
                   dias, tol_dias) in planos.items():
        linhas_planos.append(
            f"({id_plano}, {_esc(tipo)}, "
            f"{_esc(segmento) if segmento else 'NULL'}, {_esc(nome)}, "
            f"{_esc(unidade)}, {intervalo}, {tolerancia}, {dias}, {tol_dias})"
        )

    # ------------------------------------------------- ordens de servico
    # Ancora 1-7 (casos didaticos e assercao do CI no ativo 2).
    os_linhas = [
        "(1, 'OS-0001', 1, 'preventiva', 'concluida', 'km', 140000, 140000, "
        "now() - INTERVAL '20 days', now() - INTERVAL '20 days' + INTERVAL '8 hours 30 minutes', "
        "8.50, 'Revisao programada de 140.000 km', "
        "'Troca de oleo, filtros e lubrificacao geral sem anomalias.')",
        "(2, 'OS-0002', 2, 'corretiva_externa', 'concluida', 'km', 196000, 196000, "
        "now() - INTERVAL '10 days', now() - INTERVAL '8 days 12 hours', "
        "36.00, 'Perda de potencia em rodovia, socorro acionado', "
        "'Bico injetor do cilindro 4 travado; conjunto substituido e rail limpo.')",
        "(3, 'OS-0003', 2, 'corretiva_interna', 'concluida', 'km', 204000, 204000, "
        "now() - INTERVAL '3 days', now() - INTERVAL '2 days 12 hours', "
        "12.00, 'Vazamento de ar no circuito de freio', "
        "'Valvula de descarga substituida e teste de pressao aprovado.')",
        "(4, 'OS-0004', 1, 'corretiva_interna', 'concluida', 'km', 144000, 144000, "
        "now() - INTERVAL '5 days', now() - INTERVAL '4 days 18 hours', "
        "6.00, 'Ruido e vibracao na frenagem', "
        "'Pastilhas de freio no limite; jogo substituido.')",
        "(5, 'OS-0005', 3, 'corretiva_interna', 'cancelada', 'km', 64900, 64900, "
        "now() - INTERVAL '2 days', now() - INTERVAL '2 days' + INTERVAL '1 hour', "
        "100.00, 'Alarme intermitente no painel (registro duplicado)', "
        "'Cancelada: duplicidade da OS-0006. Horas nao contam como downtime.')",
        "(6, 'OS-0006', 3, 'corretiva_interna', 'aguardando_peca', 'km', 64800, 64800, "
        "now() - INTERVAL '1 day', NULL, "
        "10.00, 'Alarme intermitente no painel', "
        "'Sensor de pressao do oleo condenado; aguardando peca.')",
        "(7, 'OS-0007', 1, 'preventiva', 'concluida', 'km', 120000, 120000, "
        "now() - INTERVAL '60 days', now() - INTERVAL '52 days', "
        "200.00, 'Revisao programada de 120.000 km com troca de embreagem', "
        "'Servico longo fora da janela de 30 dias; nao entra na disponibilidade atual.')",
    ]
    # OS simuladas guardadas p/ orcamentos: (id_os, id_ativo, dias_atras)
    os_corretivas_simuladas = []
    proxima_os = 8
    for id_ativo, (codigo, _placa, tipo, segmento, _modelo, unidade, _ano,
                   uso_atual, uso_dia, _status, _valor) in ativos.items():
        # Ancora 1-3: eventos simulados so fora da janela de 30 dias,
        # para nao alterar os casos didaticos nem o MTBF do ativo 2.
        dia_min = 33 if id_ativo in (1, 2, 3) else 2
        n_eventos = rng.randint(3, 6) if unidade == 'km' else rng.randint(2, 4)
        # Vies para eventos recentes: a janela de 30 dias das views
        # precisa de falhas suficientes para MTBF por intervalos.
        dias = sorted(
            {dia_min + int((DIAS_SIMULACAO - dia_min) * rng.random() ** 1.5)
             for _ in range(n_eventos)},
            reverse=True)
        uso_anterior = None
        for dias_atras in dias:
            uso = uso_atual - uso_dia * dias_atras
            uso = round(uso * rng.uniform(0.98, 1.0), 2)
            if uso_anterior is not None and uso <= uso_anterior:
                uso = round(uso_anterior + uso_dia * 0.5, 2)
            if uso >= uso_atual:
                uso = round(uso_atual - uso_dia * 0.5, 2)
            uso_anterior = uso
            preventiva = rng.random() < 0.30
            if preventiva:
                tipo_os = "preventiva"
                relato = f"Revisao preventiva programada ({codigo})"
                diagnostico = "Itens do plano executados sem anomalias relevantes."
                parado = round(rng.uniform(2, 10), 2)
            else:
                tipo_os = rng.choice(
                    ["corretiva_interna", "corretiva_interna", "corretiva_externa"])
                relato, diagnostico = rng.choice(FALHAS_POR_TIPO[tipo])
                parado = round(rng.uniform(3, 40 if tipo_os == "corretiva_externa" else 24), 2)
            status_os = "concluida"
            fechamento = (f"now() - INTERVAL '{dias_atras} days' "
                          f"+ INTERVAL '{parado} hours'")
            if dias_atras <= 3 and rng.random() < 0.25 and not preventiva:
                status_os = rng.choice(["em_andamento", "aguardando_peca"])
                fechamento = "NULL"
            hodometro = _num(uso) if unidade == "km" else "NULL"
            os_linhas.append(
                f"({proxima_os}, 'OS-{proxima_os:04d}', {id_ativo}, "
                f"{_esc(tipo_os)}, {_esc(status_os)}, {_esc(unidade)}, "
                f"{_num(uso)}, {hodometro}, "
                f"now() - INTERVAL '{dias_atras} days', {fechamento}, "
                f"{parado:.2f}, {_esc(relato)}, {_esc(diagnostico)})"
            )
            if not preventiva and status_os == "concluida":
                os_corretivas_simuladas.append((proxima_os, id_ativo, dias_atras))
            proxima_os += 1

    # ------------------------------------------------- orcamentos/cotacoes
    orc_linhas = [
        "(1, 2, 'Kit bico injetor common rail', 1, 'Diesel Center Goiania', "
        "4300.00, 12, 50000, 'km', 'aprovado')",
        "(2, 2, 'Mao de obra de reparo em injecao (hora)', 8, "
        "'Diesel Center Goiania', 120.00, 6, 20000, 'km', 'aprovado')",
        "(3, 4, 'Jogo de pastilhas de freio', 2, 'Auto Pecas Rodovia', "
        "450.00, 6, 30000, 'km', 'aprovado')",
        "(4, 3, 'Valvula de descarga do freio', 1, 'Comercial Pecas Brasil', "
        "175.00, 12, 50000, 'km', 'aprovado')",
    ]
    cot_linhas = [
        "(1, 'Auto Pecas Rodovia', '11.111.111/0001-91', CURRENT_DATE - 11, 4500.00, 2)",
        "(1, 'Diesel Center Goiania', '22.222.222/0001-91', CURRENT_DATE - 11, 4200.00, 1)",
        "(1, 'Comercial Pecas Brasil', '33.333.333/0001-91', CURRENT_DATE - 10, 4350.00, 3)",
        "(2, 'Oficina Terceira Rota', '44.444.444/0001-91', CURRENT_DATE - 11, 150.00, 0)",
        "(2, 'Diesel Center Goiania', '22.222.222/0001-91', CURRENT_DATE - 11, 120.00, 0)",
        "(2, 'Centro Tecnico Diesel', '55.555.555/0001-91', CURRENT_DATE - 10, 130.00, 1)",
        "(3, 'Auto Pecas Rodovia', '11.111.111/0001-91', CURRENT_DATE - 6, 450.00, 1)",
        "(3, 'Diesel Center Goiania', '22.222.222/0001-91', CURRENT_DATE - 6, 420.00, 2)",
        "(3, 'Comercial Pecas Brasil', '33.333.333/0001-91', CURRENT_DATE - 5, 460.00, 1)",
        "(4, 'Auto Pecas Rodovia', '11.111.111/0001-91', CURRENT_DATE - 4, 195.00, 1)",
        "(4, 'Diesel Center Goiania', '22.222.222/0001-91', CURRENT_DATE - 4, 180.00, 2)",
        "(4, 'Comercial Pecas Brasil', '33.333.333/0001-91', CURRENT_DATE - 3, 175.00, 1)",
    ]
    garantia_uso_padrao = {"km": 50000, "horas": 1000, "ciclos": 500}
    proximo_orc = 5
    for id_os, id_ativo, dias_atras in os_corretivas_simuladas:
        if rng.random() > 0.6:
            continue
        _codigo, _placa, tipo, _seg, _modelo, unidade = ativos[id_ativo][:6]
        descricao, preco_base = rng.choice(ITENS_POR_TIPO[tipo])
        quantidade = rng.choice([1, 1, 1, 2, 4])
        fornecedores = rng.sample(FORNECEDORES, 3)
        cotacoes = []
        for nome_forn, base8 in fornecedores:
            valor = round(preco_base * rng.uniform(0.95, 1.18), 2)
            cotacoes.append((nome_forn, base8, valor))
        menor = min(c[2] for c in cotacoes)
        # Aprovado: cerca de 40% conforme (ate a menor cotacao) e
        # 60% com desvio de ate +8% sobre a menor cotacao.
        fator = (rng.uniform(0.97, 1.0) if rng.random() < 0.4
                 else rng.uniform(1.0, 1.08))
        aprovado = round(menor * fator, 2)
        homologado = min(cotacoes, key=lambda c: c[2])[0]
        orc_linhas.append(
            f"({proximo_orc}, {id_os}, {_esc(descricao)}, {quantidade}, "
            f"{_esc(homologado)}, {aprovado:.2f}, {rng.choice([6, 12])}, "
            f"{garantia_uso_padrao[unidade]}, {_esc(unidade)}, 'aprovado')"
        )
        for nome_forn, base8, valor in cotacoes:
            cot_linhas.append(
                f"({proximo_orc}, {_esc(nome_forn)}, "
                f"{_esc(cnpj_ficticio(base8))}, "
                f"CURRENT_DATE - {max(dias_atras - 1, 0)}, {valor:.2f}, "
                f"{rng.randint(0, 4)})"
            )
        proximo_orc += 1

    # ------------------------------------------- execucoes preventivas
    # Ancora (PMC didatico): conforme, fora da tolerancia, vencida nao
    # executada, futura e conforme de carreta.
    exec_linhas = [
        "(1, 1, CURRENT_DATE - 25, CURRENT_DATE - 24, 140000, 140300, 'executada')",
        "(1, 2, CURRENT_DATE - 15, CURRENT_DATE - 10, 195000, 196200, 'executada')",
        "(2, 1, CURRENT_DATE - 5, NULL, 160000, NULL, 'planejada')",
        "(1, 3, CURRENT_DATE + 10, NULL, 70000, NULL, 'planejada')",
        "(6, 4, CURRENT_DATE - 7, CURRENT_DATE - 7, 84000, 83800, 'executada')",
    ]
    chaves_exec = {(1, 1, -25), (1, 2, -15), (2, 1, -5), (1, 3, 10), (6, 4, -7)}
    for id_ativo, (codigo, _placa, tipo, segmento, _modelo, unidade, _ano,
                   uso_atual, uso_dia, _status, _valor) in ativos.items():
        aplicaveis = [id_plano for id_plano, p in planos.items()
                      if p[0] == tipo and p[1] in (None, segmento)]
        for id_plano in aplicaveis:
            for _ in range(rng.randint(1, 2)):
                dias_atras = rng.randint(-12, 82)  # negativo = futura
                chave = (id_plano, id_ativo, -dias_atras)
                if chave in chaves_exec:
                    continue
                chaves_exec.add(chave)
                uso_planejado = round(uso_atual - uso_dia * dias_atras, 2)
                if uso_planejado <= 0:
                    continue
                data_planejada = (f"CURRENT_DATE - {dias_atras}" if dias_atras >= 0
                                  else f"CURRENT_DATE + {-dias_atras}")
                if dias_atras < 0 or rng.random() > 0.93:
                    exec_linhas.append(
                        f"({id_plano}, {id_ativo}, {data_planejada}, NULL, "
                        f"{_num(uso_planejado)}, NULL, 'planejada')"
                    )
                    continue
                atraso = rng.choice([-2, -1, 0, 0, 0, 1, 1, 1, 2, 3, 8])
                dias_exec = dias_atras - atraso
                if dias_exec < 0:
                    atraso = dias_atras
                    dias_exec = 0
                uso_executado = round(uso_planejado + uso_dia * atraso
                                      * rng.uniform(0.4, 0.8), 2)
                exec_linhas.append(
                    f"({id_plano}, {id_ativo}, {data_planejada}, "
                    f"CURRENT_DATE - {dias_exec}, {_num(uso_planejado)}, "
                    f"{_num(uso_executado)}, 'executada')"
                )

    # ------------------------------------------------------------- pneus
    pneu_linhas = [
        "('FOG-8841', 'Michelin', 'X Multi Z', '295/80 R22.5', 1, 16.00, 12.50, "
        "1, 'TDI-E1', 'km', 35000, 35000, 2800.00, 0.00, 'em_uso')",
        "('FOG-8842', 'Michelin', 'X Multi Z', '295/80 R22.5', 1, 16.00, 12.20, "
        "1, 'TDI-D1', 'km', 35000, 35000, 2800.00, 0.00, 'em_uso')",
        "('FOG-7102', 'Bridgestone', 'R268', '295/80 R22.5', 2, 14.00, 4.50, "
        "2, 'TRC-E1', 'km', 78000, 78000, 2600.00, 900.00, 'em_uso')",
        "('FOG-9001', 'Michelin', 'X Multi Z', '295/80 R22.5', 1, 16.00, 16.00, "
        "3, 'ESTOQUE', 'km', 0, 0, 3000.00, 0.00, 'estoque')",
    ]
    medida_por_tipo = {
        "cavalo_mecanico": "295/80 R22.5", "carreta": "295/80 R22.5",
        "caminhao_rigido": "275/80 R22.5", "van": "225/65 R16",
        "utilitario": "265/65 R17", "empilhadeira": "23x9-10",
    }
    custo_por_tipo = {
        "cavalo_mecanico": 2800, "carreta": 2600, "caminhao_rigido": 2400,
        "van": 950, "utilitario": 1100, "empilhadeira": 1400,
    }
    fogo = 1000
    for id_ativo, (codigo, _placa, tipo, _seg, _modelo, unidade, _ano,
                   uso_atual, _uso_dia, _status, _valor) in ativos.items():
        if tipo not in medida_por_tipo or id_ativo in (1, 2, 3):
            continue
        for posicao in ("E1", "D1", "E2", "D2")[:rng.randint(2, 4)]:
            fogo += 1
            if unidade == "horas":  # pneu de empilhadeira: CPK em horas
                uso_pneu = round(rng.uniform(800, 4200), 2)
                km_pneu = 0
            else:
                uso_pneu = round(rng.uniform(8000, 85000), 2)
                km_pneu = uso_pneu
            vida = rng.choice([1, 1, 2])
            sulco_inicial = 16.00 if vida == 1 else 14.00
            sulco_atual = round(rng.uniform(3.5, sulco_inicial - 1), 2)
            custo = round(custo_por_tipo[tipo] * rng.uniform(0.9, 1.1), 2)
            recapagem = round(rng.uniform(700, 1000), 2) if vida == 2 else 0
            pneu_linhas.append(
                f"('FOG-{fogo}', {_esc(rng.choice(['Michelin', 'Bridgestone', 'Pirelli']))}, "
                f"'Linha Frota', {_esc(medida_por_tipo[tipo])}, {vida}, "
                f"{sulco_inicial:.2f}, {sulco_atual:.2f}, {id_ativo}, "
                f"{_esc(posicao)}, {_esc(unidade)}, {_num(uso_pneu)}, "
                f"{_num(km_pneu)}, {custo:.2f}, {recapagem:.2f}, 'em_uso')"
            )

    partes = [
        "-- =====================================================================\n"
        "-- SIGMA-FROTA | GESTAO DE MANUTENCAO DE ATIVOS DE FROTA\n"
        "-- 02 - Seed ficticio gerado por python/gerar_seed.py (semente fixa\n"
        f"-- {SEMENTE}): cerca de {DIAS_SIMULACAO} dias de operacao simulada com ativos de\n"
        "-- todos os tipos e segmentos, medidos em km, horas ou ciclos.\n"
        "-- Nao edite a mao: ajuste o gerador e rode de novo. Todos os dados\n"
        "-- sao ficticios; datas relativas a CURRENT_DATE/now() para as views\n"
        "-- de janela retornarem dados em qualquer dia (inclusive no CI).\n"
        "-- =====================================================================\n\n"
        "BEGIN;\n",
        _insert("ativo_frota",
                "id_ativo, codigo_ativo, placa, numero_serie, "
                "tipo_ativo_codigo, segmento_codigo, tipo_ativo, "
                "unidade_uso_principal, ano_fabricacao, hodometro_atual, "
                "horimetro_atual, ciclimetro_atual, status_operacional, "
                "data_aquisicao, valor_aquisicao",
                linhas_ativos),
        _insert("plano_preventivo",
                "id_plano, tipo_ativo_codigo, segmento_codigo, nome_revisao, "
                "unidade_uso, intervalo_uso, tolerancia_uso, intervalo_dias, "
                "tolerancia_dias",
                linhas_planos),
        _insert("ordem_servico",
                "id_os, numero_os, id_ativo, tipo_manutencao, status_os, "
                "unidade_uso, uso_abertura, hodometro_abertura, data_abertura, "
                "data_fechamento, horas_parado_oficina, relato_falha, "
                "diagnostico_tecnico",
                os_linhas),
        _insert("orcamento_pecas_servicos",
                "id_orcamento, id_os, descricao_item, quantidade, "
                "fornecedor_homologado, valor_unitario_aprovado, "
                "garantia_meses, garantia_uso, unidade_garantia, "
                "status_aprovacao",
                orc_linhas),
        _insert("cotacao",
                "id_orcamento, fornecedor, cnpj, data_cotacao, "
                "valor_unitario, prazo_dias",
                cot_linhas),
        _insert("execucao_preventiva",
                "id_plano, id_ativo, data_planejada, data_executada, "
                "uso_planejado, uso_executado, status",
                exec_linhas),
        _insert("pneu_historico",
                "numero_fogo, marca, modelo, medida, vida_atual, "
                "sulco_inicial_mm, sulco_atual_mm, id_ativo_atual, "
                "posicao_eixo, unidade_uso, uso_acumulado, "
                "km_rodado_acumulado, custo_aquisicao, custo_recapagens, "
                "status_pneu",
                pneu_linhas),
        "-- Realinha as sequencias de identidade apos os IDs explicitos.\n"
        "SELECT setval(pg_get_serial_sequence('manutencao.ativo_frota', 'id_ativo'),\n"
        "              (SELECT MAX(id_ativo) FROM manutencao.ativo_frota));\n"
        "SELECT setval(pg_get_serial_sequence('manutencao.plano_preventivo', 'id_plano'),\n"
        "              (SELECT MAX(id_plano) FROM manutencao.plano_preventivo));\n"
        "SELECT setval(pg_get_serial_sequence('manutencao.ordem_servico', 'id_os'),\n"
        "              (SELECT MAX(id_os) FROM manutencao.ordem_servico));\n"
        "SELECT setval(pg_get_serial_sequence('manutencao.orcamento_pecas_servicos', 'id_orcamento'),\n"
        "              (SELECT MAX(id_orcamento) FROM manutencao.orcamento_pecas_servicos));\n"
        "SELECT setval(pg_get_serial_sequence('manutencao.cotacao', 'id_cotacao'),\n"
        "              (SELECT MAX(id_cotacao) FROM manutencao.cotacao));\n"
        "SELECT setval(pg_get_serial_sequence('manutencao.execucao_preventiva', 'id_execucao'),\n"
        "              (SELECT MAX(id_execucao) FROM manutencao.execucao_preventiva));\n"
        "SELECT setval(pg_get_serial_sequence('manutencao.pneu_historico', 'id_pneu'),\n"
        "              (SELECT MAX(id_pneu) FROM manutencao.pneu_historico));\n\n"
        "COMMIT;\n",
    ]
    return "\n".join(partes)


def main(argv: list[str]) -> int:
    sql = gerar_sql()
    if "--stdout" in argv:
        sys.stdout.write(sql)
        return 0
    destino = (Path(__file__).resolve().parent.parent
               / "sql" / "02_seed_operacao_frota.sql")
    destino.write_text(sql, encoding="utf-8")
    print(f"Seed gravado em {destino} ({len(sql.splitlines())} linhas, "
          f"semente {SEMENTE}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
