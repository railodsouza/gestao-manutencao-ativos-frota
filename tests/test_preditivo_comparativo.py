"""Testes do alerta preditivo e do comparativo de periodo e meta.

Mesmas regras das views SQL 8 a 14. Rodar a partir da raiz:
    python -m unittest discover -s tests -v
"""

import sys
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "python"))

from auditoria_orcamentos_tco import SEGMENTOS  # noqa: E402
from preditivo_comparativo import (  # noqa: E402
    AlertaPreditivo,
    avaliar_cpk,
    avaliar_queda_mtbf,
    classificar_preventiva,
    comparativo_periodo,
    ordenar_alertas,
    projetar_proxima_preventiva,
    semaforo_meta,
    semaforo_variacao,
    uso_medio_diario,
)

HOJE = date(2026, 12, 31)


class TestUsoMedioDiario(unittest.TestCase):
    def test_media_simples_km(self):
        self.assertEqual(uso_medio_diario(10000, 7000, 30), Decimal("100"))

    def test_horas_limitado_a_24_por_dia(self):
        self.assertEqual(
            uso_medio_diario(7260, 6000, 30, "horas"), Decimal("24"))

    def test_sem_avanco_retorna_none(self):
        self.assertIsNone(uso_medio_diario(7000, 7000, 30))
        self.assertIsNone(uso_medio_diario(6900, 7000, 30))

    def test_janela_menor_que_um_dia_usa_um_dia(self):
        self.assertEqual(uso_medio_diario(1050, 1000, "0.5"), Decimal("50"))

    def test_entradas_invalidas(self):
        with self.assertRaises(ValueError):
            uso_medio_diario(100, 0, 0)
        with self.assertRaises(ValueError):
            uso_medio_diario(-1, 0, 30)
        with self.assertRaises(ValueError):
            uso_medio_diario(100, 0, 30, "milhas")


class TestProjecaoPreventiva(unittest.TestCase):
    def _projetar(self, **kw):
        base = dict(
            data_ultima_execucao=date(2026, 11, 20),
            uso_ultima_execucao=87000, intervalo_uso=10000,
            intervalo_dias=90, uso_atual=96400,
            uso_medio_dia=Decimal("200"), data_hoje=HOJE)
        base.update(kw)
        return projetar_proxima_preventiva(**base)

    def test_vencimento_por_uso_antes_dos_dias(self):
        # Uso vence em 97.000: faltam 600 km a 200/dia = 3 dias.
        p = self._projetar()
        self.assertEqual(p.uso_vencimento, Decimal("97000"))
        self.assertEqual(p.data_projetada_uso, date(2027, 1, 3))
        self.assertEqual(p.data_vencimento, date(2027, 1, 3))
        self.assertEqual(p.dias_para_vencer, 3)
        self.assertEqual(p.criterio_vencimento, "uso")
        self.assertEqual((p.severidade, p.prioridade), ("alta", 2))

    def test_vencimento_por_dias_quando_uso_e_lento(self):
        p = self._projetar(uso_medio_dia=Decimal("10"))
        self.assertEqual(p.data_vencimento_dias, date(2027, 2, 18))
        self.assertEqual(p.criterio_vencimento, "dias")
        self.assertFalse(p.alerta)

    def test_preventiva_vencida_e_critica(self):
        p = self._projetar(uso_atual=99000)
        self.assertLess(p.dias_para_vencer, 0)
        self.assertEqual((p.severidade, p.prioridade), ("critica", 1))

    def test_sem_execucao_anterior_sem_base(self):
        p = self._projetar(data_ultima_execucao=None, uso_ultima_execucao=None)
        self.assertEqual(p.criterio_vencimento, "sem_base_projecao")
        self.assertIsNone(p.data_vencimento)
        self.assertFalse(p.alerta)

    def test_unidade_do_plano_diferente_usa_so_dias(self):
        p = self._projetar(unidade_plano="horas", unidade_ativo="km")
        self.assertIsNone(p.data_projetada_uso)
        self.assertEqual(p.criterio_vencimento, "dias")

    def test_sem_uso_medio_usa_so_dias(self):
        p = self._projetar(uso_medio_dia=None)
        self.assertEqual(p.criterio_vencimento, "dias")

    def test_classificacao_nas_fronteiras(self):
        self.assertEqual(classificar_preventiva(-1), ("critica", 1))
        self.assertEqual(classificar_preventiva(0), ("alta", 2))
        self.assertEqual(classificar_preventiva(7), ("alta", 2))
        self.assertEqual(classificar_preventiva(8), ("media", 4))
        self.assertEqual(classificar_preventiva(15), ("media", 4))
        self.assertEqual(classificar_preventiva(16), (None, None))
        self.assertEqual(classificar_preventiva(None), (None, None))


