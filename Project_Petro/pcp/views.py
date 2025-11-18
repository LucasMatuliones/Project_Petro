from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User 
from django.utils import timezone
from django.db import transaction
from django.contrib import messages
from django.db.models import Sum, Q, Avg, F, ExpressionWrapper, DurationField, FloatField, Count
from django.db.models.functions import TruncMonth, TruncDay
import decimal
import json
from datetime import timedelta
from .forms import ClienteForm
from .models import (
    OrdemProducao, Maquina, Material, Produto, Processo, Estrutura, Roteiro,
    ApontamentoProducao, MotivoParada, ItemOrdemProducao, RegistroParada, MotivoRefugo, Venda, ItemVenda, Cliente, Cotacao, ItemCotacao,
)

# --- DASHBOARD E FLUXO PRINCIPAL ---
def homepage_view(request):
    return render(request, 'pcp/homepage.html')

def dashboard_view(request):
    if request.method == 'POST':
        numero_op = request.POST.get('numero_op')
        if numero_op:
            OrdemProducao.objects.create(numero_op=numero_op)
            return redirect('dashboard')
    ordens = OrdemProducao.objects.all().order_by('-data_criacao')
    contexto = {'ordens': ordens}
    return render(request, 'pcp/dashboard.html', contexto)

def detalhes_op(request, id):
    op = get_object_or_404(OrdemProducao, id=id)
    if request.method == 'POST':
        produto_id = request.POST.get('produto_id')
        quantidade = request.POST.get('quantidade') # <-- A CORREÇÃO ESTÁ AQUI
        if produto_id and quantidade:
            produto = get_object_or_404(Produto, id=produto_id)
            ItemOrdemProducao.objects.create(ordem_producao=op, produto=produto, quantidade=quantidade)
            return redirect('detalhes_op', id=op.id)
    produtos_disponiveis = Produto.objects.all()
    contexto = {'op': op, 'produtos_disponiveis': produtos_disponiveis}
    return render(request, 'pcp/detalhes_op.html', contexto)

# --- LIBERAÇÃO E CHÃO DE FÁBRICA ---

@login_required
def liberar_op_lista(request):
    ops_para_liberar = OrdemProducao.objects.filter(status='AGUARDANDO').order_by('id')
    contexto = {'ops_para_liberar': ops_para_liberar}
    return render(request, 'pcp/liberar_op_lista.html', contexto)

@login_required
@transaction.atomic # Garante que ou tudo funciona, ou nada é alterado.
def liberar_op_executar(request, id):
    op = get_object_or_404(OrdemProducao, id=id)

    # --- LÓGICA DE VERIFICAÇÃO DE ESTOQUE ---
    materiais_necessarios = {}
    # 1. Calcula o total necessário de cada material para a OP inteira
    for item_op in op.itens.all():
        for componente_estrutura in item_op.produto.componentes.all():
            material = componente_estrutura.componente
            quantidade_total = componente_estrutura.quantidade * item_op.quantidade

            if material in materiais_necessarios:
                materiais_necessarios[material] += quantidade_total
            else:
                materiais_necessarios[material] = quantidade_total

    # 2. Verifica se há estoque para todos os materiais
    for material, qtd_necessaria in materiais_necessarios.items():
        if material.estoque_atual < qtd_necessaria:
            # Se não houver estoque, adiciona uma mensagem de erro e não faz nada
            messages.error(request, f"Estoque insuficiente para '{material.descricao}'. Necessário: {qtd_necessaria}, Disponível: {material.estoque_atual}.")
            return redirect('liberar_op_lista')

    # 3. Se houver estoque, dá a baixa
    for material, qtd_a_baixar in materiais_necessarios.items():
        material.estoque_atual -= qtd_a_baixar
        material.save()

    # 4. Se tudo deu certo, muda o status da OP
    op.status = 'LIBERADA'
    op.save()
    messages.success(request, f"OP {op.numero_op} liberada com sucesso! Materiais baixados do estoque.")

    return redirect('liberar_op_lista')

@login_required
def lista_op_producao(request):
    ops_em_producao = OrdemProducao.objects.filter(status__in=['LIBERADA', 'EM_ANDAMENTO']).order_by('id')
    contexto = {'ops_em_producao': ops_em_producao}
    return render(request, 'pcp/lista_op_producao.html', contexto)

# --- LÓGICA DE BIPAGEM (TOTALMENTE REVISADA) ---

@login_required
def detalhe_op_producao(request, id):
    op = get_object_or_404(OrdemProducao, id=id)

    status_etapas = {}
    apontamentos_desta_op = ApontamentoProducao.objects.filter(ordem_producao=op)
    for apontamento in apontamentos_desta_op:
        status_etapas[apontamento.roteiro.id] = {'status': apontamento.get_status_display(), 'apontamento_id': apontamento.id}

    itens_prontos_qualidade = []

    # Loop para verificar cada item da OP
    for item_op in op.itens.all():
        total_etapas = 0
        etapas_concluidas = 0

        # Conta o total de etapas e as concluídas para este item
        for componente in item_op.produto.componentes.all():
            total_etapas += componente.roteiro.count()
            for etapa in componente.roteiro.all():
                status_da_etapa = status_etapas.get(etapa.id, {}).get('status')
                if status_da_etapa == 'Concluído':
                    etapas_concluidas += 1

        # --- Nossos prints de depuração ---
        print("---------------------------------------------")
        print(f"DEBUG para o Item: {item_op.produto.codigo} (OP: {op.numero_op})")
        print(f"Total de etapas na receita do produto: {total_etapas}")
        print(f"Etapas marcadas como 'Concluído' para este item: {etapas_concluidas}")
        print(f"Status atual do item da OP: {item_op.status}")

        # Verifica se a condição é satisfeita
        if total_etapas > 0 and total_etapas == etapas_concluidas and item_op.status != 'FINALIZADO':
            itens_prontos_qualidade.append(item_op.id)
            print(">>> CONDIÇÃO ATINGIDA! Adicionando item à lista de qualidade. <<<")

        print("---------------------------------------------")

    contexto = {
        'op': op,
        'status_etapas': status_etapas,
        'itens_prontos_qualidade': itens_prontos_qualidade,
    }
    return render(request, 'pcp/detalhe_op_producao.html', contexto)

