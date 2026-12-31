"""SIGMA-FROTA - alerta preditivo e comparativo de periodo e meta.

Mesmas regras das views SQL 8 a 14 de
``sql/03_views_kpi_confiabilidade.sql``
(``vw_uso_medio_diario_ativo``, ``vw_proxima_preventiva_ativo``,
``vw_mtbf_periodos_ativo``, ``vw_cpk_ativo``,
``vw_alertas_preditivos``, ``vw_comparativo_periodo_segmento`` e
``vw_comparativo_periodo_geral``), em funcoes puras testaveis sem
banco. Somente biblioteca padrao; nenhuma funcao imprime ou altera
as entradas.

Regras do alerta preditivo (um alerta por ativo e tipo):
- Preventiva proxima: a proxima preventiva de cada plano aplicavel e
  projetada da ultima execucao executada. Vencimento por uso =
  uso_executado + intervalo_uso, convertido em data pelo uso medio
  diario do ativo; vencimento por dias = data_executada +
  intervalo_dias. Vale o primeiro que vencer. Alerta quando o plano
  mais urgente do ativo vence em ate 15 dias ou ja venceu:
  severidade critica se vencida, alta se vence em ate 7 dias, media
  entre 8 e 15 dias.
- MTBF em queda: MTBF dos ultimos 30 dias contra os 30 dias
  anteriores (media dos intervalos de uso entre falhas corretivas
  concluidas em cada janela). Alerta com queda de 20% ou mais e
  intervalo medido nos dois periodos; alta com queda de 50% ou mais.
- CPK acima da meta: CPK medio dos pneus em uso do ativo, na unidade
  principal, acima da meta de CPK do segmento para essa unidade
  (``meta_cpk_reais_por_km`` / ``meta_cpk_reais_por_hora``). Alta com
  excesso de 50% ou mais. Ativo em ciclos nao tem pneu e nao alerta.

Ordenacao por urgencia (``prioridade``): 1 preventiva vencida,
2 preventiva em ate 7 dias, 3 alerta alto de MTBF/CPK, 4 preventiva
entre 8 e 15 dias, 5 alerta medio de MTBF/CPK. Dentro da prioridade:
menor dias para vencer, maior queda de MTBF e maior excesso de CPK
primeiro.

Comparativo de periodo e meta: periodo atual (ultimos 30 dias)
contra o periodo anterior (30 dias antes), variacao em pontos
percentuais (p.p.). Semaforo do realizado contra a meta: verde
realizado >= meta; amarelo a menos de 2 p.p. abaixo da meta;
vermelho 2 p.p. ou mais abaixo; ``sem_dados`` sem base no periodo.
O semaforo geral (frota inteira, sem meta unica) le a variacao:
verde variacao >= 0 p.p.; amarelo queda menor que 2 p.p.; vermelho
queda de 2 p.p. ou mais.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Iterable, Optional, Sequence

from auditoria_orcamentos_tco import (
    Numero,
    _para_decimal,
    _validar_unidade,
    parametros_segmento,
)

# Limiares das regras (espelho das views SQL; ajuste nos dois lados).
JANELA_ALERTA_PREVENTIVA_DIAS = 15
PREVENTIVA_ALTA_DIAS = 7
QUEDA_MTBF_ALERTA_PCT = Decimal("20")
QUEDA_MTBF_ALTA_PCT = Decimal("50")
EXCESSO_CPK_ALTA_PCT = Decimal("50")
FAIXA_AMARELA_PP = Decimal("2")


# ---------------------------------------------------------------------
# Uso medio diario e projecao da proxima preventiva
# ---------------------------------------------------------------------
def uso_medio_diario(
    uso_atual: Numero,
    uso_inicio_janela: Numero,
    dias_janela: Numero,
    unidade_uso: str = "km",
) -> Optional[Decimal]:
    """Uso medio por dia estimado da janela de observacao.

    ``(uso_atual - uso_inicio_janela) / max(dias_janela, 1)``, na
    unidade do ativo. Para ativo em horas, limitado a 24 h/dia (o
    horimetro nao anda mais que o relogio). Retorna None quando o
    contador nao avancou na janela (sem base de projecao).
    """
    _validar_unidade(unidade_uso)
    atual = _para_decimal(uso_atual, "uso_atual")
    inicio = _para_decimal(uso_inicio_janela, "uso_inicio_janela")
    dias = _para_decimal(dias_janela, "dias_janela")
    if atual < 0 or inicio < 0:
        raise ValueError("contador de uso nao pode ser negativo")
    if dias <= 0:
        raise ValueError("dias_janela deve ser > 0")
    avanco = atual - inicio
    if avanco <= 0:
        return None
    medio = avanco / max(dias, Decimal("1"))
    if unidade_uso == "horas":
        medio = min(medio, Decimal("24"))
    return medio


@dataclass(frozen=True)
class ProjecaoPreventiva:
    data_vencimento: Optional[date]     # None sem base de projecao
    dias_para_vencer: Optional[int]     # negativo = ja vencida
    criterio_vencimento: str            # "uso" | "dias" | "sem_base_projecao"
    uso_vencimento: Optional[Decimal]   # contador no vencimento por uso
    data_vencimento_dias: Optional[date]
    data_projetada_uso: Optional[date]
    severidade: Optional[str]           # None fora da janela de alerta
    prioridade: Optional[int]           # None fora da janela de alerta

    @property
    def alerta(self) -> bool:
        return self.severidade is not None


def classificar_preventiva(dias_para_vencer: Optional[int]) -> tuple[Optional[str], Optional[int]]:
    """(severidade, prioridade) da preventiva; (None, None) sem alerta."""
    if dias_para_vencer is None or dias_para_vencer > JANELA_ALERTA_PREVENTIVA_DIAS:
        return None, None
    if dias_para_vencer < 0:
        return "critica", 1
    if dias_para_vencer <= PREVENTIVA_ALTA_DIAS:
        return "alta", 2
    return "media", 4


def projetar_proxima_preventiva(
    *,
    data_ultima_execucao: Optional[date],
    uso_ultima_execucao: Optional[Numero],
    intervalo_uso: Numero,
    intervalo_dias: Optional[int],
    uso_atual: Numero,
    uso_medio_dia: Optional[Numero],
    data_hoje: date,
    unidade_plano: str = "km",
    unidade_ativo: str = "km",
) -> ProjecaoPreventiva:
    """Projeta o vencimento da proxima preventiva de um plano.

    Sem execucao anterior nao ha base: retorna projecao vazia
    (``sem_base_projecao``). A projecao por uso so vale quando a
    unidade do plano e a unidade principal do ativo e ha uso medio
    diario positivo; a data projetada usa teto (CEIL) dos dias
    restantes, como na view SQL. Vence o criterio que chegar
    primeiro; empate fica com o criterio de uso.
    """
    _validar_unidade(unidade_plano)
    _validar_unidade(unidade_ativo)
    intervalo = _para_decimal(intervalo_uso, "intervalo_uso")
    if intervalo <= 0:
        raise ValueError("intervalo_uso deve ser > 0")
    if intervalo_dias is not None and intervalo_dias <= 0:
        raise ValueError("intervalo_dias deve ser > 0")
    atual = _para_decimal(uso_atual, "uso_atual")
    if atual < 0:
        raise ValueError("uso_atual nao pode ser negativo")

    if data_ultima_execucao is None or uso_ultima_execucao is None:
        return ProjecaoPreventiva(
            data_vencimento=None, dias_para_vencer=None,
            criterio_vencimento="sem_base_projecao", uso_vencimento=None,
            data_vencimento_dias=None, data_projetada_uso=None,
            severidade=None, prioridade=None)

    uso_ultima = _para_decimal(uso_ultima_execucao, "uso_ultima_execucao")
    uso_vencimento = uso_ultima + intervalo
    data_dias = (data_ultima_execucao + timedelta(days=intervalo_dias)
                 if intervalo_dias is not None else None)
    data_uso = None
    if unidade_plano == unidade_ativo and uso_medio_dia is not None:
        medio = _para_decimal(uso_medio_dia, "uso_medio_dia")
        if medio > 0:
            dias_restantes = math.ceil((uso_vencimento - atual) / medio)
            data_uso = data_hoje + timedelta(days=dias_restantes)

    candidatas = [d for d in (data_dias, data_uso) if d is not None]
    if not candidatas:
        return ProjecaoPreventiva(
            data_vencimento=None, dias_para_vencer=None,
            criterio_vencimento="sem_base_projecao",
            uso_vencimento=uso_vencimento,
            data_vencimento_dias=data_dias, data_projetada_uso=data_uso,
            severidade=None, prioridade=None)
    vencimento = min(candidatas)
    criterio = "uso" if data_uso is not None and data_uso <= vencimento else "dias"
    dias_para_vencer = (vencimento - data_hoje).days
    severidade, prioridade = classificar_preventiva(dias_para_vencer)
    return ProjecaoPreventiva(
        data_vencimento=vencimento, dias_para_vencer=dias_para_vencer,
        criterio_vencimento=criterio, uso_vencimento=uso_vencimento,
        data_vencimento_dias=data_dias, data_projetada_uso=data_uso,
        severidade=severidade, prioridade=prioridade)


# ---------------------------------------------------------------------
# MTBF em queda e CPK acima da meta
# ---------------------------------------------------------------------
@dataclass(frozen=True)
class AvaliacaoQuedaMTBF:
    mtbf_periodo_atual: Optional[Decimal]
    mtbf_periodo_anterior: Optional[Decimal]
    variacao_pct: Optional[Decimal]  # negativo = queda
    alerta: bool
    severidade: Optional[str]
    prioridade: Optional[int]


def avaliar_queda_mtbf(
    mtbf_periodo_atual: Optional[Numero],
    mtbf_periodo_anterior: Optional[Numero],
) -> AvaliacaoQuedaMTBF:
    """Compara o MTBF do periodo atual com o anterior.

    Sem MTBF em um dos periodos (sem intervalo entre falhas medido)
    nao ha comparacao nem alerta. Alerta com queda de 20% ou mais;
    severidade alta com queda de 50% ou mais.
    """
    atual = (None if mtbf_periodo_atual is None
             else _para_decimal(mtbf_periodo_atual, "mtbf_periodo_atual"))
    anterior = (None if mtbf_periodo_anterior is None
                else _para_decimal(mtbf_periodo_anterior, "mtbf_periodo_anterior"))
    if (atual is not None and atual <= 0) or (anterior is not None and anterior <= 0):
        raise ValueError("MTBF deve ser > 0 quando informado")
    if atual is None or anterior is None:
        return AvaliacaoQuedaMTBF(atual, anterior, None, False, None, None)
    variacao = (atual - anterior) / anterior * Decimal("100")
    if variacao > -QUEDA_MTBF_ALERTA_PCT:
        return AvaliacaoQuedaMTBF(atual, anterior, variacao, False, None, None)
    alta = variacao <= -QUEDA_MTBF_ALTA_PCT
    return AvaliacaoQuedaMTBF(
        atual, anterior, variacao, True,
        "alta" if alta else "media", 3 if alta else 5)


@dataclass(frozen=True)
class AvaliacaoCPK:
    cpk_medio: Optional[Decimal]
    meta_cpk_segmento: Optional[Decimal]
    excesso_pct: Optional[Decimal]  # positivo = acima da meta
    alerta: bool
    severidade: Optional[str]
    prioridade: Optional[int]


def avaliar_cpk(
    cpk_medio: Optional[Numero],
    segmento: str,
    unidade_uso: str = "km",
) -> AvaliacaoCPK:
    """CPK medio do ativo contra a meta de CPK do segmento/unidade.

    Sem CPK (ativo sem pneu em uso) ou em ciclos (sem meta) nao ha
    alerta. Alerta com CPK estritamente acima da meta; severidade
    alta com excesso de 50% ou mais.
    """
    _validar_unidade(unidade_uso)
    meta = parametros_segmento(segmento).meta_cpk(unidade_uso)
    cpk = (None if cpk_medio is None
           else _para_decimal(cpk_medio, "cpk_medio"))
    if cpk is not None and cpk <= 0:
        raise ValueError("cpk_medio deve ser > 0 quando informado")
    if cpk is None or meta is None:
        return AvaliacaoCPK(cpk, meta, None, False, None, None)
    excesso = (cpk - meta) / meta * Decimal("100")
    if cpk <= meta:
        return AvaliacaoCPK(cpk, meta, excesso, False, None, None)
    alta = excesso >= EXCESSO_CPK_ALTA_PCT
    return AvaliacaoCPK(
        cpk, meta, excesso, True,
        "alta" if alta else "media", 3 if alta else 5)


# ---------------------------------------------------------------------
# Lista de alertas ordenada por urgencia
# ---------------------------------------------------------------------
@dataclass(frozen=True)
class AlertaPreditivo:
    tipo_alerta: str  # preventiva_proxima | mtbf_em_queda | cpk_acima_meta
    codigo_ativo: str
    severidade: str   # critica | alta | media
    prioridade: int   # 1 (mais urgente) a 5
    dias_para_vencer: Optional[int] = None
    variacao_mtbf_pct: Optional[Decimal] = None
    excesso_cpk_pct: Optional[Decimal] = None


def ordenar_alertas(alertas: Iterable[AlertaPreditivo]) -> list[AlertaPreditivo]:
    """Ordena por urgencia: prioridade, dias para vencer, queda, excesso."""
    def chave(alerta: AlertaPreditivo):
        return (
            alerta.prioridade,
            alerta.dias_para_vencer is None,
            alerta.dias_para_vencer or 0,
            alerta.variacao_mtbf_pct is None,
            alerta.variacao_mtbf_pct or Decimal("0"),
            alerta.excesso_cpk_pct is None,
            -(alerta.excesso_cpk_pct or Decimal("0")),
            alerta.codigo_ativo,
            alerta.tipo_alerta,
        )
    return sorted(alertas, key=chave)


# ---------------------------------------------------------------------
# Comparativo de periodo e meta (semaforo)
# ---------------------------------------------------------------------
def semaforo_meta(realizado_pct: Optional[Numero],
                  meta_pct: Numero) -> str:
    """Semaforo do realizado contra a meta (faixa amarela de 2 p.p.)."""
    meta = _para_decimal(meta_pct, "meta_pct")
    if not (Decimal("0") <= meta <= Decimal("100")):
        raise ValueError("meta_pct deve estar entre 0 e 100")
    if realizado_pct is None:
        return "sem_dados"
    realizado = _para_decimal(realizado_pct, "realizado_pct")
    if not (Decimal("0") <= realizado <= Decimal("100")):
        raise ValueError("realizado_pct deve estar entre 0 e 100")
    if realizado >= meta:
        return "verde"
    if realizado >= meta - FAIXA_AMARELA_PP:
        return "amarelo"
    return "vermelho"


def semaforo_variacao(variacao_pp: Optional[Numero]) -> str:
    """Semaforo da variacao em p.p. (comparativo geral, sem meta unica)."""
    if variacao_pp is None:
        return "sem_dados"
    variacao = _para_decimal(variacao_pp, "variacao_pp")
    if variacao >= 0:
        return "verde"
    if variacao > -FAIXA_AMARELA_PP:
        return "amarelo"
    return "vermelho"


@dataclass(frozen=True)
class ComparativoPeriodo:
    atual_pct: Optional[Decimal]
    anterior_pct: Optional[Decimal]
    variacao_pp: Optional[Decimal]       # atual - anterior, em p.p.
    meta_pct: Optional[Decimal]
    semaforo: str  # contra a meta, ou da variacao se meta for None


def comparativo_periodo(
    atual_pct: Optional[Numero],
    anterior_pct: Optional[Numero],
    meta_pct: Optional[Numero] = None,
) -> ComparativoPeriodo:
    """Periodo atual x anterior e realizado x meta, com semaforo.

    A variacao e em pontos percentuais e so existe com os dois
    periodos medidos. Com meta, o semaforo le o realizado atual
    contra a meta; sem meta (frota inteira), le a variacao.
    """
    atual = (None if atual_pct is None
             else _para_decimal(atual_pct, "atual_pct"))
    anterior = (None if anterior_pct is None
                else _para_decimal(anterior_pct, "anterior_pct"))
    meta = (None if meta_pct is None
            else _para_decimal(meta_pct, "meta_pct"))
    for nome, valor in (("atual_pct", atual), ("anterior_pct", anterior),
                        ("meta_pct", meta)):
        if valor is not None and not (Decimal("0") <= valor <= Decimal("100")):
            raise ValueError(f"{nome} deve estar entre 0 e 100")
    variacao = (None if atual is None or anterior is None
                else atual - anterior)
    semaforo = (semaforo_meta(atual, meta) if meta is not None
                else semaforo_variacao(variacao))
    return ComparativoPeriodo(atual, anterior, variacao, meta, semaforo)


if __name__ == "__main__":
    # Exemplo executavel com dados ficticios (mesma massa do seed SQL).
    hoje = date(2026, 12, 31)
    medio = uso_medio_diario(96400, 90000, 30, "km")
    projecao = projetar_proxima_preventiva(
        data_ultima_execucao=date(2026, 11, 20), uso_ultima_execucao=87000,
        intervalo_uso=10000, intervalo_dias=90, uso_atual=96400,
        uso_medio_dia=medio, data_hoje=hoje)
    print(f"uso_medio_diario={medio} km/dia; proxima preventiva "
          f"vencimento={projecao.data_vencimento} "
          f"dias_para_vencer={projecao.dias_para_vencer} "
          f"criterio={projecao.criterio_vencimento} "
          f"severidade={projecao.severidade}")
    queda = avaliar_queda_mtbf("1080.86", "4598.71")
    print(f"MTBF atual={queda.mtbf_periodo_atual} km anterior="
          f"{queda.mtbf_periodo_anterior} km variacao={queda.variacao_pct:.2f}% "
          f"alerta={queda.alerta} severidade={queda.severidade}")
    cpk = avaliar_cpk("0.2306", "conteiner", "km")
    print(f"CPK={cpk.cpk_medio} meta={cpk.meta_cpk_segmento} "
          f"excesso={cpk.excesso_pct:.2f}% alerta={cpk.alerta} "
          f"severidade={cpk.severidade}")
    comp = comparativo_periodo("92.54", "97.24", meta_pct="94")
    print(f"disponibilidade atual={comp.atual_pct}% anterior="
          f"{comp.anterior_pct}% variacao={comp.variacao_pp} p.p. "
          f"meta={comp.meta_pct}% semaforo={comp.semaforo}")
