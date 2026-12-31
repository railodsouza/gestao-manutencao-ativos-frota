"""SIGMA-FROTA - motor de auditoria de orcamentos, garantia e TCO.

Somente biblioteca padrao do Python 3.10+ (Decimal, dataclasses,
datetime). Nenhuma funcao tem efeito colateral: nao imprime, nao le
arquivos e nao altera as entradas. Valores monetarios usam Decimal
para nao acumular erro de ponto flutuante.

Regras de negocio:
- Auditoria: o valor aprovado e comparado com a MENOR cotacao valida.
  Aprovado acima da menor cotacao e desvio (alerta). Item sem nenhuma
  cotacao tambem gera alerta (status ``sem_cotacao``).
- Garantia: a peca esta dentro da garantia somente se estiver dentro
  do prazo em meses E dentro do limite de km (o que vencer primeiro
  encerra a garantia).
- TCO: soma dos componentes de custo do periodo dividida pelo km
  rodado no mesmo periodo.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Iterable, Optional, Sequence, Tuple, Union

Numero = Union[int, float, str, Decimal]


def _para_decimal(valor: Numero, campo: str) -> Decimal:
    """Converte int/float/str/Decimal para Decimal, rejeitando bool/NaN."""
    if isinstance(valor, bool):
        raise ValueError(f"{campo}: valor booleano nao e um numero valido")
    try:
        # float passa por str() para nao importar ruido binario (0.1 etc.)
        convertido = Decimal(str(valor)) if isinstance(valor, float) else Decimal(valor)  # type: ignore[arg-type]
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"{campo}: valor numerico invalido: {valor!r}") from exc
    if convertido.is_nan() or convertido.is_infinite():
        raise ValueError(f"{campo}: valor nao finito: {valor!r}")
    return convertido


# ---------------------------------------------------------------------
# Auditoria de orcamentos
# ---------------------------------------------------------------------
@dataclass(frozen=True)
class ItemOrcamento:
    """Um item aprovado e as cotacoes recebidas para ele."""

    descricao: str
    quantidade: Numero
    valor_unitario_aprovado: Numero
    cotacoes: Sequence[Numero] = ()


@dataclass(frozen=True)
class ResultadoAuditoria:
    descricao: str
    quantidade: Decimal
    valor_unitario_aprovado: Decimal
    menor_cotacao: Optional[Decimal]      # None se nao houve cotacao
    desvio_unitario: Optional[Decimal]    # aprovado - menor cotacao
    desvio_total: Optional[Decimal]       # desvio_unitario * quantidade
    saving_total: Optional[Decimal]       # -desvio_total (negativo = sobrepreco)
    alerta: bool
    status: str  # "conforme" | "desvio_acima_menor_cotacao" | "sem_cotacao"


def auditar_orcamentos(itens: Iterable[ItemOrcamento]) -> list[ResultadoAuditoria]:
    """Audita cada item contra a menor cotacao valida recebida.

    Levanta ValueError para quantidade <= 0, valor aprovado <= 0 ou
    qualquer cotacao <= 0 (cotacao invalida nao e ignorada em silencio).
    """
    resultados: list[ResultadoAuditoria] = []
    for item in itens:
        quantidade = _para_decimal(item.quantidade, f"{item.descricao}: quantidade")
        aprovado = _para_decimal(
            item.valor_unitario_aprovado, f"{item.descricao}: valor_unitario_aprovado"
        )
        if quantidade <= 0:
            raise ValueError(f"{item.descricao}: quantidade deve ser > 0")
        if aprovado <= 0:
            raise ValueError(f"{item.descricao}: valor aprovado deve ser > 0")

        cotacoes = tuple(
            _para_decimal(c, f"{item.descricao}: cotacao") for c in item.cotacoes
        )
        if any(c <= 0 for c in cotacoes):
            raise ValueError(f"{item.descricao}: cotacao deve ser > 0")

        if not cotacoes:
            resultados.append(
                ResultadoAuditoria(
                    descricao=item.descricao,
                    quantidade=quantidade,
                    valor_unitario_aprovado=aprovado,
                    menor_cotacao=None,
                    desvio_unitario=None,
                    desvio_total=None,
                    saving_total=None,
                    alerta=True,
                    status="sem_cotacao",
                )
            )
            continue

        menor = min(cotacoes)
        desvio_unitario = aprovado - menor
        desvio_total = desvio_unitario * quantidade
        em_desvio = desvio_unitario > 0
        resultados.append(
            ResultadoAuditoria(
                descricao=item.descricao,
                quantidade=quantidade,
                valor_unitario_aprovado=aprovado,
                menor_cotacao=menor,
                desvio_unitario=desvio_unitario,
                desvio_total=desvio_total,
                saving_total=-desvio_total,
                alerta=em_desvio,
                status="desvio_acima_menor_cotacao" if em_desvio else "conforme",
            )
        )
    return resultados


# ---------------------------------------------------------------------
# Garantia de peca (prazo em meses E limite de km)
# ---------------------------------------------------------------------
@dataclass(frozen=True)
class ResultadoGarantia:
    dentro_garantia: bool
    vencida_por_data: bool
    vencida_por_km: bool
    data_limite: date
    km_rodados_desde_compra: Decimal
    km_restante_garantia: Decimal  # negativo se ja passou do limite

    def __bool__(self) -> bool:
        return self.dentro_garantia


def _somar_meses(data: date, meses: int) -> date:
    """Soma meses de calendario, ajustando o dia ao fim do mes destino."""
    total = (data.year * 12 + (data.month - 1)) + meses
    ano, mes_zero = divmod(total, 12)
    mes = mes_zero + 1
    dia = min(data.day, calendar.monthrange(ano, mes)[1])
    return date(ano, mes, dia)


def verificar_garantia(
    data_compra: date,
    km_compra: Numero,
    data_atual: date,
    km_atual: Numero,
    garantia_meses: int,
    garantia_km: Numero,
) -> ResultadoGarantia:
    """Retorna se a peca esta dentro da garantia por data E por km.

    Limites sao inclusivos: no dia exato do vencimento ou no km exato
    do limite, a garantia ainda vale. garantia_meses=0 ou
    garantia_km=0 significa sem margem naquele criterio (so vale no
    proprio dia/km da compra).
    """
    if garantia_meses < 0:
        raise ValueError("garantia_meses nao pode ser negativo")
    limite_km = _para_decimal(garantia_km, "garantia_km")
    if limite_km < 0:
        raise ValueError("garantia_km nao pode ser negativo")
    if data_atual < data_compra:
        raise ValueError("data_atual anterior a data_compra")

    km_na_compra = _para_decimal(km_compra, "km_compra")
    km_agora = _para_decimal(km_atual, "km_atual")
    if km_na_compra < 0 or km_agora < 0:
        raise ValueError("hodometro nao pode ser negativo")
    if km_agora < km_na_compra:
        raise ValueError("km_atual menor que km_compra (hodometro regrediu)")

    data_limite = _somar_meses(data_compra, garantia_meses)
    km_rodados = km_agora - km_na_compra
    vencida_por_data = data_atual > data_limite
    vencida_por_km = km_rodados > limite_km
    return ResultadoGarantia(
        dentro_garantia=not (vencida_por_data or vencida_por_km),
        vencida_por_data=vencida_por_data,
        vencida_por_km=vencida_por_km,
        data_limite=data_limite,
        km_rodados_desde_compra=km_rodados,
        km_restante_garantia=limite_km - km_rodados,
    )


# ---------------------------------------------------------------------
# TCO (Total Cost of Ownership) por km
# ---------------------------------------------------------------------
@dataclass(frozen=True)
class ComponentesTCO:
    """Custos do periodo, em reais. Todos devem ser >= 0."""

    depreciacao: Numero = Decimal("0")
    manutencao: Numero = Decimal("0")
    pneus: Numero = Decimal("0")
    combustivel: Numero = Decimal("0")
    outros: Numero = Decimal("0")


@dataclass(frozen=True)
class ResultadoTCO:
    custo_total: Decimal
    km_rodado: Decimal
    tco_por_km: Decimal
    componentes: Tuple[Tuple[str, Decimal], ...]  # (nome, valor) validados


def calcular_tco(componentes: ComponentesTCO, km_rodado: Numero) -> ResultadoTCO:
    """TCO por km = soma dos componentes / km rodado no periodo.

    Levanta ValueError se km_rodado <= 0 ou qualquer custo for negativo.
    """
    km = _para_decimal(km_rodado, "km_rodado")
    if km <= 0:
        raise ValueError("km_rodado deve ser > 0 para calcular o TCO por km")

    validados: list[Tuple[str, Decimal]] = []
    for nome in ("depreciacao", "manutencao", "pneus", "combustivel", "outros"):
        valor = _para_decimal(getattr(componentes, nome), nome)
        if valor < 0:
            raise ValueError(f"custo de {nome} nao pode ser negativo")
        validados.append((nome, valor))

    custo_total = sum((valor for _, valor in validados), Decimal("0"))
    return ResultadoTCO(
        custo_total=custo_total,
        km_rodado=km,
        tco_por_km=custo_total / km,
        componentes=tuple(validados),
    )


if __name__ == "__main__":
    # Exemplo executavel com dados ficticios (mesma massa do seed SQL).
    itens = [
        ItemOrcamento("Kit bico injetor common rail", 1, "4300.00",
                      ["4500.00", "4200.00", "4350.00"]),
        ItemOrcamento("Mao de obra de injecao (hora)", 8, "120.00",
                      ["150.00", "120.00", "130.00"]),
        ItemOrcamento("Jogo de pastilhas de freio", 2, "450.00",
                      ["450.00", "420.00", "460.00"]),
        ItemOrcamento("Item comprado sem cotacao", 1, "900.00", []),
    ]
    print("--- Auditoria de orcamentos (contra a menor cotacao) ---")
    for r in auditar_orcamentos(itens):
        print(f"{r.descricao}: status={r.status} alerta={r.alerta} "
              f"menor_cotacao={r.menor_cotacao} desvio_total={r.desvio_total}")

    print("\n--- Garantia ---")
    garantia = verificar_garantia(
        data_compra=date(2026, 1, 10), km_compra=196000,
        data_atual=date(2026, 6, 10), km_atual=210000,
        garantia_meses=12, garantia_km=50000,
    )
    print(f"dentro_garantia={garantia.dentro_garantia} "
          f"data_limite={garantia.data_limite} "
          f"km_restante={garantia.km_restante_garantia}")

    print("\n--- TCO por km ---")
    tco = calcular_tco(
        ComponentesTCO(depreciacao="45000", manutencao="18000",
                       pneus="9000", combustivel="62000", outros="3000"),
        km_rodado=115000,
    )
    print(f"custo_total=R$ {tco.custo_total} km={tco.km_rodado} "
          f"tco_por_km=R$ {tco.tco_por_km:.4f}")