@login_required
def iniciar_apontamento(request, op_id, roteiro_id):
    op = get_object_or_404(OrdemProducao, id=op_id)
    etapa_roteiro = get_object_or_404(Roteiro, id=roteiro_id)
    
    ApontamentoProducao.objects.create(
        ordem_producao=op,
        roteiro=etapa_roteiro,
        operador=request.user,
        data_hora_inicio=timezone.now(),
        status='EM_ANDAMENTO'
    )
    
    if op.status == 'LIBERADA':
        op.status = 'EM_ANDAMENTO'
        op.save()
    return redirect('detalhe_op_producao', id=op.id)

@login_required
def finalizar_apontamento(request, op_id, apontamento_id):
    apontamento = get_object_or_404(ApontamentoProducao, id=apontamento_id)

    apontamento.status = 'CONCLUIDO'
    apontamento.data_hora_fim = timezone.now()
    apontamento.save()

    op = get_object_or_404(OrdemProducao, id=op_id)

    total_etapas_roteiro = 0
    for item_op in op.itens.all():
        for componente in item_op.produto.componentes.all():
            total_etapas_roteiro += componente.roteiro.count()

    # --- Nossos prints de depuração ---
    print("------------------------------------------")
    print(f"DEBUG para a OP: {op.numero_op}")
    print(f"Total de Etapas no Roteiro do Produto: {total_etapas_roteiro}")

    apontamentos_concluidos = ApontamentoProducao.objects.filter(
        ordem_producao=op, 
        status='CONCLUIDO'
    ).values('roteiro').distinct().count()

    print(f"Etapas ÚNICAS Concluídas para esta OP: {apontamentos_concluidos}")
    print("------------------------------------------")
    # --- Fim dos prints ---

    if total_etapas_roteiro > 0 and total_etapas_roteiro == apontamentos_concluidos:
        op.status = 'CONCLUIDA'
        op.save()

    return redirect('detalhe_op_producao', id=op_id)

# --- CADASTROS (CRUDs) ---

def lista_maquinas(request):
    maquinas = Maquina.objects.all()
    return render(request, 'pcp/lista_maquinas.html', {'maquinas': maquinas})

def nova_maquina(request):
    if request.method == 'POST':
        Maquina.objects.create(nome=request.POST.get('nome'), modelo=request.POST.get('modelo'), status=request.POST.get('status'))
        return redirect('lista_maquinas')
    return render(request, 'pcp/form_maquina.html')

def editar_maquina(request, id):
    maquina = get_object_or_404(Maquina, id=id)
    if request.method == 'POST':
        maquina.nome = request.POST.get('nome')
        maquina.modelo = request.POST.get('modelo')
        maquina.status = request.POST.get('status')
        maquina.save()
        return redirect('lista_maquinas')
    return render(request, 'pcp/form_maquina.html', {'maquina': maquina})

def deletar_maquina(request, id):
    maquina = get_object_or_404(Maquina, id=id)
    maquina.delete()
    return redirect('lista_maquinas')

def lista_materiais(request):
    materiais = Material.objects.all()
    return render(request, 'pcp/lista_materiais.html', {'materiais': materiais})

def novo_material(request):
    if request.method == 'POST':
        Material.objects.create(
            descricao=request.POST.get('descricao'), tipo_material=request.POST.get('tipo_material'), formato=request.POST.get('formato'),
            unidade_baixa=request.POST.get('unidade_baixa'), dimensao_polegada=request.POST.get('dimensao_polegada'),
            dimensao_mm=request.POST.get('dimensao_mm'), estoque_atual=request.POST.get('estoque_atual'))
        return redirect('lista_materiais')
    return render(request, 'pcp/form_material.html')

def editar_material(request, id):
    material = get_object_or_404(Material, id=id)
    if request.method == 'POST':
        material.descricao = request.POST.get('descricao')
        material.tipo_material = request.POST.get('tipo_material')
        material.formato = request.POST.get('formato')
        material.unidade_baixa = request.POST.get('unidade_baixa')
        material.dimensao_polegada = request.POST.get('dimensao_polegada')
        material.dimensao_mm = request.POST.get('dimensao_mm')
        material.estoque_atual = request.POST.get('estoque_atual')
        material.save()
        return redirect('lista_materiais')
    return render(request, 'pcp/form_material.html', {'material': material})

def deletar_material(request, id):
    material = get_object_or_404(Material, id=id)
    material.delete()
    return redirect('lista_materiais')

def lista_produtos(request):
    produtos = Produto.objects.all()
    return render(request, 'pcp/lista_produtos.html', {'produtos': produtos})

