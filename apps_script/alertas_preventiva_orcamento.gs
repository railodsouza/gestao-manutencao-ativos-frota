/**
 * =====================================================================
 * SIGMA-FROTA | GESTAO DE MANUTENCAO DE ATIVOS DE FROTA
 * Apps Script: alertas de preventiva por hodometro e alcadas.
 *
 * Planilha esperada (aba "Frota"), com cabecalhos na primeira linha:
 *   codigo | km_atual | proxima_revisao_km | tolerancia_km | ultimo_alerta
 *
 * - As colunas sao localizadas pelo nome do cabecalho, nao pela posicao.
 * - Deduplicacao: apos alertar, a data e gravada em `ultimo_alerta` e
 *   o mesmo ativo nao e realertado por CONFIG.diasSemRealerta dias.
 * - Mensagens distintas para revisao VENCIDA e revisao PROXIMA.
 * - Erro em uma linha nao interrompe a varredura das demais.
 *
 * Agende `verificarAlertasPreventivas` em um gatilho diario
 * (Apps Script > Acionadores) e ajuste CONFIG antes de usar.
 * =====================================================================
 */

var CONFIG = {
  nomeAba: 'Frota',
  destinatario: 'manutencao@empresa.com', // TODO: e-mail real do gestor
  diasSemRealerta: 7,
  tetoSupervisor: 5000.00,
  tetoGerente: 15000.00
};

/**
 * Varre a aba Frota e alerta os ativos vencidos ou dentro da
 * tolerancia da proxima revisao preventiva.
 * Retorna um resumo { alertados: [...], ignorados: n, erros: [...] }.
 */
function verificarAlertasPreventivas() {
  var planilha = SpreadsheetApp.getActiveSpreadsheet();
  var aba = planilha.getSheetByName(CONFIG.nomeAba);
  if (!aba) {
    throw new Error('Aba "' + CONFIG.nomeAba + '" nao encontrada na planilha.');
  }

  var valores = aba.getDataRange().getValues();
  if (valores.length < 2) {
    Logger.log('Planilha sem linhas de dados.');
    return { alertados: [], ignorados: 0, erros: [] };
  }

  var colunas = mapearCabecalhos_(valores[0]);
  var hoje = new Date();
  var resumo = { alertados: [], ignorados: 0, erros: [] };

  for (var i = 1; i < valores.length; i++) {
    var linha = valores[i];
    var numeroLinha = i + 1; // linha na planilha (cabecalho = 1)
    try {
      var codigo = String(linha[colunas.codigo] || '').trim();
      if (!codigo) {
        resumo.ignorados++;
        continue;
      }
      var kmAtual = numeroObrigatorio_(linha[colunas.km_atual], 'km_atual', codigo);
      var proximaRevisao = numeroObrigatorio_(
        linha[colunas.proxima_revisao_km], 'proxima_revisao_km', codigo);
      var tolerancia = numeroObrigatorio_(
        linha[colunas.tolerancia_km], 'tolerancia_km', codigo);

      var avaliacao = avaliarAtivo_(kmAtual, proximaRevisao, tolerancia);
      if (!avaliacao.alertar) {
        resumo.ignorados++;
        continue;
      }
      if (alertadoRecentemente_(linha[colunas.ultimo_alerta], hoje)) {
        resumo.ignorados++;
        continue;
      }

      enviarAlertaGestor_(codigo, avaliacao);
      // Grava a deduplicacao: sem isto, o gatilho diario repetiria
      // o mesmo alerta todos os dias.
      aba.getRange(numeroLinha, colunas.ultimo_alerta + 1).setValue(hoje);
      resumo.alertados.push(codigo);
    } catch (erro) {
      // Uma linha quebrada nao pode travar os alertas dos demais.
      Logger.log('Erro na linha ' + numeroLinha + ': ' + erro.message);
      resumo.erros.push({ linha: numeroLinha, erro: erro.message });
    }
  }

  Logger.log('Alertas enviados: ' + resumo.alertados.join(', ') +
    ' | ignorados: ' + resumo.ignorados + ' | erros: ' + resumo.erros.length);
  return resumo;
}

