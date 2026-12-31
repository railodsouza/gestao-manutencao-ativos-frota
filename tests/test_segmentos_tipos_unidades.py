"""Testes da generalizacao: segmentos, tipos de ativo e unidades.

Cobre os 12 segmentos do transporte, os 9 tipos de ativo e as
unidades de uso km, horas e ciclos na auditoria, na garantia e no
TCO, alem da reprodutibilidade do gerador de seed.

Rodar a partir da raiz do repositorio:
    python -m unittest discover -s tests -v
"""

import sys
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "python"))

from auditoria_orcamentos_tco import (  # noqa: E402
    SEGMENTOS,
    TIPOS_ATIVO,
    ComponentesTCO,
    ItemOrcamento,
    auditar_orcamentos,
    avaliar_metas_segmento,
    calcular_tco,
    parametros_segmento,
    tipo_ativo,
    verificar_garantia_uso,
)
import gerar_seed  # noqa: E402

SEGMENTOS_ESPERADOS = {
    "carga_geral", "fracionado", "granel_solido",
    "granel_liquido_combustiveis", "refrigerado", "conteiner",
    "carga_perigosa", "veiculos_cegonha", "mudancas",
    "ecommerce_last_mile", "frota_propria", "tac_agregado",
}
TIPOS_ESPERADOS = {
    "cavalo_mecanico", "caminhao_rigido", "carreta", "implemento",
    "empilhadeira", "gerador", "unidade_refrigeracao", "van",
    "utilitario",
}


class TestCatalogos(unittest.TestCase):
    def test_todos_os_segmentos_presentes(self):
        self.assertEqual(set(SEGMENTOS), SEGMENTOS_ESPERADOS)

    def test_todos_os_tipos_de_ativo_presentes(self):
        self.assertEqual(set(TIPOS_ATIVO), TIPOS_ESPERADOS)

    def test_parametros_de_segmento_validos(self):
        for params in SEGMENTOS.values():
            with self.subTest(segmento=params.codigo):
                self.assertIn(params.unidade_uso_predominante,
                              ("km", "horas", "ciclos"))
                self.assertTrue(Decimal("0") < params.meta_disponibilidade_pct <= 100)
                self.assertTrue(Decimal("0") < params.meta_pmc_pct <= 100)
                self.assertTrue(Decimal("0") <= params.tolerancia_desvio_orcamento_pct <= 100)
                self.assertTrue(Decimal("0") < params.horas_operacao_dia <= 24)

    def test_unidades_padrao_por_tipo(self):
        self.assertEqual(tipo_ativo("empilhadeira").unidade_uso_padrao, "horas")
        self.assertEqual(tipo_ativo("gerador").unidade_uso_padrao, "horas")
        self.assertEqual(tipo_ativo("unidade_refrigeracao").unidade_uso_padrao, "horas")
        self.assertEqual(tipo_ativo("implemento").unidade_uso_padrao, "ciclos")
        self.assertEqual(tipo_ativo("van").unidade_uso_padrao, "km")
        self.assertFalse(tipo_ativo("empilhadeira").possui_placa)
        self.assertTrue(tipo_ativo("carreta").possui_placa)

    def test_refrigerado_mede_em_horas_e_perigosa_e_rigorosa(self):
        self.assertEqual(
            parametros_segmento("refrigerado").unidade_uso_predominante, "horas")
        perigosa = parametros_segmento("carga_perigosa")
        self.assertTrue(perigosa.exige_licenca_especial)
        self.assertLess(perigosa.tolerancia_desvio_orcamento_pct,
                        parametros_segmento("mudancas").tolerancia_desvio_orcamento_pct)
        self.assertGreater(perigosa.meta_pmc_pct,
                           parametros_segmento("tac_agregado").meta_pmc_pct)

    def test_codigo_desconhecido_levanta_value_error(self):
        with self.assertRaises(ValueError):
            parametros_segmento("aereo")
        with self.assertRaises(ValueError):
            tipo_ativo("aviao")


