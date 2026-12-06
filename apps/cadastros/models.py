from django.core.exceptions import ValidationError
from django.db import models, transaction
from simple_history.models import HistoricalRecords

from .documentos import normalizar_documento, validar_documento


class TipoPessoa(models.TextChoices):
    PF = "PF", "Pessoa"
    PJ = "PJ", "Empresa"


SIGLAS_UF = (
    "AC",
    "AL",
    "AP",
    "AM",
    "BA",
    "CE",
    "DF",
    "ES",
    "GO",
    "MA",
    "MT",
    "MS",
    "MG",
    "PA",
    "PB",
    "PR",
    "PE",
    "PI",
    "RJ",
    "RN",
    "RS",
    "RO",
    "RR",
    "SC",
    "SP",
    "SE",
    "TO",
)
UFS = [(sigla, sigla) for sigla in SIGLAS_UF]


class Cliente(models.Model):
    # Pedido do Lucas (19/10/2026): nenhum campo do cadastro de cliente é obrigatório (decisão 27).
    # O nome e o documento são informativos; quem vende completa quando tiver a informação.
    tipo = models.CharField("Tipo", max_length=2, choices=TipoPessoa, default=TipoPessoa.PJ)
    nome = models.CharField("Nome", max_length=200, blank=True)
    # null=True além de blank=True: em branco vira None (clean() abaixo), porque o PostgreSQL
    # permite vários NULL numa coluna "unique", mas não vários "" (string vazia).
    documento = models.CharField("CPF/CNPJ", max_length=14, unique=True, blank=True, null=True)
    telefone = models.CharField("Telefone 1", max_length=30, blank=True)
    telefone2 = models.CharField(
        "Telefone 2", max_length=30, blank=True, help_text="Para contato pelo WhatsApp."
    )
    email = models.EmailField("E-mail", blank=True)
    exige_nf = models.BooleanField(
        "NF", default=False, help_text="Marque quando o cliente exige nota fiscal."
    )
    cep = models.CharField("CEP", max_length=8, blank=True)
    logradouro = models.CharField("Logradouro", max_length=200, blank=True)
    numero = models.CharField("Número", max_length=20, blank=True)
    complemento = models.CharField("Complemento", max_length=100, blank=True)
    bairro = models.CharField("Bairro", max_length=100, blank=True)
    cidade = models.CharField("Cidade", max_length=100, blank=True)
    uf = models.CharField("UF", max_length=2, choices=UFS, blank=True)
    observacoes = models.TextField("Observações", blank=True)
    ativo = models.BooleanField("Ativo", default=True)
    criado_em = models.DateTimeField("Criado em", auto_now_add=True)
    atualizado_em = models.DateTimeField("Atualizado em", auto_now=True)

    history = HistoricalRecords(excluded_fields=["atualizado_em"])

    class Meta:
        ordering = ["nome"]
        verbose_name = "cliente"
        verbose_name_plural = "clientes"

    def __str__(self):
        return self.nome or "(sem nome)"

    @property
    def codigo(self) -> int:
        return self.pk

    @property
    def contato(self) -> str:
        """Telefone 1, WhatsApp e e-mail, só o que estiver preenchido, para o detalhe do pedido."""
        partes = [
            self.telefone,
            f"WhatsApp {self.telefone2}" if self.telefone2 else "",
            self.email,
        ]
        return " · ".join(parte for parte in partes if parte)

    def clean(self):
        erros = {}
        if self.documento:
            try:
                self.documento = validar_documento(self.tipo, self.documento)
            except ValidationError as erro:
                erros["documento"] = erro.messages
        else:
            self.documento = None
        if self.cep:
            self.cep = normalizar_documento(self.cep)
            if not (len(self.cep) == 8 and self.cep.isdigit()):
                erros["cep"] = "CEP inválido: informe os 8 dígitos."
        if erros:
            raise ValidationError(erros)


CAMPOS_DOS_MOVIMENTOS = frozenset({"estoque", "custo_medio"})


class Produto(models.Model):
    codigo = models.CharField(
        "Código",
        max_length=30,
        unique=True,
        error_messages={"unique": "Já existe um produto com este código."},
    )
    # Decisão 28 (06/12/2026): no produto, só o código é obrigatório. Sem descrição, as telas
    # mostram só o código; o preço em branco vale R$ 0,00 (ProdutoForm).
    descricao = models.CharField("Descrição", max_length=200, blank=True)
    marca = models.CharField("Marca", max_length=60, blank=True)
    preco = models.DecimalField("Preço", max_digits=12, decimal_places=2)
    # Só os movimentos de estoque (Tarefa 12) mudam estes dois campos.
    custo_medio = models.DecimalField(
        "Custo médio", max_digits=14, decimal_places=4, default=0, editable=False
    )
    estoque = models.IntegerField("Estoque", default=0, editable=False)
    ativo = models.BooleanField("Ativo", default=True)
    criado_em = models.DateTimeField("Criado em", auto_now_add=True)
    atualizado_em = models.DateTimeField("Atualizado em", auto_now=True)

    history = HistoricalRecords(excluded_fields=["estoque", "custo_medio", "atualizado_em"])

    class Meta:
        ordering = ["codigo"]
        verbose_name = "produto"
        verbose_name_plural = "produtos"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(estoque__gte=0), name="produto_estoque_nao_negativo"
            ),
            models.CheckConstraint(
                condition=models.Q(preco__gte=0), name="produto_preco_nao_negativo"
            ),
        ]

    def __str__(self):
        return f"{self.codigo} - {self.descricao}" if self.descricao else self.codigo

    def save(self, *args, **kwargs):
        self.codigo = (self.codigo or "").strip().upper()
        if (
            self.pk is not None
            and kwargs.get("update_fields") is None
            and not kwargs.get("force_insert")
        ):
            # Um save() completo (formulário, painel de manutenção) regravaria o estoque e o custo
            # lidos quando a instância foi carregada e desfaria um movimento feito nesse meio
            # tempo. Esses dois só são gravados pelos movimentos (update() em estoque/services.py).
            # Vale pelo pk, não por _state.adding: o "reverter" do simple-history monta uma
            # instância nova com o pk de um produto existente.
            adiados = self.get_deferred_fields()
            kwargs["update_fields"] = [
                campo.name
                for campo in self._meta.concrete_fields
                if not campo.primary_key
                and campo.name not in CAMPOS_DOS_MOVIMENTOS
                and campo.attname not in adiados
            ]
            try:
                # Savepoint: o save_base marca a transação como quebrada ao levantar o erro.
                with transaction.atomic(using=kwargs.get("using")):
                    super().save(*args, **kwargs)
            except self.NotUpdated:
                # A linha não existe mais: o "reverter" do painel (simple-history) de um produto
                # apagado. Recria o produto com estoque e custo zerados (o padrão do modelo), e não
                # com o que a instância histórica carrega: como as chaves estrangeiras dos
                # movimentos são PROTECT, um produto que pôde ser apagado nunca teve movimento.
                kwargs.pop("update_fields")
                self.estoque = self._meta.get_field("estoque").get_default()
                self.custo_medio = self._meta.get_field("custo_medio").get_default()
                kwargs["force_insert"] = True
                super().save(*args, **kwargs)
            return
        super().save(*args, **kwargs)
