"""Testes do motor de auditoria, garantia e TCO (somente stdlib).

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
    ComponentesTCO,
    ItemOrcamento,
    auditar_orcamentos,
    calcular_tco,
    verificar_garantia,
)


class TestAuditoriaOrcamentos(unittest.TestCase):
    def test_conforme_quando_aprovado_igual_menor_cotacao(self):
        [r] = auditar_orcamentos([
            ItemOrcamento("Mao de obra (hora)", 8, "120.00",
                          ["150.00", "120.00", "130.00"]),
        ])
        self.assertEqual(r.status, "conforme")
        self.assertFalse(r.alerta)
        self.assertEqual(r.menor_cotacao, Decimal("120.00"))
        self.assertEqual(r.desvio_total, Decimal("0.00"))
        self.assertEqual(r.saving_total, Decimal("0.00"))

    def test_conforme_quando_aprovado_abaixo_menor_cotacao(self):
        [r] = auditar_orcamentos([
            ItemOrcamento("Filtro separador", 1, "170.00", ["180.00", "175.00"]),
        ])
        self.assertEqual(r.status, "conforme")
        self.assertEqual(r.saving_total, Decimal("5.00"))

    def test_desvio_acima_menor_cotacao(self):
        # Aprovado 4.300 com menor cotacao 4.200: desvio de 100, saving -100.
        [r] = auditar_orcamentos([
            ItemOrcamento("Kit bico injetor", 1, "4300.00",
                          ["4500.00", "4200.00", "4350.00"]),
        ])
        self.assertEqual(r.status, "desvio_acima_menor_cotacao")
        self.assertTrue(r.alerta)
        self.assertEqual(r.desvio_unitario, Decimal("100.00"))
        self.assertEqual(r.desvio_total, Decimal("100.00"))
        self.assertEqual(r.saving_total, Decimal("-100.00"))

    def test_desvio_multiplica_pela_quantidade(self):
        [r] = auditar_orcamentos([
            ItemOrcamento("Pastilhas de freio", 2, "450.00",
                          ["450.00", "420.00", "460.00"]),
        ])
        self.assertEqual(r.desvio_total, Decimal("60.00"))

    def test_sem_cotacao_gera_alerta(self):
        [r] = auditar_orcamentos([ItemOrcamento("Compra emergencial", 1, "900", [])])
        self.assertEqual(r.status, "sem_cotacao")
        self.assertTrue(r.alerta)
        self.assertIsNone(r.menor_cotacao)
        self.assertIsNone(r.desvio_total)

    def test_valores_invalidos_levantam_value_error(self):
        casos = [
            ItemOrcamento("Qtd zero", 0, "100", ["100"]),
            ItemOrcamento("Aprovado zero", 1, "0", ["100"]),
            ItemOrcamento("Cotacao negativa", 1, "100", ["-5"]),
            ItemOrcamento("Cotacao zero", 1, "100", ["0"]),
        ]
        for item in casos:
            with self.subTest(item=item.descricao):
                with self.assertRaises(ValueError):
                    auditar_orcamentos([item])


class TestGarantia(unittest.TestCase):
    def test_dentro_da_garantia_por_data_e_km(self):
        r = verificar_garantia(date(2026, 1, 10), 196000,
                               date(2026, 6, 10), 210000,
                               garantia_meses=12, garantia_km=50000)
        self.assertTrue(r.dentro_garantia)
        self.assertTrue(bool(r))
        self.assertFalse(r.vencida_por_data)
        self.assertFalse(r.vencida_por_km)
        self.assertEqual(r.data_limite, date(2027, 1, 10))
        self.assertEqual(r.km_restante_garantia, Decimal("36000"))

    def test_vencida_por_data_mesmo_com_km_sobrando(self):
        r = verificar_garantia(date(2025, 1, 10), 100000,
                               date(2026, 2, 1), 110000,
                               garantia_meses=12, garantia_km=50000)
        self.assertFalse(r.dentro_garantia)
        self.assertTrue(r.vencida_por_data)
        self.assertFalse(r.vencida_por_km)

    def test_vencida_por_km_mesmo_dentro_do_prazo(self):
        r = verificar_garantia(date(2026, 1, 10), 100000,
                               date(2026, 3, 1), 151000,
                               garantia_meses=12, garantia_km=50000)
        self.assertFalse(r.dentro_garantia)
        self.assertFalse(r.vencida_por_data)
        self.assertTrue(r.vencida_por_km)
        self.assertEqual(r.km_restante_garantia, Decimal("-1000"))

    def test_limites_exatos_ainda_estao_dentro(self):
        r = verificar_garantia(date(2026, 1, 31), 100000,
                               date(2027, 1, 31), 150000,
                               garantia_meses=12, garantia_km=50000)
        self.assertTrue(r.dentro_garantia)

    def test_soma_de_meses_ajusta_fim_de_mes(self):
        # 31/01 + 1 mes = 28/02 (2026 nao e bissexto), nao 03/03.
        r = verificar_garantia(date(2026, 1, 31), 0,
                               date(2026, 2, 28), 0,
                               garantia_meses=1, garantia_km=1000)
        self.assertEqual(r.data_limite, date(2026, 2, 28))
        self.assertTrue(r.dentro_garantia)

    def test_garantia_zero_so_vale_na_compra(self):
        r = verificar_garantia(date(2026, 1, 10), 100000,
                               date(2026, 1, 11), 100000,
                               garantia_meses=0, garantia_km=0)
        self.assertFalse(r.dentro_garantia)
        self.assertTrue(r.vencida_por_data)

    def test_entradas_invalidas_levantam_value_error(self):
        with self.assertRaises(ValueError):  # hodometro regrediu
            verificar_garantia(date(2026, 1, 10), 100000,
                               date(2026, 2, 1), 99000, 12, 50000)
        with self.assertRaises(ValueError):  # data atual antes da compra
            verificar_garantia(date(2026, 2, 1), 100000,
                               date(2026, 1, 10), 100000, 12, 50000)
        with self.assertRaises(ValueError):  # garantia negativa
            verificar_garantia(date(2026, 1, 10), 100000,
                               date(2026, 2, 1), 100000, -1, 50000)


class TestTCO(unittest.TestCase):
    def test_tco_por_componentes(self):
        r = calcular_tco(
            ComponentesTCO(depreciacao="45000", manutencao="18000",
                           pneus="9000", combustivel="62000", outros="3000"),
            km_rodado=115000,
        )
        self.assertEqual(r.custo_total, Decimal("137000"))
        self.assertEqual(r.tco_por_km, Decimal("137000") / Decimal("115000"))

    def test_tco_sem_componente_outros(self):
        r = calcular_tco(ComponentesTCO(manutencao="1000"), km_rodado=1000)
        self.assertEqual(r.tco_por_km, Decimal("1"))

    def test_km_zero_ou_negativo_levanta_value_error(self):
        for km in (0, -100):
            with self.subTest(km=km):
                with self.assertRaises(ValueError):
                    calcular_tco(ComponentesTCO(manutencao="100"), km_rodado=km)

    def test_custo_negativo_levanta_value_error(self):
        with self.assertRaises(ValueError):
            calcular_tco(ComponentesTCO(pneus="-1"), km_rodado=1000)


if __name__ == "__main__":
    unittest.main()
