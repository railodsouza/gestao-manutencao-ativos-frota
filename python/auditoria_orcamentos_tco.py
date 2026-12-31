"""SIGMA-FROTA - motor de auditoria de orcamentos, garantia e TCO.

Generalizado para todos os tipos e segmentos do transporte: os
parametros de gestao (unidade de uso predominante, metas de
disponibilidade/PMC, tolerancia de desvio de orcamento e jornada
operacional) vivem em ``SEGMENTOS``, espelhando a tabela
``manutencao.segmento_transporte`` do SQL, e os tipos de ativo em
``TIPOS_ATIVO``, espelhando ``manutencao.tipo_ativo_ref``. Auditoria,
garantia e TCO aceitam segmento/tipo/unidade e funcionam em km,
horas ou ciclos.

Somente biblioteca padrao do Python 3.10+ (Decimal, dataclasses,
datetime). Nenhuma funcao tem efeito colateral: nao imprime, nao le
arquivos e nao altera as entradas. Valores monetarios usam Decimal
para nao acumular erro de ponto flutuante.

Regras de negocio:
- Auditoria: o valor aprovado e comparado com a MENOR cotacao valida.
  Aprovado acima da menor cotacao e desvio. Com segmento informado,
  desvio percentual dentro da tolerancia do segmento nao gera alerta
  (status ``desvio_dentro_tolerancia_segmento``); sem segmento, a
  tolerancia padrao e zero e qualquer desvio alerta. Item sem
  nenhuma cotacao tambem gera alerta (status ``sem_cotacao``).
- Garantia: a peca esta dentro da garantia somente se estiver dentro
  do prazo em meses E dentro do limite de uso (km, horas ou ciclos);
  o que vencer primeiro encerra a garantia.
- TCO: soma dos componentes de custo do periodo dividida pelo uso
  do mesmo periodo, na unidade do ativo (R$/km, R$/hora ou
  R$/ciclo).
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Iterable, Mapping, Optional, Sequence, Tuple, Union

Numero = Union[int, float, str, Decimal]

UNIDADES_USO = ("km", "horas", "ciclos")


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


def _validar_unidade(unidade: str) -> str:
    if unidade not in UNIDADES_USO:
        raise ValueError(
            f"unidade de uso invalida: {unidade!r} (esperado uma de {UNIDADES_USO})"
        )
    return unidade


# ---------------------------------------------------------------------
# Parametros por segmento e por tipo de ativo (espelho do SQL).
# Para calibrar a operacao, ajuste aqui e na tabela
# manutencao.segmento_transporte / tipo_ativo_ref.
# ---------------------------------------------------------------------
@dataclass(frozen=True)
class ParametrosSegmento:
    codigo: str
    nome: str
    unidade_uso_predominante: str
    meta_disponibilidade_pct: Decimal
    meta_pmc_pct: Decimal
    tolerancia_desvio_orcamento_pct: Decimal
    horas_operacao_dia: Decimal
    exige_licenca_especial: bool = False
    # Meta de CPK do segmento em R$/km e R$/hora (espelho de
    # meta_cpk_reais_por_km / meta_cpk_reais_por_hora no SQL): as duas
    # porque um mesmo segmento mistura veiculo em km com
    # empilhadeira em horas. Ativo em ciclos nao tem pneu.
    meta_cpk_reais_por_km: Decimal = Decimal("0.1000")
    meta_cpk_reais_por_hora: Decimal = Decimal("0.8500")

    def meta_cpk(self, unidade_uso: str) -> Optional[Decimal]:
        """Meta de CPK do segmento para a unidade; None em ciclos."""
        _validar_unidade(unidade_uso)
        if unidade_uso == "km":
            return self.meta_cpk_reais_por_km
        if unidade_uso == "horas":
            return self.meta_cpk_reais_por_hora
        return None


def _segmento(codigo, nome, unidade, meta_disp, meta_pmc, tolerancia,
              horas_dia, licenca=False, meta_cpk_km="0.1000",
              meta_cpk_hora="0.8500"):
    return ParametrosSegmento(
        codigo=codigo, nome=nome, unidade_uso_predominante=unidade,
        meta_disponibilidade_pct=Decimal(meta_disp),
        meta_pmc_pct=Decimal(meta_pmc),
        tolerancia_desvio_orcamento_pct=Decimal(tolerancia),
        horas_operacao_dia=Decimal(horas_dia),
        exige_licenca_especial=licenca,
        meta_cpk_reais_por_km=Decimal(meta_cpk_km),
        meta_cpk_reais_por_hora=Decimal(meta_cpk_hora),
    )


SEGMENTOS: Mapping[str, ParametrosSegmento] = {
    s.codigo: s
    for s in (
        _segmento("carga_geral", "Carga geral", "km", "92", "90", "3", "24", meta_cpk_km="0.0900"),
        _segmento("fracionado", "Fracionado", "km", "93", "92", "3", "18", meta_cpk_km="0.0600"),
        _segmento("granel_solido", "Granel solido", "km", "90", "88", "4", "24", meta_cpk_km="0.1000"),
        _segmento("granel_liquido_combustiveis", "Granel liquido e combustiveis",
                  "km", "94", "95", "2", "24", licenca=True, meta_cpk_km="0.1000"),
        _segmento("refrigerado", "Refrigerado", "horas", "95", "95", "2", "24", meta_cpk_km="0.0750"),
        _segmento("conteiner", "Conteiner", "km", "91", "90", "3", "20", meta_cpk_km="0.1200"),
        _segmento("carga_perigosa", "Carga perigosa", "km", "95", "97", "1", "24",
                  licenca=True, meta_cpk_km="0.1000"),
        _segmento("veiculos_cegonha", "Veiculos (cegonha)", "km", "92", "90", "3", "20", meta_cpk_km="0.0900"),
        _segmento("mudancas", "Mudancas", "km", "90", "85", "5", "12", meta_cpk_km="0.0600"),
        _segmento("ecommerce_last_mile", "E-commerce / last mile", "km", "94", "92", "3", "14", meta_cpk_km="0.0500"),
        _segmento("frota_propria", "Frota propria", "km", "93", "90", "3", "16", meta_cpk_km="0.0600"),
        _segmento("tac_agregado", "TAC / agregado", "km", "90", "85", "5", "24", meta_cpk_km="0.1000"),
    )
}


@dataclass(frozen=True)
class TipoAtivo:
    codigo: str
    nome: str
    unidade_uso_padrao: str
    possui_placa: bool = True
    possui_pneus: bool = True


TIPOS_ATIVO: Mapping[str, TipoAtivo] = {
    t.codigo: t
    for t in (
        TipoAtivo("cavalo_mecanico", "Cavalo mecanico", "km"),
        TipoAtivo("caminhao_rigido", "Caminhao rigido", "km"),
        TipoAtivo("carreta", "Carreta / semirreboque", "km"),
        TipoAtivo("implemento", "Implemento", "ciclos",
                  possui_placa=False, possui_pneus=False),
        TipoAtivo("empilhadeira", "Empilhadeira", "horas", possui_placa=False),
        TipoAtivo("gerador", "Gerador", "horas",
                  possui_placa=False, possui_pneus=False),
        TipoAtivo("unidade_refrigeracao", "Unidade de refrigeracao", "horas",
                  possui_placa=False, possui_pneus=False),
        TipoAtivo("van", "Van / furgao", "km"),
        TipoAtivo("utilitario", "Utilitario / pickup", "km"),
    )
}


def parametros_segmento(codigo: str) -> ParametrosSegmento:
    """Parametros do segmento; ValueError para codigo desconhecido."""
    try:
        return SEGMENTOS[codigo]
    except KeyError:
        raise ValueError(
            f"segmento desconhecido: {codigo!r} "
            f"(esperado um de {sorted(SEGMENTOS)})"
        ) from None


def tipo_ativo(codigo: str) -> TipoAtivo:
    """Tipo de ativo; ValueError para codigo desconhecido."""
    try:
        return TIPOS_ATIVO[codigo]
    except KeyError:
        raise ValueError(
            f"tipo de ativo desconhecido: {codigo!r} "
            f"(esperado um de {sorted(TIPOS_ATIVO)})"
        ) from None


@dataclass(frozen=True)
class ResultadoMetas:
    segmento: str
    disponibilidade_pct: Decimal
    meta_disponibilidade_pct: Decimal
    atingiu_meta_disponibilidade: bool
    pmc_pct: Optional[Decimal]
    meta_pmc_pct: Decimal
    atingiu_meta_pmc: Optional[bool]  # None quando o PMC nao foi informado


def avaliar_metas_segmento(
    segmento: str,
    disponibilidade_pct: Numero,
    pmc_pct: Optional[Numero] = None,
) -> ResultadoMetas:
    """Compara disponibilidade e PMC realizados com as metas do segmento."""
    params = parametros_segmento(segmento)
    disp = _para_decimal(disponibilidade_pct, "disponibilidade_pct")
    if not (Decimal("0") <= disp <= Decimal("100")):
        raise ValueError("disponibilidade_pct deve estar entre 0 e 100")
    pmc = None
    if pmc_pct is not None:
        pmc = _para_decimal(pmc_pct, "pmc_pct")
        if not (Decimal("0") <= pmc <= Decimal("100")):
            raise ValueError("pmc_pct deve estar entre 0 e 100")
    return ResultadoMetas(
        segmento=params.codigo,
        disponibilidade_pct=disp,
        meta_disponibilidade_pct=params.meta_disponibilidade_pct,
        atingiu_meta_disponibilidade=disp >= params.meta_disponibilidade_pct,
        pmc_pct=pmc,
        meta_pmc_pct=params.meta_pmc_pct,
        atingiu_meta_pmc=None if pmc is None else pmc >= params.meta_pmc_pct,
    )


# ---------------------------------------------------------------------
# Auditoria de orcamentos
# ---------------------------------------------------------------------
@dataclass(frozen=True)
class ItemOrcamento:
    """Um item aprovado e as cotacoes recebidas para ele.

    ``segmento`` e ``tipo_ativo_codigo`` sao opcionais: quando o
    segmento e informado (no item ou na chamada), a tolerancia de
    desvio do segmento decide se o desvio gera alerta.
    """

    descricao: str
    quantidade: Numero
    valor_unitario_aprovado: Numero
    cotacoes: Sequence[Numero] = ()
    segmento: Optional[str] = None
    tipo_ativo_codigo: Optional[str] = None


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
    # "conforme" | "desvio_dentro_tolerancia_segmento"
    # | "desvio_acima_menor_cotacao" | "sem_cotacao"
    status: str
    segmento: Optional[str] = None
    tipo_ativo_codigo: Optional[str] = None
    desvio_percentual: Optional[Decimal] = None  # sobre a menor cotacao
    tolerancia_desvio_pct: Decimal = Decimal("0")


def auditar_orcamentos(
    itens: Iterable[ItemOrcamento],
    segmento: Optional[str] = None,
    tolerancia_desvio_pct: Optional[Numero] = None,
) -> list[ResultadoAuditoria]:
    """Audita cada item contra a menor cotacao valida recebida.

    A tolerancia de desvio vem, nesta ordem: parametro
    ``tolerancia_desvio_pct`` da chamada, segmento do item, segmento
    da chamada, ou zero (regra estrita original). Desvio percentual
    acima da tolerancia gera alerta; desvio positivo dentro da
    tolerancia nao alerta, mas continua visivel no status.

    Levanta ValueError para quantidade <= 0, valor aprovado <= 0,
    qualquer cotacao <= 0, segmento/tipo desconhecido ou tolerancia
    negativa.
    """
    params_chamada = parametros_segmento(segmento) if segmento else None
    tolerancia_chamada = None
    if tolerancia_desvio_pct is not None:
        tolerancia_chamada = _para_decimal(
            tolerancia_desvio_pct, "tolerancia_desvio_pct")
        if tolerancia_chamada < 0:
            raise ValueError("tolerancia_desvio_pct nao pode ser negativa")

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
        if item.tipo_ativo_codigo is not None:
            tipo_ativo(item.tipo_ativo_codigo)  # valida o codigo

        codigo_segmento = item.segmento or (params_chamada.codigo if params_chamada else None)
        if tolerancia_chamada is not None:
            tolerancia = tolerancia_chamada
        elif codigo_segmento is not None:
            tolerancia = parametros_segmento(codigo_segmento).tolerancia_desvio_orcamento_pct
        else:
            tolerancia = Decimal("0")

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
                    segmento=codigo_segmento,
                    tipo_ativo_codigo=item.tipo_ativo_codigo,
                    tolerancia_desvio_pct=tolerancia,
                )
            )
            continue

        menor = min(cotacoes)
        desvio_unitario = aprovado - menor
        desvio_total = desvio_unitario * quantidade
        desvio_pct = desvio_unitario / menor * Decimal("100")
        if desvio_unitario <= 0:
            status, alerta = "conforme", False
        elif desvio_pct <= tolerancia:
            status, alerta = "desvio_dentro_tolerancia_segmento", False
        else:
            status, alerta = "desvio_acima_menor_cotacao", True
        resultados.append(
            ResultadoAuditoria(
                descricao=item.descricao,
                quantidade=quantidade,
                valor_unitario_aprovado=aprovado,
                menor_cotacao=menor,
                desvio_unitario=desvio_unitario,
                desvio_total=desvio_total,
                saving_total=-desvio_total,
                alerta=alerta,
                status=status,
                segmento=codigo_segmento,
                tipo_ativo_codigo=item.tipo_ativo_codigo,
                desvio_percentual=desvio_pct,
                tolerancia_desvio_pct=tolerancia,
            )
        )
    return resultados


# ---------------------------------------------------------------------
# Garantia de peca (prazo em meses E limite de uso: km/horas/ciclos)
# ---------------------------------------------------------------------
@dataclass(frozen=True)
class ResultadoGarantia:
    dentro_garantia: bool
    vencida_por_data: bool
    vencida_por_km: bool
    data_limite: date
    km_rodados_desde_compra: Decimal
    km_restante_garantia: Decimal  # negativo se ja passou do limite
    unidade_uso: str = "km"

    # Nomes genericos na unidade do ativo (horas, ciclos ou km).
    @property
    def vencida_por_uso(self) -> bool:
        return self.vencida_por_km

    @property
    def uso_desde_compra(self) -> Decimal:
        return self.km_rodados_desde_compra

    @property
    def uso_restante_garantia(self) -> Decimal:
        return self.km_restante_garantia

    def __bool__(self) -> bool:
        return self.dentro_garantia


def _somar_meses(data: date, meses: int) -> date:
    """Soma meses de calendario, ajustando o dia ao fim do mes destino."""
    total = (data.year * 12 + (data.month - 1)) + meses
    ano, mes_zero = divmod(total, 12)
    mes = mes_zero + 1
    dia = min(data.day, calendar.monthrange(ano, mes)[1])
    return date(ano, mes, dia)


def verificar_garantia_uso(
    data_compra: date,
    uso_compra: Numero,
    data_atual: date,
    uso_atual: Numero,
    garantia_meses: int,
    garantia_uso: Numero,
    unidade_uso: str = "km",
) -> ResultadoGarantia:
    """Garantia por data E por uso, na unidade do ativo.

    Limites sao inclusivos: no dia exato do vencimento ou no uso
    exato do limite, a garantia ainda vale. garantia_meses=0 ou
    garantia_uso=0 significa sem margem naquele criterio (so vale no
    proprio dia/uso da compra).
    """
    _validar_unidade(unidade_uso)
    if garantia_meses < 0:
        raise ValueError("garantia_meses nao pode ser negativo")
    limite_uso = _para_decimal(garantia_uso, "garantia_uso")
    if limite_uso < 0:
        raise ValueError("garantia_uso nao pode ser negativa")
    if data_atual < data_compra:
        raise ValueError("data_atual anterior a data_compra")

    uso_na_compra = _para_decimal(uso_compra, "uso_compra")
    uso_agora = _para_decimal(uso_atual, "uso_atual")
    if uso_na_compra < 0 or uso_agora < 0:
        raise ValueError(f"contador de uso ({unidade_uso}) nao pode ser negativo")
    if uso_agora < uso_na_compra:
        raise ValueError("uso_atual menor que uso_compra (contador regrediu)")

    data_limite = _somar_meses(data_compra, garantia_meses)
    uso_desde = uso_agora - uso_na_compra
    vencida_por_data = data_atual > data_limite
    vencida_por_uso = uso_desde > limite_uso
    return ResultadoGarantia(
        dentro_garantia=not (vencida_por_data or vencida_por_uso),
        vencida_por_data=vencida_por_data,
        vencida_por_km=vencida_por_uso,
        data_limite=data_limite,
        km_rodados_desde_compra=uso_desde,
        km_restante_garantia=limite_uso - uso_desde,
        unidade_uso=unidade_uso,
    )


def verificar_garantia(
    data_compra: date,
    km_compra: Numero,
    data_atual: date,
    km_atual: Numero,
    garantia_meses: int,
    garantia_km: Numero,
) -> ResultadoGarantia:
    """Garantia classica em km; ver verificar_garantia_uso p/ horas/ciclos."""
    return verificar_garantia_uso(
        data_compra, km_compra, data_atual, km_atual,
        garantia_meses, garantia_km, unidade_uso="km",
    )


# ---------------------------------------------------------------------
# TCO (Total Cost of Ownership) por unidade de uso
# ---------------------------------------------------------------------
@dataclass(frozen=True)
class ComponentesTCO:
    """Custos do periodo, em reais. Todos devem ser >= 0.

    ``combustivel`` cobre diesel/gasolina e, para gerador e
    empilhadeira eletrica, a energia; ``seguros_e_impostos`` cobre
    seguro, IPVA/licenciamento e taxas do segmento.
    """

    depreciacao: Numero = Decimal("0")
    manutencao: Numero = Decimal("0")
    pneus: Numero = Decimal("0")
    combustivel: Numero = Decimal("0")
    seguros_e_impostos: Numero = Decimal("0")
    outros: Numero = Decimal("0")


@dataclass(frozen=True)
class ResultadoTCO:
    custo_total: Decimal
    km_rodado: Decimal          # uso do periodo, na unidade_uso
    tco_por_km: Decimal         # custo por unidade de uso
    componentes: Tuple[Tuple[str, Decimal], ...]  # (nome, valor) validados
    unidade_uso: str = "km"
    segmento: Optional[str] = None
    tipo_ativo_codigo: Optional[str] = None

    @property
    def uso_periodo(self) -> Decimal:
        return self.km_rodado

    @property
    def tco_por_unidade_uso(self) -> Decimal:
        return self.tco_por_km


def calcular_tco(
    componentes: ComponentesTCO,
    km_rodado: Optional[Numero] = None,
    *,
    uso_periodo: Optional[Numero] = None,
    unidade_uso: Optional[str] = None,
    segmento: Optional[str] = None,
    tipo_ativo_codigo: Optional[str] = None,
) -> ResultadoTCO:
    """TCO por unidade de uso = soma dos componentes / uso do periodo.

    Uso classico em km: ``calcular_tco(comp, km_rodado=115000)``.
    Generalizado: ``calcular_tco(comp, uso_periodo=1800,
    unidade_uso="horas", segmento="refrigerado",
    tipo_ativo_codigo="unidade_refrigeracao")``. Quando a unidade nao
    e informada, ela vem do tipo de ativo, depois do segmento, e por
    fim "km". Levanta ValueError se o uso for <= 0, algum custo for
    negativo ou segmento/tipo/unidade forem desconhecidos.
    """
    if (km_rodado is None) == (uso_periodo is None):
        raise ValueError("informe exatamente um de km_rodado ou uso_periodo")
    params = parametros_segmento(segmento) if segmento else None
    tipo = tipo_ativo(tipo_ativo_codigo) if tipo_ativo_codigo else None
    if unidade_uso is None:
        if tipo is not None:
            unidade_uso = tipo.unidade_uso_padrao
        elif params is not None:
            unidade_uso = params.unidade_uso_predominante
        else:
            unidade_uso = "km"
    _validar_unidade(unidade_uso)

    uso = _para_decimal(
        km_rodado if km_rodado is not None else uso_periodo, "uso_periodo")
    if uso <= 0:
        raise ValueError(f"uso do periodo ({unidade_uso}) deve ser > 0")

    validados: list[Tuple[str, Decimal]] = []
    for nome in ("depreciacao", "manutencao", "pneus", "combustivel",
                 "seguros_e_impostos", "outros"):
        valor = _para_decimal(getattr(componentes, nome), nome)
        if valor < 0:
            raise ValueError(f"custo de {nome} nao pode ser negativo")
        validados.append((nome, valor))

    custo_total = sum((valor for _, valor in validados), Decimal("0"))
    return ResultadoTCO(
        custo_total=custo_total,
        km_rodado=uso,
        tco_por_km=custo_total / uso,
        componentes=tuple(validados),
        unidade_uso=unidade_uso,
        segmento=params.codigo if params else None,
        tipo_ativo_codigo=tipo.codigo if tipo else None,
    )


if __name__ == "__main__":
    # Exemplo executavel com dados ficticios (mesma massa do seed SQL).
    itens = [
        ItemOrcamento("Kit bico injetor common rail", 1, "4300.00",
                      ["4500.00", "4200.00", "4350.00"],
                      segmento="granel_liquido_combustiveis",
                      tipo_ativo_codigo="cavalo_mecanico"),
        ItemOrcamento("Mao de obra de injecao (hora)", 8, "120.00",
                      ["150.00", "120.00", "130.00"],
                      segmento="granel_liquido_combustiveis"),
        ItemOrcamento("Compressor da unidade frigorifica", 1, "6150.00",
                      ["6000.00", "6300.00"],
                      segmento="refrigerado",
                      tipo_ativo_codigo="unidade_refrigeracao"),
        ItemOrcamento("Item comprado sem cotacao", 1, "900.00", []),
    ]
    print("--- Auditoria de orcamentos (contra a menor cotacao) ---")
    for r in auditar_orcamentos(itens):
        print(f"{r.descricao}: segmento={r.segmento} status={r.status} "
              f"alerta={r.alerta} menor_cotacao={r.menor_cotacao} "
              f"desvio_total={r.desvio_total} "
              f"desvio_pct={r.desvio_percentual} "
              f"tolerancia_pct={r.tolerancia_desvio_pct}")

    print("\n--- Garantia em km (cavalo mecanico) ---")
    garantia = verificar_garantia(
        data_compra=date(2026, 1, 10), km_compra=196000,
        data_atual=date(2026, 6, 10), km_atual=210000,
        garantia_meses=12, garantia_km=50000,
    )
    print(f"dentro_garantia={garantia.dentro_garantia} "
          f"data_limite={garantia.data_limite} "
          f"km_restante={garantia.km_restante_garantia}")

    print("\n--- Garantia em horas (empilhadeira) ---")
    garantia_h = verificar_garantia_uso(
        data_compra=date(2026, 1, 10), uso_compra=4200,
        data_atual=date(2026, 6, 10), uso_atual=5650,
        garantia_meses=12, garantia_uso=2000, unidade_uso="horas",
    )
    print(f"dentro_garantia={garantia_h.dentro_garantia} "
          f"unidade={garantia_h.unidade_uso} "
          f"horas_restantes={garantia_h.uso_restante_garantia}")

    print("\n--- TCO por km (carga geral) ---")
    tco = calcular_tco(
        ComponentesTCO(depreciacao="45000", manutencao="18000",
                       pneus="9000", combustivel="62000", outros="3000"),
        km_rodado=115000, segmento="carga_geral",
        tipo_ativo_codigo="cavalo_mecanico",
    )
    print(f"custo_total=R$ {tco.custo_total} uso={tco.uso_periodo} {tco.unidade_uso} "
          f"tco_por_unidade=R$ {tco.tco_por_unidade_uso:.4f}")

    print("\n--- TCO por hora (unidade de refrigeracao) ---")
    tco_h = calcular_tco(
        ComponentesTCO(depreciacao="9000", manutencao="6500",
                       combustivel="14000", outros="800"),
        uso_periodo=4200, segmento="refrigerado",
        tipo_ativo_codigo="unidade_refrigeracao",
    )
    print(f"custo_total=R$ {tco_h.custo_total} uso={tco_h.uso_periodo} {tco_h.unidade_uso} "
          f"tco_por_unidade=R$ {tco_h.tco_por_unidade_uso:.4f}")

    print("\n--- Metas do segmento ---")
    metas = avaliar_metas_segmento("carga_perigosa", "96.10", "94.00")
    print(f"segmento={metas.segmento} "
          f"disponibilidade={metas.disponibilidade_pct} "
          f"(meta {metas.meta_disponibilidade_pct}, "
          f"atingiu={metas.atingiu_meta_disponibilidade}) "
          f"pmc={metas.pmc_pct} (meta {metas.meta_pmc_pct}, "
          f"atingiu={metas.atingiu_meta_pmc})")
