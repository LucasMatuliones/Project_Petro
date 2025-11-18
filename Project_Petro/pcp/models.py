from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
import decimal
from django.db.models import Sum # Importação para o cálculo do total da cotação

# --- Nossos Cadastros Base ---

class Maquina(models.Model):
    STATUS_CHOICES = [('OPERACIONAL', 'Operacional'),('EM_MANUTENCAO', 'Em Manutenção'),('INATIVA', 'Inativa')]
    nome = models.CharField(max_length=100)
    modelo = models.CharField(max_length=100, blank=True, null=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='OPERACIONAL')
    def __str__(self): return self.nome

class Processo(models.Model):
    nome = models.CharField(max_length=100, unique=True, verbose_name="Nome do Processo")
    descricao = models.TextField(blank=True, null=True, verbose_name="Descrição (Opcional)")
    maquina = models.ForeignKey(Maquina, on_delete=models.SET_NULL, blank=True, null=True, verbose_name="Máquina Padrão")
    def __str__(self): return self.nome

class Produto(models.Model):
    codigo = models.CharField(max_length=50, unique=True, verbose_name="Código do Produto")
    descricao = models.CharField(max_length=200)
    estoque_atual = models.PositiveIntegerField(default=0, verbose_name="Estoque Atual")
    def __str__(self): return f"{self.codigo} - {self.descricao}"

class Material(models.Model):
    FORMATO_CHOICES = [('BARRA', 'Barra'),('CHAPA', 'Chapa'),('COMPONENTE', 'Componente Avulso / Peça')]
    UNIDADE_CHOICES = [('KG', 'Quilograma (kg)'),('METRO', 'Metro (m)'),('UNIDADE', 'Unidade (un)')]
    descricao = models.CharField(max_length=200)
    tipo_material = models.CharField(max_length=100, help_text="Ex: Aço Inox 304, Alumínio 6061")
    formato = models.CharField(max_length=20, choices=FORMATO_CHOICES)
    unidade_baixa = models.CharField(max_length=20, choices=UNIDADE_CHOICES, verbose_name="Unidade de Baixa")
    dimensao_polegada = models.CharField(max_length=50, blank=True, null=True, verbose_name="Dimensão (polegadas)")
    dimensao_mm = models.CharField(max_length=50, blank=True, null=True, verbose_name="Dimensão (mm)")
    estoque_atual = models.DecimalField(max_digits=10, decimal_places=3, default=0.0)
    def __str__(self): return self.descricao

class MotivoParada(models.Model):
    motivo = models.CharField(max_length=150, unique=True, verbose_name="Motivo da Parada")
    def __str__(self): return self.motivo

class MotivoRefugo(models.Model):
    motivo = models.CharField(max_length=150, unique=True, verbose_name="Motivo do Refugo")
    def __str__(self): return self.motivo

class Cliente(models.Model): # Definição CORRETA e LIMPA do Cliente
    TIPOS_PESSOA = [('PF', 'Pessoa Física'), ('PJ', 'Pessoa Jurídica')]
    nome_razao_social = models.CharField(max_length=200, verbose_name="Nome / Razão Social")
    cpf_cnpj = models.CharField(max_length=18, unique=True, verbose_name="CPF / CNPJ")
    tipo_pessoa = models.CharField(max_length=2, choices=TIPOS_PESSOA, default='PJ')
    email = models.EmailField(max_length=100, blank=True, null=True)
    telefone = models.CharField(max_length=20, blank=True, null=True)
    endereco = models.CharField(max_length=255, blank=True, null=True, verbose_name="Endereço")
    cidade = models.CharField(max_length=100, blank=True, null=True)
    estado = models.CharField(max_length=2, blank=True, null=True) # Sigla UF
    cep = models.CharField(max_length=10, blank=True, null=True, verbose_name="CEP")
    def __str__(self): return self.nome_razao_social

# --- Modelos de Movimentação e Estrutura ---