/** Localiza as colunas obrigatorias pelo nome do cabecalho. */
function mapearCabecalhos_(cabecalho) {
  var obrigatorios = ['codigo', 'km_atual', 'proxima_revisao_km',
    'tolerancia_km', 'ultimo_alerta'];
  var mapa = {};
  cabecalho.forEach(function (nome, indice) {
    mapa[String(nome).trim().toLowerCase()] = indice;
  });
  obrigatorios.forEach(function (nome) {
    if (mapa[nome] === undefined) {
      throw new Error('Coluna obrigatoria ausente na aba ' +
        CONFIG.nomeAba + ': ' + nome);
    }
  });
  return mapa;
}

function numeroObrigatorio_(valor, campo, codigo) {
  var numero = Number(valor);
  if (valor === '' || valor === null || isNaN(numero)) {
    throw new Error('Ativo ' + codigo + ': campo ' + campo +
      ' invalido (' + valor + ')');
  }
  return numero;
}

/**
 * Classifica o ativo: vencido (km_atual >= proxima revisao),
 * proximo (restam ate `tolerancia` km) ou sem alerta.
 */
function avaliarAtivo_(kmAtual, proximaRevisaoKm, toleranciaKm) {
  var kmRestantes = proximaRevisaoKm - kmAtual;
  if (kmRestantes <= 0) {
    return { alertar: true, situacao: 'vencido', kmRestantes: kmRestantes };
  }
  if (kmRestantes <= toleranciaKm) {
    return { alertar: true, situacao: 'proximo', kmRestantes: kmRestantes };
  }
  return { alertar: false, situacao: 'ok', kmRestantes: kmRestantes };
}

/** True se ja houve alerta dentro da janela de deduplicacao. */
function alertadoRecentemente_(ultimoAlerta, hoje) {
  if (!ultimoAlerta) {
    return false;
  }
  var data = (ultimoAlerta instanceof Date)
    ? ultimoAlerta : new Date(ultimoAlerta);
  if (isNaN(data.getTime())) {
    return false; // valor ilegivel nao bloqueia um alerta legitimo
  }
  var dias = (hoje.getTime() - data.getTime()) / (24 * 60 * 60 * 1000);
  return dias < CONFIG.diasSemRealerta;
}

function enviarAlertaGestor_(codigo, avaliacao) {
  var assunto;
  var mensagem;
  if (avaliacao.situacao === 'vencido') {
    assunto = '[SIGMA-FROTA] Preventiva VENCIDA: ' + codigo;
    mensagem = 'O ativo ' + codigo + ' esta com a revisao preventiva ' +
      'VENCIDA ha ' + Math.abs(avaliacao.kmRestantes) + ' km. ' +
      'Agende a revisao e avalie a retirada de operacao ate a execucao.';
  } else {
    assunto = '[SIGMA-FROTA] Preventiva proxima: ' + codigo;
    mensagem = 'O ativo ' + codigo + ' esta a ' + avaliacao.kmRestantes +
      ' km da proxima revisao preventiva (dentro da tolerancia). ' +
      'Programe a parada para nao vencer em rota.';
  }
  MailApp.sendEmail(CONFIG.destinatario, assunto, mensagem);
  Logger.log(assunto + ' | ' + mensagem);
}

/**
 * Valida a alcada de aprovacao de um orcamento pelo valor total.
 * Rejeita valores invalidos (<= 0, NaN, texto nao numerico) lancando
 * erro, em vez de aprovar silenciosamente na menor alcada.
 */
function validarAlcadaOrcamento(valorTotalOrcamento) {
  var valor = Number(valorTotalOrcamento);
  if (isNaN(valor) || !isFinite(valor) || valor <= 0) {
    throw new Error('Valor de orcamento invalido: ' + valorTotalOrcamento);
  }
  if (valor <= CONFIG.tetoSupervisor) {
    return 'Aprovado automaticamente por alcada de supervisor';
  }
  if (valor <= CONFIG.tetoGerente) {
    return 'Pendente: requer aprovacao da gerencia de operacoes';
  }
  return 'Pendente: requer aprovacao da diretoria financeira ' +
    '(tres cotacoes obrigatorias)';
}
