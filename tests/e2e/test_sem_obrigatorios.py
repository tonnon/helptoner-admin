import re
from decimal import Decimal

import pytest
from playwright.sync_api import expect

from apps.cadastros.models import Cliente, Produto
from apps.pedidos.models import Pedido
from tests.apoio import criar_cliente
from tests.e2e.conftest import entrar

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True, serialized_rollback=True)]

NOME = "ACEX Ass. Comercio Exterior SC Ltda"
MSG_SEM_ESTOQUE = "CTM4070/TF está sem estoque. Registre uma entrada no Estoque antes de vender."


def test_roteiro_do_marco_sem_campos_obrigatorios(pagina, live_server, administrador):
    """Os testes do Marco de 06/11/2026 (decisão 28), do cliente ao pedido de locação a R$ 0,00."""
    criar_cliente("Colégio Angelus Domus Ltda")
    entrar(pagina, live_server, administrador)

    # 1. Cliente: o cursor começa no nome, e o que se digita não vira CPF/CNPJ.
    pagina.goto(live_server.url + "/clientes/novo/")
    expect(pagina.get_by_label("Nome", exact=True)).to_be_focused()
    pagina.keyboard.type(NOME)
    expect(pagina.get_by_label("CPF/CNPJ")).to_have_value("")
    pagina.get_by_role("button", name="Salvar").click()
    pagina.wait_for_url(re.compile(r"/clientes/$"))
    assert Cliente.objects.filter(nome=NOME, documento=None).exists()

    # 2. Produto só com o código: sem descrição, sem marca e com preço R$ 0,00.
    pagina.goto(live_server.url + "/produtos/novo/")
    pagina.get_by_label("Código", exact=True).fill("ctm4070/tf")
    pagina.get_by_role("button", name="Salvar").click()
    pagina.wait_for_url(re.compile(r"/produtos/$"))
    produto = Produto.objects.get(codigo="CTM4070/TF")
    assert (produto.descricao, produto.preco) == ("", Decimal("0"))

    # 3. Pedido: sem estoque, o produto não pode ser escolhido e a mensagem diz o porquê.
    pagina.get_by_role("link", name="Pedidos", exact=True).click()
    pagina.get_by_role("button", name="+ Novo pedido").click()
    pagina.wait_for_url(re.compile(r"/pedidos/\d+/editar/"))
    rascunho = pagina.url
    pagina.get_by_placeholder("Buscar cliente por nome, CPF ou CNPJ").fill("angelus")
    pagina.get_by_role("option", name=re.compile("Angelus Domus")).click()
    campo = pagina.get_by_placeholder("Código ou nome do produto")
    campo.fill("CTM4070")
    expect(pagina.get_by_role("option", name=re.compile("Sem estoque"))).to_be_visible()
    pagina.get_by_role("button", name="Adicionar").click()
    expect(pagina.get_by_text(MSG_SEM_ESTOQUE)).to_be_visible()

    # 4. Entrada de estoque só com o código e a quantidade.
    pagina.goto(live_server.url + "/estoque/entrada/")
    pagina.get_by_label("Código do produto").fill("CTM4070/TF")
    pagina.get_by_label("Quantidade").fill("1")
    pagina.get_by_role("button", name="Registrar").click()
    expect(pagina.get_by_text("Entrada registrada: CTM4070/TF, 1 un.")).to_be_visible()
    produto.refresh_from_db()
    assert (produto.estoque, produto.custo_medio) == (1, Decimal("0"))

    # 5. De volta ao rascunho: o produto entra e o pedido é confirmado com R$ 0,00.
    pagina.goto(rascunho)
    campo = pagina.get_by_placeholder("Código ou nome do produto")
    campo.fill("CTM4070")
    expect(pagina.get_by_role("option", name=re.compile("1 disponível"))).to_be_visible()
    campo.press("Enter")
    pagina.get_by_label("Quantidade").press("Enter")
    expect(pagina.locator("#itens")).to_contain_text("CTM4070/TF")
    pagina.get_by_role("button", name="Confirmar pedido").click()
    expect(pagina.locator("#avisos").get_by_text("Pedido nº 1 confirmado")).to_be_visible()
    pedido = Pedido.objects.get()
    assert (pedido.status, pedido.total) == (Pedido.Status.CONFIRMADO, Decimal("0"))