def novo_produto(request):
    if request.method == 'POST':
        Produto.objects.create(codigo=request.POST.get('codigo'), descricao=request.POST.get('descricao'))
        return redirect('lista_produtos')
    return render(request, 'pcp/form_produto.html')

def editar_produto(request, id):
    produto = get_object_or_404(Produto, id=id)
    if request.method == 'POST':
        produto.codigo = request.POST.get('codigo')
        produto.descricao = request.POST.get('descricao')
        produto.save()
        return redirect('lista_produtos')
    return render(request, 'pcp/form_produto.html', {'produto': produto})

def deletar_produto(request, id):
    produto = get_object_or_404(Produto, id=id)
    produto.delete()
    return redirect('lista_produtos')

def lista_processos(request):
    processos = Processo.objects.all()
    return render(request, 'pcp/lista_processos.html', {'processos': processos})

def novo_processo(request):
    if request.method == 'POST':
        Processo.objects.create(nome=request.POST.get('nome'), descricao=request.POST.get('descricao'), maquina_id=request.POST.get('maquina_id'))
        return redirect('lista_processos')
    maquinas = Maquina.objects.filter(status='OPERACIONAL')
    return render(request, 'pcp/form_processo.html', {'maquinas': maquinas})

def editar_processo(request, id):
    processo = get_object_or_404(Processo, id=id)
    if request.method == 'POST':
        processo.nome = request.POST.get('nome')
        processo.descricao = request.POST.get('descricao')
        processo.maquina_id = request.POST.get('maquina_id')
        processo.save()
        return redirect('lista_processos')
    maquinas = Maquina.objects.filter(status='OPERACIONAL')
    return render(request, 'pcp/form_processo.html', {'processo': processo, 'maquinas': maquinas})

def deletar_processo(request, id):
    processo = get_object_or_404(Processo, id=id)
    processo.delete()
    return redirect('lista_processos')

def ver_estrutura(request, id):
    produto = get_object_or_404(Produto, id=id)
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'add_componente':
            material_id = request.POST.get('material_id')
            quantidade = request.POST.get('quantidade')
            componente = get_object_or_404(Material, id=material_id)
            Estrutura.objects.create(produto_pai=produto, componente=componente, quantidade=quantidade)
        elif action == 'add_roteiro':
            estrutura_id = request.POST.get('estrutura_id')
            processo_id = request.POST.get('processo_id')
            sequencia = request.POST.get('sequencia')
            estrutura = get_object_or_404(Estrutura, id=estrutura_id)
            processo = get_object_or_404(Processo, id=processo_id)
            Roteiro.objects.create(estrutura=estrutura, processo=processo, sequencia=sequencia)
        return redirect('ver_estrutura', id=produto.id)
    materiais_disponiveis = Material.objects.all()
    processos_disponiveis = Processo.objects.all()
    contexto = {'produto': produto, 'materiais_disponiveis': materiais_disponiveis, 'processos_disponiveis': processos_disponiveis}
    return render(request, 'pcp/estrutura_produto.html', contexto)

def editar_componente(request, id):
    componente_estrutura = get_object_or_404(Estrutura, id=id)
    if request.method == 'POST':
        componente_estrutura.quantidade = request.POST.get('quantidade')
        componente_estrutura.save()
        return redirect('ver_estrutura', id=componente_estrutura.produto_pai.id)
    return render(request, 'pcp/form_componente.html', {'componente_estrutura': componente_estrutura})

def deletar_componente(request, id):
    componente_estrutura = get_object_or_404(Estrutura, id=id)
    produto_id = componente_estrutura.produto_pai.id
    componente_estrutura.delete()
    return redirect('ver_estrutura', id=produto_id)

def editar_etapa(request, id):
    etapa_roteiro = get_object_or_404(Roteiro, id=id)
    if request.method == 'POST':
        etapa_roteiro.sequencia = request.POST.get('sequencia')
        etapa_roteiro.save()
        return redirect('ver_estrutura', id=etapa_roteiro.estrutura.produto_pai.id)
    return render(request, 'pcp/form_etapa.html', {'etapa_roteiro': etapa_roteiro})

def deletar_etapa(request, id):
    etapa_roteiro = get_object_or_404(Roteiro, id=id)
    produto_id = etapa_roteiro.estrutura.produto_pai.id
    etapa_roteiro.delete()
    return redirect('ver_estrutura', id=produto_id)

def editar_item_op(request, id):
    item_op = get_object_or_404(ItemOrdemProducao, id=id)
    if request.method == 'POST':
        quantidade = request.POST.get('quantidade')
        if quantidade:
            item_op.quantidade = quantidade
            item_op.save()
        return redirect('detalhes_op', id=item_op.ordem_producao.id)

    contexto = {'item_op': item_op}
    return render(request, 'pcp/form_item_op.html', contexto)

def deletar_item_op(request, id):
    item_op = get_object_or_404(ItemOrdemProducao, id=id)
    op_id = item_op.ordem_producao.id
    item_op.delete()
    return redirect('detalhes_op', id=op_id)

def lista_motivos_parada(request):
    motivos = MotivoParada.objects.all()
    return render(request, 'pcp/lista_motivos_parada.html', {'motivos': motivos})

def novo_motivo_parada(request):
    if request.method == 'POST':
        motivo_txt = request.POST.get('motivo')
        if motivo_txt:
            MotivoParada.objects.create(motivo=motivo_txt)
        return redirect('lista_motivos_parada')
    return render(request, 'pcp/form_motivo_parada.html')