class OrdemProducao(models.Model):
    STATUS_CHOICES = [('AGUARDANDO', 'Aguardando Liberação'),('LIBERADA', 'Liberada para Produção'),('EM_ANDAMENTO', 'Em Andamento'),('CONCLUIDA', 'Concluída'),('FECHADA', 'Fechada (Estoque Lançado)'),('CANCELADA', 'Cancelada')]
    numero_op = models.CharField(max_length=50, unique=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='AGUARDANDO')
    data_criacao = models.DateTimeField(default=timezone.now)
    def __str__(self): return self.numero_op

class ItemOrdemProducao(models.Model):
    STATUS_CHOICES = [('PENDENTE', 'Pendente'),('EM_PRODUCAO', 'Em Produção'),('FINALIZADO', 'Finalizado com Apontamento')]
    ordem_producao = models.ForeignKey(OrdemProducao, on_delete=models.CASCADE, related_name='itens')
    produto = models.ForeignKey(Produto, on_delete=models.PROTECT)
    quantidade = models.IntegerField(verbose_name="Quantidade a Produzir")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDENTE')
    quantidade_produzida = models.IntegerField(default=0, verbose_name="Quantidade Produzida")
    quantidade_refugo = models.IntegerField(default=0, verbose_name="Quantidade Refugada")
    motivo_refugo = models.ForeignKey(MotivoRefugo, on_delete=models.SET_NULL, blank=True, null=True)
    def __str__(self): return f"{self.quantidade}x {self.produto.codigo} na {self.ordem_producao.numero_op}"

class Estrutura(models.Model):
    produto_pai = models.ForeignKey(Produto, on_delete=models.CASCADE, related_name='estrutura_componentes')
    sequencia = models.PositiveIntegerField(verbose_name="Sequência")
    componente_material = models.ForeignKey(Material, on_delete=models.PROTECT, verbose_name="Material", blank=True, null=True)
    componente_produto = models.ForeignKey(Produto, on_delete=models.PROTECT, verbose_name="Sub-componente", related_name='usado_em', blank=True, null=True)
    processo_servico = models.ForeignKey(Processo, on_delete=models.PROTECT, verbose_name="Serviço", blank=True, null=True)
    quantidade = models.DecimalField(max_digits=10, decimal_places=3, blank=True, null=True)
    class Meta: ordering = ['sequencia']
    def __str__(self):
        if self.componente_material: return f"Etapa {self.sequencia}: Material {self.componente_material.descricao}"
        elif self.componente_produto: return f"Etapa {self.sequencia}: Sub-componente {self.componente_produto.codigo}"
        else: return f"Etapa {self.sequencia}: Serviço {self.processo_servico.nome}"

class Roteiro(models.Model): # Mantido por histórico, mas não usado ativamente na nova estrutura
    estrutura = models.ForeignKey(Estrutura, on_delete=models.CASCADE, related_name='roteiro')
    processo = models.ForeignKey(Processo, on_delete=models.PROTECT)
    sequencia = models.PositiveIntegerField(verbose_name="Sequência")
    class Meta: ordering = ['sequencia']
    def __str__(self): return f"Etapa {self.sequencia}: {self.processo.nome}"

class ApontamentoProducao(models.Model):
    STATUS_CHOICES = [('PENDENTE', 'Pendente'),('EM_ANDAMENTO', 'Em Andamento'),('PAUSADO', 'Pausado'),('CONCLUIDO', 'Concluído')]
    ordem_producao = models.ForeignKey(OrdemProducao, on_delete=models.CASCADE, related_name='apontamentos_op')
    roteiro = models.ForeignKey(Roteiro, on_delete=models.CASCADE, related_name='apontamentos') # Ajustar se Roteiro for removido
    operador = models.ForeignKey(User, on_delete=models.PROTECT, verbose_name="Operador")
    data_hora_inicio = models.DateTimeField(null=True, blank=True)
    data_hora_fim = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDENTE')
    def __str__(self): return f"Apontamento de {self.operador.username} em {self.roteiro.processo.nome}"

