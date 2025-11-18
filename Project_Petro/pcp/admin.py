from django.contrib import admin
from .models import (
    Maquina, Processo, Produto, Material, MotivoParada, MotivoRefugo,
    OrdemProducao, ItemOrdemProducao, Estrutura, Roteiro,
    ApontamentoProducao, RegistroParada, Cliente, Cotacao, ItemCotacao,
    Venda, ItemVenda
)


@admin.register(Maquina)
class MaquinaAdmin(admin.ModelAdmin):
    list_display = ('nome', 'modelo', 'status')
    list_filter = ('status',)
    search_fields = ('nome', 'modelo')


@admin.register(Processo)
class ProcessoAdmin(admin.ModelAdmin):
    list_display = ('nome', 'maquina', 'descricao')
    list_filter = ('maquina',)
    search_fields = ('nome', 'descricao')


@admin.register(Produto)
class ProdutoAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'descricao', 'estoque_atual')
    search_fields = ('codigo', 'descricao')
    list_filter = ('estoque_atual',)


@admin.register(Material)
class MaterialAdmin(admin.ModelAdmin):
    list_display = ('descricao', 'tipo_material', 'formato', 'unidade_baixa', 'estoque_atual')
    list_filter = ('formato', 'unidade_baixa')
    search_fields = ('descricao', 'tipo_material')


@admin.register(MotivoParada)
class MotivoParadaAdmin(admin.ModelAdmin):
    list_display = ('motivo',)
    search_fields = ('motivo',)


@admin.register(MotivoRefugo)
class MotivoRefugoAdmin(admin.ModelAdmin):
    list_display = ('motivo',)
    search_fields = ('motivo',)


@admin.register(Cliente)
class ClienteAdmin(admin.ModelAdmin):
    list_display = ('nome_razao_social', 'cpf_cnpj', 'tipo_pessoa', 'email', 'telefone')
    list_filter = ('tipo_pessoa', 'estado')
    search_fields = ('nome_razao_social', 'cpf_cnpj', 'email')


class ItemOrdemProducaoInline(admin.TabularInline):
    model = ItemOrdemProducao
    extra = 1


@admin.register(OrdemProducao)
class OrdemProducaoAdmin(admin.ModelAdmin):
    list_display = ('numero_op', 'status', 'data_criacao')
    list_filter = ('status', 'data_criacao')
    search_fields = ('numero_op',)
    inlines = [ItemOrdemProducaoInline]
    date_hierarchy = 'data_criacao'


@admin.register(Estrutura)
class EstruturaAdmin(admin.ModelAdmin):
    list_display = ('produto_pai', 'sequencia', 'componente_material', 'componente_produto', 'processo_servico', 'quantidade')
    list_filter = ('produto_pai',)
    search_fields = ('produto_pai__codigo', 'produto_pai__descricao')


class ItemCotacaoInline(admin.TabularInline):
    model = ItemCotacao
    extra = 1


@admin.register(Cotacao)
class CotacaoAdmin(admin.ModelAdmin):
    list_display = ('numero_cotacao', 'cliente', 'vendedor', 'status', 'valor_total', 'data_cotacao')
    list_filter = ('status', 'data_cotacao')
    search_fields = ('numero_cotacao', 'cliente__nome_razao_social')
    inlines = [ItemCotacaoInline]
    date_hierarchy = 'data_cotacao'


class ItemVendaInline(admin.TabularInline):
    model = ItemVenda
    extra = 1


@admin.register(Venda)
class VendaAdmin(admin.ModelAdmin):
    list_display = ('numero_pedido', 'cliente', 'vendedor', 'data_venda', 'valor_total_liquido', 'forma_pagamento')
    list_filter = ('forma_pagamento', 'forma_envio', 'data_venda')
    search_fields = ('numero_pedido', 'cliente__nome_razao_social')
    inlines = [ItemVendaInline]
    date_hierarchy = 'data_venda'
    readonly_fields = ('valor_total_bruto', 'valor_desconto', 'valor_total_liquido', 
                      'valor_taxa_parcelamento', 'valor_final_com_taxas')