@login_required
def pausar_apontamento(request, apontamento_id):
    apontamento = get_object_or_404(ApontamentoProducao, id=apontamento_id)

    if request.method == 'POST':
        # A linha abaixo é a que provavelmente está com o erro de digitação
        motivo_id = request.POST.get('motivo_id')
        motivo = get_object_or_404(MotivoParada, id=motivo_id)

        # Cria o registro de parada
        RegistroParada.objects.create(
            apontamento=apontamento,
            motivo=motivo,
            data_hora_inicio_parada=timezone.now()
        )

        # Atualiza o status do apontamento principal
        apontamento.status = 'PAUSADO'
        apontamento.save()

        return redirect('detalhe_op_producao', id=apontamento.ordem_producao.id)

    # Se não for POST, mostra o formulário para escolher o motivo
    motivos = MotivoParada.objects.all()
    return render(request, 'pcp/form_parada.html', {'apontamento': apontamento, 'motivos': motivos})

@login_required
def retomar_apontamento(request, apontamento_id):
    apontamento = get_object_or_404(ApontamentoProducao, id=apontamento_id)

    # Encontra a última parada aberta para este apontamento
    parada_aberta = apontamento.paradas.filter(data_hora_fim_parada__isnull=True).last()

    if parada_aberta:
        # Finaliza a parada
        parada_aberta.data_hora_fim_parada = timezone.now()
        parada_aberta.save()

    # Retoma o status do apontamento principal
    apontamento.status = 'EM_ANDAMENTO'
    apontamento.save()

    return redirect('detalhe_op_producao', id=apontamento.ordem_producao.id)

@login_required
@transaction.atomic # Garante que a operação inteira funcione ou falhe em conjunto
def registrar_estoque_op(request, op_id):
    op = get_object_or_404(OrdemProducao, id=op_id)

    # Apenas permite a ação se a OP estiver Concluída
    if op.status == 'CONCLUIDA':
        # Para cada item na OP, soma a quantidade ao estoque do produto
        for item in op.itens.all():
            produto = item.produto
            produto.estoque_atual += item.quantidade
            produto.save()

        # Muda o status da OP para Fechada para não permitir uma segunda entrada
        op.status = 'FECHADA'
        op.save()

    return redirect('dashboard')

@login_required
def cancelar_op(request, op_id):
    op = get_object_or_404(OrdemProducao, id=op_id)
    # Apenas permite o cancelamento se a OP não estiver Fechada
    if op.status != 'FECHADA':
        op.status = 'CANCELADA'
        op.save()
    return redirect('dashboard')

@login_required
def monitor_producao(request):
    # Busca todos os apontamentos que não foram concluídos
    apontamentos_ativos = ApontamentoProducao.objects.filter(
        status__in=['EM_ANDAMENTO', 'PAUSADO'],
        ordem_producao__status='EM_ANDAMENTO' # <-- FILTRO ADICIONADO AQUI
    ).select_related(
        'ordem_producao',
        'roteiro__processo',
        'roteiro__estrutura__produto_pai',
        'operador'
    ).prefetch_related(
        'paradas__motivo'
    ).order_by('data_hora_inicio')

    contexto = {
        'apontamentos_ativos': apontamentos_ativos
    }
    return render(request, 'pcp/monitor_producao.html', contexto)

def lista_motivos_refugo(request):
    motivos = MotivoRefugo.objects.all()
    return render(request, 'pcp/lista_motivos_refugo.html', {'motivos': motivos})

def novo_motivo_refugo(request):
    if request.method == 'POST':
        motivo_txt = request.POST.get('motivo')
        if motivo_txt:
            MotivoRefugo.objects.create(motivo=motivo_txt)
        return redirect('lista_motivos_refugo')
    return render(request, 'pcp/form_motivo_refugo.html')

@login_required
def apontar_qualidade_item(request, item_id):
    item_op = get_object_or_404(ItemOrdemProducao, id=item_id)

    if request.method == 'POST':
        item_op.quantidade_produzida = request.POST.get('quantidade_produzida')
        item_op.quantidade_refugo = request.POST.get('quantidade_refugo')
        item_op.motivo_refugo_id = request.POST.get('motivo_refugo_id')
        item_op.status = 'FINALIZADO'
        item_op.save()
        return redirect('detalhe_op_producao', id=item_op.ordem_producao.id)

    motivos_refugo = MotivoRefugo.objects.all()
    return render(request, 'pcp/form_qualidade_item.html', {'item_op': item_op, 'motivos_refugo': motivos_refugo})

def view_estoque_materiais(request):
    search_query = request.GET.get('q', '')
    materiais = Material.objects.all()
    if search_query:
        materiais = materiais.filter(
            Q(descricao__icontains=search_query) |
            Q(tipo_material__icontains=search_query)
        )

    contexto = {
        'materiais': materiais.order_by('descricao'),
        'search_query': search_query,
    }
    return render(request, 'pcp/view_estoque_materiais.html', contexto) 

def view_estoque_produtos(request):
    search_query = request.GET.get('q', '')
    produtos = Produto.objects.all()
    if search_query:
        produtos = produtos.filter(
            Q(codigo__icontains=search_query) |
            Q(descricao__icontains=search_query)
        )
    contexto = {
        'produtos': produtos.order_by('descricao'),
        'search_query': search_query,
    }
    return render(request, 'pcp/view_estoque_produtos.html', contexto)