class TestQuedaMTBF(unittest.TestCase):
    def test_queda_forte_e_alta(self):
        r = avaliar_queda_mtbf("1080.86", "4598.71")
        self.assertTrue(r.alerta)
        self.assertEqual((r.severidade, r.prioridade), ("alta", 3))
        self.assertAlmostEqual(float(r.variacao_pct), -76.50, places=2)

    def test_queda_moderada_e_media(self):
        r = avaliar_queda_mtbf(7500, 10000)
        self.assertEqual(r.variacao_pct, Decimal("-25"))
        self.assertEqual((r.severidade, r.prioridade), ("media", 5))

    def test_fronteira_de_20_por_cento_alerta(self):
        self.assertTrue(avaliar_queda_mtbf(8000, 10000).alerta)
        self.assertFalse(avaliar_queda_mtbf(8001, 10000).alerta)

    def test_mtbf_subindo_nao_alerta(self):
        r = avaliar_queda_mtbf(8000, 3420)
        self.assertFalse(r.alerta)
        self.assertGreater(r.variacao_pct, 0)

    def test_sem_mtbf_em_um_periodo_nao_compara(self):
        for atual, anterior in ((None, 5000), (5000, None), (None, None)):
            r = avaliar_queda_mtbf(atual, anterior)
            self.assertFalse(r.alerta)
            self.assertIsNone(r.variacao_pct)

    def test_mtbf_invalido(self):
        with self.assertRaises(ValueError):
            avaliar_queda_mtbf(0, 5000)


class TestCPKAcimaDaMeta(unittest.TestCase):
    def test_excesso_forte_e_alta(self):
        r = avaliar_cpk("0.2306", "conteiner", "km")
        self.assertEqual(r.meta_cpk_segmento, Decimal("0.1200"))
        self.assertAlmostEqual(float(r.excesso_pct), 92.17, places=2)
        self.assertEqual((r.severidade, r.prioridade), ("alta", 3))

    def test_excesso_moderado_e_media(self):
        r = avaliar_cpk("0.1062", "granel_solido", "km")
        self.assertEqual((r.severidade, r.prioridade), ("media", 5))

    def test_na_meta_ou_abaixo_nao_alerta(self):
        self.assertFalse(avaliar_cpk("0.1200", "conteiner", "km").alerta)
        self.assertFalse(avaliar_cpk("0.0800", "carga_geral", "km").alerta)

    def test_meta_em_horas_para_empilhadeira(self):
        r = avaliar_cpk("0.9801", "carga_geral", "horas")
        self.assertEqual(r.meta_cpk_segmento, Decimal("0.8500"))
        self.assertTrue(r.alerta)

    def test_ciclos_e_sem_cpk_nao_alertam(self):
        self.assertFalse(avaliar_cpk("1.50", "veiculos_cegonha", "ciclos").alerta)
        self.assertIsNone(avaliar_cpk(None, "conteiner", "km").excesso_pct)

    def test_segmento_desconhecido(self):
        with self.assertRaises(ValueError):
            avaliar_cpk("0.10", "aereo", "km")

    def test_todos_segmentos_tem_meta_cpk(self):
        for codigo, params in SEGMENTOS.items():
            self.assertGreater(params.meta_cpk("km"), 0, codigo)
            self.assertGreater(params.meta_cpk("horas"), 0, codigo)
            self.assertIsNone(params.meta_cpk("ciclos"), codigo)


