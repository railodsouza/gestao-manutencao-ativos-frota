"""Exporta as views de KPI para o dashboard estatico e para o painel.

Le um PostgreSQL com schema+seed+views aplicados (variaveis padrao
do libpq: PGHOST, PGPORT, PGUSER, PGPASSWORD, PGDATABASE, ou
DATABASE_URL) usando o cliente ``psql`` e:

- injeta o JSON resultante em docs/index.html, entre os marcadores
  ``// DADOS_INICIO`` e ``// DADOS_FIM`` (o dashboard e HTML/CSS/JS
  puro, sem dependencia externa, pronto para o GitHub Pages);
- regenera docs/painel-kpis.svg com os numeros reais das views.

Uso:
    psql -v ON_ERROR_STOP=1 -f sql/01_schema_manutencao_ddl.sql
    psql -v ON_ERROR_STOP=1 -f sql/02_seed_operacao_frota.sql
    psql -v ON_ERROR_STOP=1 -f sql/03_views_kpi_confiabilidade.sql
    python python/gerar_dashboard.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

CONSULTA = """
SELECT json_build_object(
  'resumo', (SELECT json_build_object(
      'ativos', (SELECT count(*) FROM manutencao.ativo_frota),
      'segmentos', (SELECT count(DISTINCT segmento_codigo)
                      FROM manutencao.ativo_frota),
      'tipos_ativo', (SELECT count(DISTINCT tipo_ativo_codigo)
                        FROM manutencao.ativo_frota),
      'ordens_servico', (SELECT count(*) FROM manutencao.ordem_servico),
      'orcamentos', (SELECT count(*)
                       FROM manutencao.orcamento_pecas_servicos),
      'disponibilidade_media_pct',
          (SELECT round(avg(percentual_disponibilidade), 2)
             FROM manutencao.vw_disponibilidade_ativo),
      'ativos_na_meta_disponibilidade',
          (SELECT count(*) FROM manutencao.vw_disponibilidade_ativo
            WHERE atingiu_meta_disponibilidade),
      'pmc_geral_pct',
          (SELECT pmc_percentual FROM manutencao.vw_pmc
            WHERE codigo_ativo = 'GERAL'),
      'desvios_fora_tolerancia',
          (SELECT count(*) FROM manutencao.vw_auditoria_orcamentos
            WHERE flag_desvio AND NOT dentro_tolerancia_segmento),
      'saving_total_reais',
          (SELECT round(sum(saving_reais), 2)
             FROM manutencao.vw_auditoria_orcamentos),
      'alertas_preditivos',
          (SELECT count(*) FROM manutencao.vw_alertas_preditivos),
      'alertas_criticos',
          (SELECT count(*) FROM manutencao.vw_alertas_preditivos
            WHERE severidade = 'critica'),
      'gerado_em', CURRENT_DATE
  )),
  'segmentos', (SELECT coalesce(json_agg(row_to_json(s)
                        ORDER BY s.segmento), '[]'::json)
                  FROM manutencao.vw_confiabilidade_segmento s),
  'tipos_ativo', (SELECT coalesce(json_agg(row_to_json(t)
                        ORDER BY t.tipo_ativo), '[]'::json)
                  FROM manutencao.vw_confiabilidade_tipo_ativo t),
  'parametros_segmentos', (SELECT coalesce(json_agg(json_build_object(
        'codigo', codigo_segmento, 'nome', nome,
        'unidade', unidade_uso_predominante,
        'meta_disponibilidade', meta_disponibilidade_pct,
        'meta_pmc', meta_pmc_pct,
        'tolerancia_desvio', tolerancia_desvio_orcamento_pct,
        'horas_operacao_dia', horas_operacao_dia,
        'meta_cpk_km', meta_cpk_reais_por_km,
        'meta_cpk_hora', meta_cpk_reais_por_hora)
        ORDER BY nome), '[]'::json)
      FROM manutencao.segmento_transporte),
  'piores_disponibilidade', (SELECT coalesce(json_agg(row_to_json(d)), '[]'::json)
      FROM (SELECT codigo_ativo, segmento, tipo_ativo_codigo,
                   percentual_disponibilidade, meta_disponibilidade_pct,
                   total_horas_parado
              FROM manutencao.vw_disponibilidade_ativo
             ORDER BY percentual_disponibilidade ASC LIMIT 8) d),
  'alertas', (SELECT coalesce(json_agg(row_to_json(a)), '[]'::json)
      FROM (SELECT al.*, seg.nome AS segmento
              FROM manutencao.vw_alertas_preditivos al
              JOIN manutencao.segmento_transporte seg
                ON seg.codigo_segmento = al.segmento_codigo
             ORDER BY al.prioridade,
                      al.dias_para_vencer NULLS LAST,
                      al.variacao_mtbf_pct NULLS LAST,
                      al.excesso_cpk_pct DESC NULLS LAST,
                      al.codigo_ativo) a),
  'comparativo_geral', (SELECT row_to_json(c)
      FROM manutencao.vw_comparativo_periodo_geral c),
  'comparativo_segmentos', (SELECT coalesce(json_agg(row_to_json(c)
                        ORDER BY c.segmento), '[]'::json)
      FROM manutencao.vw_comparativo_periodo_segmento c)
);
"""


def consultar_views() -> dict:
    comando = ["psql", "-At", "-v", "ON_ERROR_STOP=1", "-c", CONSULTA]
    if os.environ.get("DATABASE_URL"):
        comando.insert(1, os.environ["DATABASE_URL"])
    resultado = subprocess.run(comando, capture_output=True, text=True)
    if resultado.returncode != 0:
        raise SystemExit(
            "Falha ao consultar as views com psql. Aplique schema, seed "
            "e views e ajuste PGHOST/PGUSER/PGDATABASE ou DATABASE_URL.\n"
            + resultado.stderr.strip()
        )
    return json.loads(resultado.stdout)


def injetar_no_dashboard(dados: dict) -> Path:
    caminho = RAIZ / "docs" / "index.html"
    html = caminho.read_text(encoding="utf-8")
    inicio = html.index("// DADOS_INICIO")
    fim = html.index("// DADOS_FIM")
    bloco = ("// DADOS_INICIO - gerado por python/gerar_dashboard.py "
             "a partir das views SQL; nao edite a mao.\n"
             "const DADOS = " + json.dumps(dados, ensure_ascii=False) + ";\n")
    caminho.write_text(html[:inicio] + bloco + html[fim:], encoding="utf-8")
    return caminho


def _fmt(valor, casas=2):
    if valor is None:
        return "-"
    return f"{float(valor):,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def gerar_painel_svg(dados: dict) -> Path:
    r = dados["resumo"]
    segmentos = dados["segmentos"]
    cartoes = [
        ("Ativos / segmentos / tipos",
         f"{r['ativos']} / {r['segmentos']} / {r['tipos_ativo']}",
         f"{r['ordens_servico']} OS em cerca de 90 dias simulados"),
        ("Disponibilidade media (30d)",
         f"{_fmt(r['disponibilidade_media_pct'])}%",
         f"{r['ativos_na_meta_disponibilidade']} de {r['ativos']} ativos na meta do segmento"),
        ("PMC geral",
         f"{_fmt(r['pmc_geral_pct'])}%",
         "preventivas conformes / vencidas"),
        ("Auditoria de orcamentos",
         f"{r['desvios_fora_tolerancia']} desvios",
         f"fora da tolerancia do segmento, de {r['orcamentos']} orcamentos"),
    ]
    partes = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720" '
        'viewBox="0 0 1280 720" font-family="Segoe UI, Arial, sans-serif">',
        '<rect width="1280" height="720" fill="#0d1b2a"/>'
        '<rect width="1280" height="8" fill="#2dd4bf"/>',
        '<text x="48" y="66" font-size="38" font-weight="bold" '
        'fill="#f0f6fa">SIGMA-Frota - KPIs de confiabilidade</text>',
        '<text x="48" y="102" font-size="20" fill="#94b2c7">Saida real das '
        'views SQL sobre o seed ficticio generalizado (todos os segmentos '
        'e tipos de ativo)</text>',
    ]
    x = 48
    for titulo, valor, detalhe in cartoes:
        partes.append(
            f'<rect x="{x}" y="128" width="281" height="140" rx="16" fill="#162a3f"/>'
            f'<rect x="{x}" y="128" width="281" height="6" fill="#2dd4bf"/>'
            f'<text x="{x + 20}" y="166" font-size="16" fill="#94b2c7">{titulo}</text>'
            f'<text x="{x + 20}" y="212" font-size="34" font-weight="bold" '
            f'fill="#f0f6fa">{valor}</text>'
            f'<text x="{x + 20}" y="244" font-size="14" fill="#94b2c7">{detalhe}</text>'
        )
        x += 301
    partes.append(
        '<text x="48" y="322" font-size="22" font-weight="bold" '
        'fill="#f0f6fa">Disponibilidade media por segmento (30 dias) x meta</text>'
    )
    y = 348
    for s in segmentos:
        disp = float(s["disponibilidade_media_pct"] or 0)
        meta = float(s["meta_disponibilidade_pct"])
        largura = max(0.0, min(disp, 100.0)) / 100 * 620
        x_meta = 380 + meta / 100 * 620
        cor = "#2dd4bf" if disp >= meta else "#f59e0b"
        partes.append(
            f'<text x="48" y="{y + 15}" font-size="15" fill="#d7e6f2">'
            f'{s["segmento"]}</text>'
            f'<rect x="380" y="{y}" width="620" height="18" rx="4" fill="#162a3f"/>'
            f'<rect x="380" y="{y}" width="{largura:.0f}" height="18" rx="4" '
            f'fill="{cor}"/>'
            f'<line x1="{x_meta:.0f}" y1="{y - 3}" x2="{x_meta:.0f}" '
            f'y2="{y + 21}" stroke="#f0f6fa" stroke-width="2"/>'
            f'<text x="1016" y="{y + 15}" font-size="15" fill="#d7e6f2">'
            f'{_fmt(disp)}% (meta {_fmt(meta, 0)}%)</text>'
        )
        y += 28
    partes.append(
        '<text x="48" y="700" font-size="14" fill="#647d92">Dados ficticios '
        'do seed reprodutivel (python/gerar_seed.py). Painel gerado por '
        'python/gerar_dashboard.py.</text></svg>'
    )
    caminho = RAIZ / "docs" / "painel-kpis.svg"
    caminho.write_text("\n".join(partes) + "\n", encoding="utf-8")
    return caminho


def main() -> int:
    dados = consultar_views()
    dashboard = injetar_no_dashboard(dados)
    painel = gerar_painel_svg(dados)
    print(f"Dashboard atualizado: {dashboard}")
    print(f"Painel atualizado: {painel}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