@login_required
def kpi_dashboard(request):

    # --- Cálculo 1: Tempo Médio por Processo ---

    # Busca todos os apontamentos concluídos que têm data de início e fim
    apontamentos_completos = ApontamentoProducao.objects.filter(
        status='CONCLUIDO', 
        data_hora_inicio__isnull=False, 
        data_hora_fim__isnull=False
    ).select_related('roteiro__processo')

    # Calcula a duração de cada apontamento e depois a média por processo
    # ExpressionWrapper é necessário para calcular a diferença entre as datas
    # F() permite referenciar outros campos do modelo na consulta
    tempo_medio_por_processo = apontamentos_completos.annotate(
        duracao=ExpressionWrapper(F('data_hora_fim') - F('data_hora_inicio'), output_field=DurationField())
    ).values(
        'roteiro__processo__nome' # Agrupa pelo nome do processo
    ).annotate(
        tempo_medio_segundos=Avg('duracao') # Calcula a média da duração em segundos
    ).order_by('roteiro__processo__nome') # Ordena pelo nome do processo

    # Prepara os dados para o gráfico Chart.js
    labels_tempo_medio = []
    data_tempo_medio = []
    for item in tempo_medio_por_processo:
        nome_processo = item['roteiro__processo__nome']
        # Converte a média (que está em timedelta) para minutos
        tempo_medio_minutos = item['tempo_medio_segundos'].total_seconds() / 60 

        labels_tempo_medio.append(nome_processo)
        data_tempo_medio.append(round(tempo_medio_minutos, 2)) # Arredonda para 2 casas decimais

    # --- Fim do Cálculo 1 ---

# --- Cálculo 2: Tempo Total por Motivo de Parada ---

    # Busca todas as paradas que já foram concluídas (têm início e fim)
    paradas_concluidas = RegistroParada.objects.filter(
        data_hora_inicio_parada__isnull=False,
        data_hora_fim_parada__isnull=False
    ).select_related('motivo')

    # Calcula a duração de cada parada e soma por motivo
    tempo_total_por_motivo = paradas_concluidas.annotate(
        duracao_parada=ExpressionWrapper(F('data_hora_fim_parada') - F('data_hora_inicio_parada'), output_field=DurationField())
    ).values(
        'motivo__motivo' # Agrupa pelo nome do motivo
    ).annotate(
        tempo_total_segundos=Sum('duracao_parada') # Soma as durações
    ).order_by('-tempo_total_segundos') # Ordena do maior para o menor

    # Prepara os dados para o gráfico de pizza
    labels_motivos = []
    data_motivos = []
    for item in tempo_total_por_motivo:
        nome_motivo = item['motivo__motivo']
        # Converte o tempo total (timedelta) para minutos
        tempo_total_minutos = item['tempo_total_segundos'].total_seconds() / 60

        labels_motivos.append(nome_motivo)
        data_motivos.append(round(tempo_total_minutos, 2))

    # --- Fim do Cálculo 2 ---

    # --- Cálculo 3: Taxa de Refugo por Produto ---

    # Busca todos os itens de OP que foram finalizados (status='FINALIZADO')
    itens_finalizados = ItemOrdemProducao.objects.filter(
        status='FINALIZADO'
    ).select_related('produto')

    # Agrupa por produto e soma as quantidades produzidas e refugadas
    refugo_por_produto = itens_finalizados.values(
        'produto__codigo' # Agrupa pelo código do produto
    ).annotate(
        total_produzido=Sum('quantidade_produzida'),
        total_refugo=Sum('quantidade_refugo')
    ).order_by('produto__codigo')

    # Prepara os dados para o gráfico (calcula a taxa percentual)
    labels_refugo = []
    data_refugo = []
    for item in refugo_por_produto:
        codigo_produto = item['produto__codigo']
        produzido = item['total_produzido']
        refugo = item['total_refugo']

        # Calcula a taxa de refugo (evita divisão por zero)
        if (produzido + refugo) > 0:
            taxa = (refugo / (produzido + refugo)) * 100
        else:
            taxa = 0

        labels_refugo.append(codigo_produto)
        data_refugo.append(round(taxa, 2)) # Arredonda para 2 casas decimais

    # --- Fim do Cálculo 3 ---

    contexto = {
        'labels_tempo_medio': json.dumps(labels_tempo_medio),
        'data_tempo_medio': json.dumps(data_tempo_medio),
        'labels_motivos_parada': json.dumps(labels_motivos),
        'data_motivos_parada': json.dumps(data_motivos),

        # ADICIONE ESTAS DUAS LINHAS AO CONTEXTO
        'labels_taxa_refugo': json.dumps(labels_refugo),
        'data_taxa_refugo': json.dumps(data_refugo),
    }
    return render(request, 'pcp/kpi_dashboard.html', contexto)

@login_required # Proteger a página, assumindo que só usuários logados podem ver vendas
def vendas_dashboard(request):
    # Lógica para calcular os KPIs de Vendas virá aqui depois

    contexto = {
        # Enviaremos os dados dos gráficos aqui
    }
    return render(request, 'pcp/vendas_dashboard.html', contexto)

def lista_clientes(request):
    clientes = Cliente.objects.all().order_by('nome_razao_social')
    return render(request, 'pcp/lista_clientes.html', {'clientes': clientes})

