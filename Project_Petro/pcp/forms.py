# pcp/forms.py
from django import forms
from .models import Cliente
from validate_docbr import CPF, CNPJ # Importa as ferramentas de validação

class ClienteForm(forms.ModelForm):
    class Meta:
        model = Cliente
        fields = '__all__' # Inclui todos os campos do modelo no formulário

    def clean_cpf_cnpj(self):
        cpf_cnpj = self.cleaned_data.get('cpf_cnpj')
        tipo_pessoa = self.cleaned_data.get('tipo_pessoa')

        if not cpf_cnpj:
            raise forms.ValidationError("CPF/CNPJ é obrigatório.")

        # Remove caracteres não numéricos
        cpf_cnpj_numeros = ''.join(filter(str.isdigit, cpf_cnpj))

        if tipo_pessoa == 'PF':
            cpf_validator = CPF()
            if not cpf_validator.validate(cpf_cnpj_numeros):
                raise forms.ValidationError("CPF inválido. Verifique o número digitado.")
            # Retorna o CPF formatado ou apenas números, como preferir
            # return cpf_validator.mask(cpf_cnpj_numeros) 
            return cpf_cnpj_numeros # Retorna apenas números por padrão

        elif tipo_pessoa == 'PJ':
            cnpj_validator = CNPJ()
            if not cnpj_validator.validate(cpf_cnpj_numeros):
                raise forms.ValidationError("CNPJ inválido. Verifique o número digitado.")
            # Retorna o CNPJ formatado ou apenas números
            # return cnpj_validator.mask(cnpj_numeros)
            return cpf_cnpj_numeros # Retorna apenas números por padrão

        return cpf_cnpj # Caso tipo_pessoa seja algo inesperado

    def clean_estado(self):
        estado = self.cleaned_data.get('estado')
        if estado:
            return estado.upper() # Garante que a sigla do estado fique em maiúsculas
        return estado

    def clean_cep(self):
        cep = self.cleaned_data.get('cep')
        if cep:
             # Remove caracteres não numéricos
            return ''.join(filter(str.isdigit, cep))
        return cep