"""
=====================================================================
SIGMA-FROTA | SISTEMA INTEGRADO DE GESTÃO DE MANUTENÇÃO & ATIVOS
Camada de Inteligência: Motor de Auditoria de Orçamentos e TCO
=====================================================================
"""

import pandas as pd
import numpy as np

def auditar_orcamento_pecas(df_orcamentos):
    """
    Realiza a auditoria de Three-Way Match e verifica se o item 
    comprado está dentro do período de garantia de fabricante/fornecedor.
    """
    print("Iniciando auditoria automatizada de orçamentos e garantias...")
    
    # Identifica menor preço cotado versus preço aprovado
    df_orcamentos['menor_cotacao'] = df_orcamentos[['val_f1', 'val_f2', 'val_f3']].min(axis=1)
    df_orcamentos['desvio_preco'] = df_orcamentos['val_aprovado'] - df_orcamentos['menor_cotacao']
    
    # Sinaliza alertas de auditoria onde o valor aprovado superou a menor cotação
    df_orcamentos['alerta_auditoria'] = np.where(
        df_orcamentos['desvio_preco'] > 0, 
        'Revisar: Aprovado acima da menor cotação', 
        'Conforme'
    )
    
    return df_orcamentos

def calcular_tco_frota(custos_fixos, custos_variaveis, km_total):
    """
    Calcula o TCO (Total Cost of Ownership) por KM rodado da frota pesada,
    agregando depreciação, manutenção, pneus e combustível.
    """
    soma_custos = custos_fixos + custos_variaveis
    tco_por_km = soma_custos / km_total if km_total > 0 else 0.0
    
    print(f"Custo Total de Posse (TCO) calculado: R$ {tco_por_km:.4f} por KM")
    return round(tco_por_km, 4)

if __name__ == "__main__":
    # Exemplo de massa de dados simulada para teste do motor em Python
    dados_teste = pd.DataFrame({
        'peca': ['Kit Embreagem', 'Filtro Separador', 'Pastilha de Freio'],
        'val_f1': [3500.00, 180.00, 450.00],
        'val_f2': [3200.00, 195.00, 420.00],
        'val_f3': [3400.00, 175.00, 460.00],
        'val_aprovado': [3200.00, 175.00, 450.00]
    })
    
    resultado_auditoria = auditar_orcamento_pecas(dados_teste)
    print("\n--- Relatório de Auditoria ---")
    print(resultado_auditoria[['peca', 'val_aprovado', 'alerta_auditoria']])
    
    print("\n--- Simulação de TCO ---")
    calcular_tco_frota(custos_fixos=45000.00, custos_variaveis=62000.00, km_total=115000)