# SUBSTITUA A FUNÇÃO novo_cliente POR ESTA
def novo_cliente(request):
    if request.method == 'POST':
        form = ClienteForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect('lista_clientes')
    else:
        form = ClienteForm() # Cria um formulário vazio para GET

    return render(request, 'pcp/form_cliente.html', {'form': form})

# SUBSTITUA A FUNÇÃO editar_cliente POR ESTA
def editar_cliente(request, id):
    cliente = get_object_or_404(Cliente, id=id)
    if request.method == 'POST':
        form = ClienteForm(request.POST, instance=cliente) # Passa a instância para edição
        if form.is_valid():
            form.save()
            return redirect('lista_clientes')
    else:
        form = ClienteForm(instance=cliente) # Cria o form preenchido com dados do cliente

    return render(request, 'pcp/form_cliente.html', {'form': form, 'cliente': cliente})

def deletar_cliente(request, id):
    cliente = get_object_or_404(Cliente, id=id)
    cliente.delete()
    return redirect('lista_clientes')

@login_required
def lista_cotacoes(request):
    cotacoes = Cotacao.objects.select_related('cliente').all().order_by('-data_cotacao')
    return render(request, 'pcp/lista_cotacoes.html', {'cotacoes': cotacoes})

@login_required
def nova_cotacao(request):
    if request.method == 'POST':
        numero_cotacao = request.POST.get('numero_cotacao')
        cliente_id = request.POST.get('cliente_id')
        
        if numero_cotacao and cliente_id:
            cliente = get_object_or_404(Cliente, id=cliente_id)
            # Create the quotation header
            nova_cot = Cotacao.objects.create(
                numero_cotacao=numero_cotacao,
                cliente=cliente,
                vendedor=request.user # Assigns the logged-in user as the seller
            )
            # Redirect to the details page to add items
            return redirect('detalhes_cotacao', id=nova_cot.id) 
            
    # For GET requests, fetch clients for the dropdown
    clientes = Cliente.objects.all().order_by('nome_razao_social')
    return render(request, 'pcp/form_cotacao.html', {'clientes': clientes})

@login_required
def detalhes_cotacao(request, id):
    cotacao = get_object_or_404(Cotacao.objects.prefetch_related('itens_cotacao__produto'), id=id)

    if request.method == 'POST':
        produto_id = request.POST.get('produto_id')
        quantidade = request.POST.get('quantidade')
        preco_unitario_str = request.POST.get('preco_unitario') # Pega como string

        if produto_id and quantidade and preco_unitario_str:
            produto = get_object_or_404(Produto, id=produto_id)
            try:
                # Limpa a string do preço (remove R$, espaços) e substitui vírgula por ponto
                preco_unitario_limpo = preco_unitario_str.replace('R$', '').replace('.', '').replace(',', '.').strip()
                preco_unit_decimal = decimal.Decimal(preco_unitario_limpo)
                qtd_int = int(quantidade)

                ItemCotacao.objects.create(
                    cotacao=cotacao,
                    produto=produto,
                    quantidade=qtd_int,
                    preco_unitario=preco_unit_decimal
                )
                # O recálculo do total é feito automaticamente no ItemCotacao.save()
                messages.success(request, f"Item '{produto.codigo}' adicionado com sucesso.")
                return redirect('detalhes_cotacao', id=cotacao.id) 
            except (ValueError, decimal.InvalidOperation):
                messages.error(request, "Valor inválido para Quantidade ou Preço Unitário. Use '.' ou ',' para centavos.")
        else:
            messages.error(request, "Preencha todos os campos (Produto, Quantidade, Preço) para adicionar o item.")

        # Se deu erro, recarrega a página mostrando a mensagem
        # Precisamos buscar os produtos novamente para o contexto
        produtos_disponiveis = Produto.objects.all().order_by('codigo')
        contexto = {
            'cotacao': cotacao,
            'produtos_disponiveis': produtos_disponiveis,
        }
        return render(request, 'pcp/detalhes_cotacao.html', contexto)


    # Lógica GET (quando a página é carregada normalmente)
    produtos_disponiveis = Produto.objects.all().order_by('codigo')
    contexto = {
        'cotacao': cotacao,
        'produtos_disponiveis': produtos_disponiveis,
    }
    return render(request, 'pcp/detalhes_cotacao.html', contexto)

@login_required
def aprovar_cotacao(request, id):
    cotacao = get_object_or_404(Cotacao, id=id)
    # Só permite aprovar se estiver 'Em Aberto'
    if cotacao.status == 'ABERTA':
        cotacao.status = 'APROVADA'
        cotacao.save()
        messages.success(request, f"Cotação {cotacao.numero_cotacao} aprovada com sucesso.")
    else:
        messages.error(request, "Apenas cotações 'Em Aberto' podem ser aprovadas.")
    return redirect('detalhes_cotacao', id=id)

@login_required
def cancelar_cotacao(request, id):
    cotacao = get_object_or_404(Cotacao, id=id)
    # Só permite cancelar se estiver 'Em Aberto'
    if cotacao.status == 'ABERTA':
        cotacao.status = 'CANCELADA'
        cotacao.save()
        messages.success(request, f"Cotação {cotacao.numero_cotacao} cancelada.")
    else:
        messages.error(request, "Apenas cotações 'Em Aberto' podem ser canceladas.")
    return redirect('detalhes_cotacao', id=id)
    