class RegistroParada(models.Model):
    apontamento = models.ForeignKey(ApontamentoProducao, on_delete=models.CASCADE, related_name='paradas')
    motivo = models.ForeignKey(MotivoParada, on_delete=models.PROTECT, verbose_name="Motivo")
    data_hora_inicio_parada = models.DateTimeField()
    data_hora_fim_parada = models.DateTimeField(null=True, blank=True)
    def __str__(self): return f"Parada em {self.apontamento} por {self.motivo.motivo}"

# --- NOVOS MODELOS DE VENDAS (ORDEM CORRETA) ---
class Cotacao(models.Model):
    STATUS_CHOICES = [('ABERTA', 'Em Aberto'),('APROVADA', 'Aprovada'),('CANCELADA', 'Cancelada')]
    numero_cotacao = models.CharField(max_length=50, unique=True, verbose_name="Número da Cotação")
    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, verbose_name="Cliente")
    vendedor = models.ForeignKey(User, on_delete=models.PROTECT, verbose_name="Vendedor")
    data_cotacao = models.DateTimeField(default=timezone.now, verbose_name="Data da Cotação")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='ABERTA')
    valor_total = models.DecimalField(max_digits=12, decimal_places=2, default=0.00, verbose_name="Valor Total")
    def __str__(self): return f"Cotação {self.numero_cotacao} - {self.cliente.nome_razao_social}"

class ItemCotacao(models.Model):
    cotacao = models.ForeignKey(Cotacao, on_delete=models.CASCADE, related_name='itens_cotacao')
    produto = models.ForeignKey(Produto, on_delete=models.PROTECT, verbose_name="Produto")
    quantidade = models.PositiveIntegerField(verbose_name="Quantidade")
    preco_unitario = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="Preço Unitário")
    preco_total_item = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="Preço Total do Item")
    def save(self, *args, **kwargs):
        self.preco_total_item = self.quantidade * self.preco_unitario
        super().save(*args, **kwargs)
        cotacao_pai = self.cotacao
        cotacao_pai.valor_total = cotacao_pai.itens_cotacao.aggregate(Sum('preco_total_item'))['preco_total_item__sum'] or 0.00
        cotacao_pai.save()
    def __str__(self): return f"{self.quantidade}x {self.produto.codigo} na Cotação {self.cotacao.numero_cotacao}"

