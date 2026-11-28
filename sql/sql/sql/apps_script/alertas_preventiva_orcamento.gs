/**
 * =====================================================================
 * SIGMA-FROTA | SISTEMA INTEGRADO DE GESTÃO DE MANUTENÇÃO & ATIVOS
 * Camada de Automação: Alertas Preventivos e Workflow de Alçadas
 * =====================================================================
 */

/**
 * Executa a varredura diária nos ativos para identificar veículos 
 * próximos ao limite de quilometragem da revisão preventiva.
 */
function verificarAlertasPreventivas() {
  Logger.log("Iniciando varredura de hodômetro para manutenção preventiva...");
  
  // Simulação de conexão com a base de dados / planilha de controle
  var frotasMonitoradas = [
    { codigo: "CM-001", kmAtual: 145200, proximaRevisao: 160000, tolerancia: 500 },
    { codigo: "CM-002", kmAtual: 198500, proximaRevisao: 200000, tolerancia: 500 }
  ];
  
  frotasMonitoradas.forEach(function(ativo) {
    var kmRestantes = ativo.proximaRevisao - ativo.kmAtual;
    
    if (kmRestantes <= ativo.tolerancia) {
      enviarAlertaGestor(ativo.codigo, kmRestantes);
    }
  });
}

/**
 * Dispara notificação por e-mail ou integração quando a revisão está iminente.
 */
function enviarAlertaGestor(codigoAtivo, kmRestantes) {
  var assunto = "🚨 ALERTA SIGMA-FROTA: Preventiva Próxima para " + codigoAtivo;
  var mensagem = "O ativo " + codigoAtivo + " atingiu o limite de tolerância. Quilometragens restantes para a revisão: " + kmRestantes + " km.";
  
  Logger.log(assunto + " | " + mensagem);
  // Exemplo de disparo real via MailApp.sendEmail("manutencao@empresa.com", assunto, mensagem);
}

/**
 * Valida o teto de alçadas para aprovação automática de orçamentos de oficina.
 */
function validarAlcadaOrcamento(valorTotalOrcamento) {
  var TETO_SUPERVISOR = 5000.00;
  var TETO_GERENTE = 15000.00;
  
  if (valorTotalOrcamento <= TETO_SUPERVISOR) {
    return "Aprovado automaticamente por Alçada de Supervisor";
  } else if (valorTotalOrcamento <= TETO_GERENTE) {
    return "Pendente: Requer aprovação da Gerência de Operações";
  } else {
    return "Pendente: Requer aprovação da Diretoria Financeira (*Three-Way Match* obrigatório)";
  }
}