@login_required
@transaction.atomic 
def gerar_venda_de_cotacao(request, cotacao_id):
    cotacao = get_object_or_404(Cotacao.objects.prefetch_related('itens_cotacao__produto'), id=cotacao_id)

    if cotacao.status != 'APROVADA':
        messages.error(request, "Apenas cotações APROVADAS podem gerar uma Venda.")
        return redirect('detalhes_cotacao', id=cotacao.id)

    venda_existente = Venda.objects.filter(numero_pedido=f"COT-{cotacao.numero_cotacao}").first()
    if venda_existente:
         messages.warning(request, f"Já existe uma Venda ({venda_existente.numero_pedido}) gerada para esta cotação.")
         return redirect('detalhes_venda', id=venda_existente.id)

    # 1. Cria o cabeçalho da Venda SEM calcular totais complexos ainda
    nova_venda = Venda.objects.create(
        numero_pedido=f"COT-{cotacao.numero_cotacao}", 
        cliente=cotacao.cliente,
        vendedor=cotacao.vendedor,
        data_venda=timezone.now(),
        # O valor_total_bruto começará como 0 (o default)
    )

    # 2. Prepara os Itens da Venda
    itens_para_criar = []
    valor_bruto_calculado = decimal.Decimal('0.00')
    for item_cotacao in cotacao.itens_cotacao.all():
        preco_total_item_calculado = item_cotacao.quantidade * item_cotacao.preco_unitario
        valor_bruto_calculado += preco_total_item_calculado # Soma o valor bruto aqui
        itens_para_criar.append(
            ItemVenda(
                venda=nova_venda, # Associa com a Venda já salva
                produto=item_cotacao.produto,
                quantidade=item_cotacao.quantidade,
                preco_unitario=item_cotacao.preco_unitario,
                preco_total_item=preco_total_item_calculado
            )
        )

    # 3. Cria os itens (não chama o save individual)
    if itens_para_criar:
        ItemVenda.objects.bulk_create(itens_para_criar)

    # 4. AGORA SIM, atualiza os totais da Venda com base nos itens criados
    nova_venda.valor_total_bruto = valor_bruto_calculado
    nova_venda.save() # Chama o save() que agora recalculará desconto e líquido corretamente

    messages.success(request, f"Venda {nova_venda.numero_pedido} gerada com sucesso a partir da Cotação {cotacao.numero_cotacao}.")

    return redirect('detalhes_venda', id=nova_venda.id)

@login_required
def detalhes_venda(request, id):
    venda = get_object_or_404(Venda.objects.prefetch_related('itens_venda__produto'), id=id)

    if request.method == 'POST':
        action = request.POST.get('action')

        # --- AÇÃO: Salvar alterações no CABEÇALHO da Venda ---
        if action == 'salvar_cabecalho': 
            try:
                desconto_str = request.POST.get('desconto_percentual', '0').replace(',', '.')
                venda.desconto_percentual = decimal.Decimal(desconto_str)
            except (ValueError, decimal.InvalidOperation):
                venda.desconto_percentual = decimal.Decimal('0.00')
                messages.error(request, "Valor inválido para Desconto (%). Use '.' ou ',' para decimais.")

            venda.forma_pagamento = request.POST.get('forma_pagamento')
            venda.forma_envio = request.POST.get('forma_envio')
            venda.observacoes = request.POST.get('observacoes')
            try:
                venda.numero_parcelas = int(request.POST.get('numero_parcelas', 1))
                if venda.numero_parcelas < 1: venda.numero_parcelas = 1 
            except ValueError:
                 venda.numero_parcelas = 1
                 messages.error(request, "Número de parcelas inválido.")

            venda.save() # O save() da Venda agora faz todos os cálculos
            messages.success(request, "Detalhes da venda atualizados.")
            return redirect('detalhes_venda', id=venda.id)

        # --- AÇÃO: Adicionar um novo ITEM à Venda ---
        elif action == 'adicionar_item':
            produto_id = request.POST.get('produto_id')
            quantidade = request.POST.get('quantidade')
            preco_unitario_str = request.POST.get('preco_unitario')

            if produto_id and quantidade and preco_unitario_str:
                produto = get_object_or_404(Produto, id=produto_id)
                try:
                    preco_unitario_limpo = preco_unitario_str.replace('R$', '').replace('.', '').replace(',', '.').strip()
                    preco_unit_decimal = decimal.Decimal(preco_unitario_limpo)
                    qtd_int = int(quantidade)

                    ItemVenda.objects.create( # O save() do ItemVenda recalculará o total da Venda
                        venda=venda, 
                        produto=produto,
                        quantidade=qtd_int,
                        preco_unitario=preco_unit_decimal
                    )
                    messages.success(request, f"Item '{produto.codigo}' adicionado com sucesso.")
                    return redirect('detalhes_venda', id=venda.id) 
                except (ValueError, decimal.InvalidOperation):
                    messages.error(request, "Valor inválido para Quantidade ou Preço Unitário. Use '.' ou ',' para centavos.")
            else:
                messages.error(request, "Preencha todos os campos (Produto, Quantidade, Preço) para adicionar o item.")

            # Se deu erro ao adicionar item, recarrega o contexto
            produtos_disponiveis = Produto.objects.all().order_by('codigo')
            contexto = { 'venda': venda, 'produtos_disponiveis': produtos_disponiveis, 'formas_pagamento': Venda.FORMAS_PAGAMENTO, 'formas_envio': Venda.FORMAS_ENVIO}
            return render(request, 'pcp/detalhes_venda.html', contexto)

    # --- Lógica GET ---
    produtos_disponiveis = Produto.objects.all().order_by('codigo')
    contexto = {'venda': venda, 'produtos_disponiveis': produtos_disponiveis, 'formas_pagamento': Venda.FORMAS_PAGAMENTO, 'formas_envio': Venda.FORMAS_ENVIO}
    return render(request, 'pcp/detalhes_venda.html', contexto)