class Venda(models.Model):
    FORMAS_PAGAMENTO = [('PIX', 'PIX'),('BOLETO', 'Boleto Bancário'),('CARTAO_CR', 'Cartão de Crédito'),('CARTAO_DB', 'Cartão de Débito'),('DINHEIRO', 'Dinheiro'),('TRANSF', 'Transferência Bancária'),('OUTRO', 'Outro')]
    FORMAS_ENVIO = [('RETIRA', 'Retira no Local'),('CORREIOS', 'Correios'),('TRANSPORTADORA', 'Transportadora'),('MOTOBOY', 'Motoboy'),('NOSSO', 'Entrega Própria'),('OUTRO', 'Outro')]

    numero_pedido = models.CharField(max_length=50, unique=True, verbose_name="Número do Pedido")
    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, verbose_name="Cliente") 
    vendedor = models.ForeignKey(User, on_delete=models.PROTECT, verbose_name="Vendedor")
    data_venda = models.DateTimeField(default=timezone.now, verbose_name="Data da Venda")

    valor_total_bruto = models.DecimalField(max_digits=12, decimal_places=2, default=0.00, verbose_name="Valor Bruto (Itens)")
    desconto_percentual = models.DecimalField(max_digits=5, decimal_places=2, default=0.00, verbose_name="Desconto (%)")
    valor_desconto = models.DecimalField(max_digits=12, decimal_places=2, default=0.00, verbose_name="Valor do Desconto")
    valor_total_liquido = models.DecimalField(max_digits=12, decimal_places=2, default=0.00, verbose_name="Valor Líquido (Após Desconto)")

    forma_pagamento = models.CharField(max_length=50, choices=FORMAS_PAGAMENTO, verbose_name="Forma de Pagamento", blank=True, null=True)
    numero_parcelas = models.PositiveIntegerField(default=1, verbose_name="Nº de Parcelas")
    taxa_parcelamento_percentual = models.DecimalField(max_digits=5, decimal_places=2, default=2.00, verbose_name="Taxa Parcelamento (%)") 
    valor_taxa_parcelamento = models.DecimalField(max_digits=12, decimal_places=2, default=0.00, verbose_name="Valor Taxa Parcelamento")

    valor_final_com_taxas = models.DecimalField(max_digits=12, decimal_places=2, default=0.00, verbose_name="Valor Final (Com Taxas)")
    forma_envio = models.CharField(max_length=50, choices=FORMAS_ENVIO, verbose_name="Forma de Envio", blank=True, null=True)
    observacoes = models.TextField(blank=True, null=True, verbose_name="Observações")

    def _perform_calculations(self):
        """Lógica centralizada para calcular todos os valores."""
        # 1. Calcula o Valor Bruto (soma dos itens)
        if self.pk: # Só calcula se a venda já existe no banco
            total_itens = self.itens_venda.aggregate(total=Sum('preco_total_item'))['total'] or decimal.Decimal('0.00')
            self.valor_total_bruto = total_itens
        else:
            self.valor_total_bruto = decimal.Decimal('0.00') # Começa zerado se for novo

        # Garante que os percentuais são Decimais
        desconto_perc = decimal.Decimal(self.desconto_percentual or '0.00')
        taxa_perc = decimal.Decimal(self.taxa_parcelamento_percentual or '0.00')
        cem = decimal.Decimal('100')

        # 2. Calcula Desconto e Líquido
        self.valor_desconto = (self.valor_total_bruto * desconto_perc / cem).quantize(decimal.Decimal('0.01'), rounding=decimal.ROUND_HALF_UP)
        self.valor_total_liquido = self.valor_total_bruto - self.valor_desconto

        # 3. Calcula Taxa de Parcelamento (APENAS se aplicável)
        self.valor_taxa_parcelamento = decimal.Decimal('0.00') # Zera por padrão
        if self.forma_pagamento in ['BOLETO', 'CARTAO_CR'] and self.numero_parcelas > 1:
            self.valor_taxa_parcelamento = (self.valor_total_liquido * taxa_perc / cem).quantize(decimal.Decimal('0.01'), rounding=decimal.ROUND_HALF_UP)

        # 4. Calcula Total Final
        self.valor_final_com_taxas = self.valor_total_liquido + self.valor_taxa_parcelamento

    def save(self, *args, **kwargs):
        self._perform_calculations() # Calcula tudo antes de salvar
        super().save(*args, **kwargs)

    def __str__(self): 
        return f"Pedido {self.numero_pedido} - {self.cliente.nome_razao_social}"

class ItemVenda(models.Model):
    venda = models.ForeignKey(Venda, on_delete=models.CASCADE, related_name='itens_venda')
    produto = models.ForeignKey(Produto, on_delete=models.PROTECT, verbose_name="Produto Vendido")
    quantidade = models.PositiveIntegerField(verbose_name="Quantidade")
    preco_unitario = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="Preço Unitário")
    preco_total_item = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="Preço Total do Item")

    def save(self, *args, **kwargs):
        self.preco_total_item = self.quantidade * self.preco_unitario
        super().save(*args, **kwargs) # Salva o item PRIMEIRO
        # AGORA que o item foi salvo/atualizado, manda a Venda PAI recalcular seus totais
        if hasattr(self, 'venda') and self.venda.pk:
             self.venda.save(update_fields=['valor_total_bruto', 'valor_desconto', 'valor_total_liquido', 'valor_taxa_parcelamento', 'valor_final_com_taxas']) 

    def delete(self, *args, **kwargs):
         venda_pai = self.venda # Guarda a referência antes de deletar
         super().delete(*args, **kwargs)
         # Recalcula totais da Venda pai APÓS deletar o item
         if venda_pai.pk:
             venda_pai.save(update_fields=['valor_total_bruto', 'valor_desconto', 'valor_total_liquido', 'valor_taxa_parcelamento', 'valor_final_com_taxas'])

    def __str__(self): 
        return f"{self.quantidade}x {self.produto.codigo} no Pedido {self.venda.numero_pedido}"