class TestOrdenacaoAlertas(unittest.TestCase):
    def test_ordem_por_urgencia(self):
        alertas = [
            AlertaPreditivo("cpk_acima_meta", "CM-008", "media", 5,
                            excesso_cpk_pct=Decimal("5.07")),
            AlertaPreditivo("preventiva_proxima", "VAN-402", "media", 4,
                            dias_para_vencer=13),
            AlertaPreditivo("mtbf_em_queda", "CM-008", "alta", 3,
                            variacao_mtbf_pct=Decimal("-76.50")),
            AlertaPreditivo("preventiva_proxima", "CRT-106", "alta", 2,
                            dias_para_vencer=0),
            AlertaPreditivo("preventiva_proxima", "GER-701", "critica", 1,
                            dias_para_vencer=-33),
            AlertaPreditivo("preventiva_proxima", "CM-005", "critica", 1,
                            dias_para_vencer=-5),
            AlertaPreditivo("cpk_acima_meta", "CRT-103", "alta", 3,
                            excesso_cpk_pct=Decimal("92.17")),
            AlertaPreditivo("mtbf_em_queda", "EMP-603", "alta", 3,
                            variacao_mtbf_pct=Decimal("-91.76")),
        ]
        ordenados = ordenar_alertas(alertas)
        self.assertEqual(
            [(a.prioridade, a.codigo_ativo, a.tipo_alerta) for a in ordenados],
            [(1, "GER-701", "preventiva_proxima"),
             (1, "CM-005", "preventiva_proxima"),
             (2, "CRT-106", "preventiva_proxima"),
             (3, "EMP-603", "mtbf_em_queda"),
             (3, "CM-008", "mtbf_em_queda"),
             (3, "CRT-103", "cpk_acima_meta"),
             (4, "VAN-402", "preventiva_proxima"),
             (5, "CM-008", "cpk_acima_meta")])


class TestComparativoPeriodo(unittest.TestCase):
    def test_variacao_em_pontos_percentuais_e_semaforo_meta(self):
        c = comparativo_periodo("92.54", "97.24", meta_pct="94")
        self.assertEqual(c.variacao_pp, Decimal("-4.70"))
        self.assertEqual(c.semaforo, "amarelo")  # 1,46 p.p. abaixo da meta

    def test_semaforo_meta_fronteiras(self):
        self.assertEqual(semaforo_meta("94", "94"), "verde")
        self.assertEqual(semaforo_meta("92.01", "94"), "amarelo")
        self.assertEqual(semaforo_meta("92", "94"), "amarelo")
        self.assertEqual(semaforo_meta("91.99", "94"), "vermelho")
        self.assertEqual(semaforo_meta(None, "94"), "sem_dados")

    def test_semaforo_variacao_fronteiras(self):
        self.assertEqual(semaforo_variacao("0"), "verde")
        self.assertEqual(semaforo_variacao("1.02"), "verde")
        self.assertEqual(semaforo_variacao("-1.52"), "amarelo")
        self.assertEqual(semaforo_variacao("-2"), "vermelho")
        self.assertEqual(semaforo_variacao(None), "sem_dados")

    def test_geral_sem_meta_usa_semaforo_da_variacao(self):
        c = comparativo_periodo("71.43", "79.49")
        self.assertEqual(c.variacao_pp, Decimal("-8.06"))
        self.assertEqual(c.semaforo, "vermelho")

    def test_sem_periodo_anterior_sem_variacao(self):
        c = comparativo_periodo("95", None, meta_pct="92")
        self.assertIsNone(c.variacao_pp)
        self.assertEqual(c.semaforo, "verde")
        c = comparativo_periodo(None, "95", meta_pct="92")
        self.assertEqual(c.semaforo, "sem_dados")

    def test_percentual_fora_da_faixa(self):
        with self.assertRaises(ValueError):
            comparativo_periodo("101", "95")
        with self.assertRaises(ValueError):
            semaforo_meta("95", "-1")


if __name__ == "__main__":
    unittest.main()