@login_required
def nova_venda_direta(request):
    if request.method == 'POST':
        numero_pedido = request.POST.get('numero_pedido')
        cliente_id = request.POST.get('cliente_id')

        if numero_pedido and cliente_id:
            # Valida se o número do pedido já existe
            if Venda.objects.filter(numero_pedido=numero_pedido).exists():
                messages.error(request, f"O número de pedido '{numero_pedido}' já existe. Escolha outro.")
            else:
                cliente = get_object_or_404(Cliente, id=cliente_id)
                nova_venda = Venda.objects.create(
                    numero_pedido=numero_pedido,
                    cliente=cliente,
                    vendedor=request.user # Associa ao vendedor logado
                    # Os totais começam como zero por padrão
                )
                # Redireciona para a tela de detalhes para adicionar itens
                return redirect('detalhes_venda', id=nova_venda.id)

    # Para GET, busca os clientes para o dropdown
    clientes = Cliente.objects.all().order_by('nome_razao_social')
    contexto = {'clientes': clientes}
    return render(request, 'pcp/form_venda_direta.html', contexto)

@login_required
def lista_vendas(request):
    vendas = Venda.objects.select_related('cliente', 'vendedor').all().order_by('-data_venda')
    contexto = {'vendas': vendas}
    return render(request, 'pcp/lista_vendas.html', contexto)

@login_required
def editar_item_venda(request, id):
    item_venda = get_object_or_404(ItemVenda.objects.select_related('venda', 'produto'), id=id)

    if request.method == 'POST':
        try:
            quantidade = int(request.POST.get('quantidade'))
            preco_unitario_str = request.POST.get('preco_unitario').replace('R$', '').replace('.', '').replace(',', '.').strip()
            preco_unitario = decimal.Decimal(preco_unitario_str)

            if quantidade > 0:
                item_venda.quantidade = quantidade
                item_venda.preco_unitario = preco_unitario
                item_venda.save() # O save do ItemVenda já recalcula o total da Venda
                messages.success(request, "Item da venda atualizado com sucesso.")
            else:
                messages.error(request, "Quantidade deve ser maior que zero.")

        except (ValueError, decimal.InvalidOperation):
             messages.error(request, "Valores inválidos para quantidade ou preço.")

        return redirect('detalhes_venda', id=item_venda.venda.id)

    # Se for GET, apenas mostra o formulário preenchido
    contexto = {'item_venda': item_venda}
    return render(request, 'pcp/form_item_venda.html', contexto)

@login_required
def deletar_item_venda(request, id):
    item_venda = get_object_or_404(ItemVenda, id=id)
    venda_id = item_venda.venda.id # Guarda o ID da venda pai antes de deletar
    item_venda.delete() # O delete do ItemVenda já recalcula o total da Venda
    messages.success(request, "Item removido da venda com sucesso.")
    return redirect('detalhes_venda', id=venda_id)

@login_required
def vendas_dashboard(request):

    # 1 & 4. KPI: Vendas por Vendedor (Valor e Quantidade)
    vendas_por_vendedor = Venda.objects.values('vendedor__username').annotate(
        total_valor=Sum('valor_final_com_taxas'),
        total_vendas=Count('id')
    ).order_by('-total_valor') # Ordena pelo valor

    labels_vendedor = [item['vendedor__username'] for item in vendas_por_vendedor]
    # Converte Decimal para float para ser aceito pelo JSON e Chart.js
    data_vendedor_valor = [float(item['total_valor'] or 0) for item in vendas_por_vendedor] 
    data_vendedor_qtd = [item['total_vendas'] for item in vendas_por_vendedor]


    # 2. KPI: Itens Mais Vendidos (Quantidade)
    itens_vendidos = ItemVenda.objects.values('produto__codigo').annotate(
        total_qtd=Sum('quantidade')
    ).order_by('-total_qtd')[:10] # Top 10

    labels_itens = [item['produto__codigo'] for item in itens_vendidos]
    data_itens = [item['total_qtd'] for item in itens_vendidos]


    # 3. KPI: Vendas por Período (Valor Total - Agrupado por Mês)
    vendas_por_mes = Venda.objects.annotate(
        mes=TruncMonth('data_venda')
    ).values('mes').annotate(
        total_mes=Sum('valor_final_com_taxas')
    ).order_by('mes')

    # Formata a data para ser legível (Ex: Jan/2025)
    labels_mes = [item['mes'].strftime('%b/%Y') for item in vendas_por_mes]
    data_mes = [float(item['total_mes'] or 0) for item in vendas_por_mes]


    contexto = {
        'labels_vendedor': json.dumps(labels_vendedor),
        'data_vendedor_valor': json.dumps(data_vendedor_valor),
        'data_vendedor_qtd': json.dumps(data_vendedor_qtd),

        'labels_itens': json.dumps(labels_itens),
        'data_itens': json.dumps(data_itens),

        'labels_mes': json.dumps(labels_mes),
        'data_mes': json.dumps(data_mes),
    }
    return render(request, 'pcp/vendas_dashboard.html', contexto)