class TestAuditoriaPorSegmento(unittest.TestCase):
    def test_desvio_dentro_da_tolerancia_do_segmento_nao_alerta(self):
        # Desvio de 2,38%: dentro dos 3% da carga geral.
        [r] = auditar_orcamentos([
            ItemOrcamento("Kit injetor", 1, "4300", ["4200"],
                          segmento="carga_geral",
                          tipo_ativo_codigo="cavalo_mecanico"),
        ])
        self.assertEqual(r.status, "desvio_dentro_tolerancia_segmento")
        self.assertFalse(r.alerta)
        self.assertEqual(r.desvio_total, Decimal("100"))
        self.assertEqual(r.segmento, "carga_geral")

    def test_mesmo_desvio_alerta_em_carga_perigosa(self):
        # Tolerancia de 1%: o mesmo desvio de 2,38% alerta.
        [r] = auditar_orcamentos([
            ItemOrcamento("Kit injetor", 1, "4300", ["4200"],
                          segmento="carga_perigosa"),
        ])
        self.assertEqual(r.status, "desvio_acima_menor_cotacao")
        self.assertTrue(r.alerta)

    def test_sem_segmento_regra_estrita_original(self):
        [r] = auditar_orcamentos([
            ItemOrcamento("Kit injetor", 1, "4300", ["4200"]),
        ])
        self.assertTrue(r.alerta)
        self.assertEqual(r.tolerancia_desvio_pct, Decimal("0"))

    def test_segmento_da_chamada_e_tolerancia_explicita(self):
        item = ItemOrcamento("Compressor frigorifico", 1, "6150", ["6000"])
        [r] = auditar_orcamentos([item], segmento="refrigerado")
        self.assertTrue(r.alerta)  # 2,5% > tolerancia de 2%
        [r2] = auditar_orcamentos([item], tolerancia_desvio_pct="5")
        self.assertFalse(r2.alerta)
        self.assertEqual(r2.status, "desvio_dentro_tolerancia_segmento")

    def test_segmento_ou_tipo_invalido_levanta(self):
        with self.assertRaises(ValueError):
            auditar_orcamentos([ItemOrcamento("X", 1, "10", ["9"],
                                              segmento="maritimo")])
        with self.assertRaises(ValueError):
            auditar_orcamentos([ItemOrcamento("X", 1, "10", ["9"],
                                              tipo_ativo_codigo="trem")])


class TestGarantiaPorUnidade(unittest.TestCase):
    def test_garantia_em_horas_empilhadeira(self):
        r = verificar_garantia_uso(
            date(2026, 1, 10), 4200, date(2026, 6, 10), 5650,
            garantia_meses=12, garantia_uso=2000, unidade_uso="horas")
        self.assertTrue(r.dentro_garantia)
        self.assertEqual(r.unidade_uso, "horas")
        self.assertEqual(r.uso_restante_garantia, Decimal("550"))
        self.assertFalse(r.vencida_por_uso)

    def test_garantia_vencida_por_horas(self):
        r = verificar_garantia_uso(
            date(2026, 1, 10), 4200, date(2026, 6, 10), 6300,
            garantia_meses=12, garantia_uso=2000, unidade_uso="horas")
        self.assertFalse(r.dentro_garantia)
        self.assertTrue(r.vencida_por_uso)
        self.assertFalse(r.vencida_por_data)

    def test_garantia_em_ciclos_implemento(self):
        r = verificar_garantia_uso(
            date(2026, 1, 10), 1000, date(2026, 12, 10), 1500,
            garantia_meses=6, garantia_uso=500, unidade_uso="ciclos")
        # Uso exatamente no limite (inclusivo), mas prazo vencido.
        self.assertFalse(r.vencida_por_uso)
        self.assertTrue(r.vencida_por_data)
        self.assertFalse(r.dentro_garantia)

    def test_unidade_invalida_levanta(self):
        with self.assertRaises(ValueError):
            verificar_garantia_uso(
                date(2026, 1, 10), 0, date(2026, 2, 10), 10,
                garantia_meses=12, garantia_uso=100, unidade_uso="milhas")


class TestTCOPorUnidade(unittest.TestCase):
    def test_tco_por_hora_unidade_refrigeracao(self):
        r = calcular_tco(
            ComponentesTCO(depreciacao="9000", manutencao="6500",
                           combustivel="14000", outros="800"),
            uso_periodo=4200, segmento="refrigerado",
            tipo_ativo_codigo="unidade_refrigeracao")
        self.assertEqual(r.unidade_uso, "horas")  # veio do tipo de ativo
        self.assertEqual(r.custo_total, Decimal("30300"))
        self.assertEqual(r.tco_por_unidade_uso,
                         Decimal("30300") / Decimal("4200"))
        self.assertEqual(r.segmento, "refrigerado")

    def test_tco_por_ciclo_implemento_cegonha(self):
        r = calcular_tco(
            ComponentesTCO(depreciacao="12000", manutencao="4800",
                           seguros_e_impostos="3600"),
            uso_periodo=600, segmento="veiculos_cegonha",
            tipo_ativo_codigo="implemento")
        self.assertEqual(r.unidade_uso, "ciclos")
        self.assertEqual(r.tco_por_unidade_uso, Decimal("34"))

    def test_tco_km_classico_continua_igual(self):
        r = calcular_tco(ComponentesTCO(manutencao="1000"), km_rodado=1000)
        self.assertEqual(r.unidade_uso, "km")
        self.assertEqual(r.tco_por_km, Decimal("1"))
        self.assertEqual(r.km_rodado, Decimal("1000"))

    def test_unidade_vem_do_segmento_sem_tipo(self):
        r = calcular_tco(ComponentesTCO(manutencao="500"),
                         uso_periodo=100, segmento="refrigerado")
        self.assertEqual(r.unidade_uso, "horas")

    def test_entradas_invalidas_levantam(self):
        with self.assertRaises(ValueError):  # uso zero
            calcular_tco(ComponentesTCO(manutencao="1"), uso_periodo=0,
                         unidade_uso="horas")
        with self.assertRaises(ValueError):  # os dois usos
            calcular_tco(ComponentesTCO(manutencao="1"), km_rodado=10,
                         uso_periodo=10)
        with self.assertRaises(ValueError):  # nenhum uso
            calcular_tco(ComponentesTCO(manutencao="1"))
        with self.assertRaises(ValueError):  # segmento invalido
            calcular_tco(ComponentesTCO(manutencao="1"), uso_periodo=10,
                         segmento="ferroviario")
        with self.assertRaises(ValueError):  # unidade invalida
            calcular_tco(ComponentesTCO(manutencao="1"), uso_periodo=10,
                         unidade_uso="litros")


class TestMetasSegmento(unittest.TestCase):
    def test_atinge_disponibilidade_mas_nao_pmc(self):
        r = avaliar_metas_segmento("carga_perigosa", "96.10", "94.00")
        self.assertTrue(r.atingiu_meta_disponibilidade)
        self.assertFalse(r.atingiu_meta_pmc)

    def test_pmc_opcional(self):
        r = avaliar_metas_segmento("ecommerce_last_mile", "90")
        self.assertFalse(r.atingiu_meta_disponibilidade)
        self.assertIsNone(r.atingiu_meta_pmc)

    def test_percentual_fora_da_faixa_levanta(self):
        with self.assertRaises(ValueError):
            avaliar_metas_segmento("carga_geral", "101")
        with self.assertRaises(ValueError):
            avaliar_metas_segmento("carga_geral", "90", "-1")


class TestGeradorSeed(unittest.TestCase):
    def test_seed_reprodutivel(self):
        self.assertEqual(gerar_seed.gerar_sql(), gerar_seed.gerar_sql())

    def test_seed_cobre_segmentos_tipos_e_unidades(self):
        sql = gerar_seed.gerar_sql()
        for segmento in SEGMENTOS_ESPERADOS:
            self.assertIn(f"'{segmento}'", sql)
        for tipo in TIPOS_ESPERADOS:
            self.assertIn(f"'{tipo}'", sql)
        for unidade in ("'km'", "'horas'", "'ciclos'"):
            self.assertIn(unidade, sql)

    def test_seed_mantem_ancora_mtbf_ativo_2(self):
        sql = gerar_seed.gerar_sql()
        self.assertIn("196000", sql)
        self.assertIn("204000", sql)
        self.assertIn("OS-0002", sql)
        self.assertIn("OS-0003", sql)

    def test_cnpj_ficticio_tem_digitos_validos(self):
        # Mesma regra do manutencao.valida_cnpj (modulo 11).
        for _nome, base8 in gerar_seed.FORNECEDORES:
            cnpj = gerar_seed.cnpj_ficticio(base8)
            digitos = "".join(c for c in cnpj if c.isdigit())
            self.assertEqual(len(digitos), 14)
            pesos = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
            for pos in (12, 13):
                soma = sum(int(digitos[i]) * pesos[i + 13 - pos]
                           for i in range(pos))
                resto = soma % 11
                esperado = 0 if resto < 2 else 11 - resto
                self.assertEqual(int(digitos[pos]), esperado)


if __name__ == "__main__":
    unittest.main()
