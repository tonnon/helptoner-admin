import re

from apps.cadastros.forms import ClienteForm
from apps.cadastros.models import Cliente
from tests.apoio import criar_cliente


def test_cadastrar_empresa(client_vendedor):
    client_vendedor.post(
        "/clientes/novo/",
        {
            "tipo": "PJ",
            "nome": "Papelaria Central Ltda",
            "documento": "11.222.333/0001-81",
            "cep": "13010-000",
            "uf": "SP",
            "cidade": "Campinas",
        },
    )
    c = Cliente.objects.get()
    assert (c.documento, c.cep, c.ativo, c.codigo) == ("11222333000181", "13010000", True, c.pk)


def test_documento_invalido_mostra_erro_e_nao_grava(client_vendedor):
    r = client_vendedor.post(
        "/clientes/novo/", {"tipo": "PJ", "nome": "X", "documento": "12.345.678/0001-99"}
    )
    assert "CNPJ inválido: confira os dígitos." in r.content.decode()
    assert not Cliente.objects.exists()


def test_cep_invalido_mostra_erro(client_vendedor):
    r = client_vendedor.post(
        "/clientes/novo/",
        {"tipo": "PJ", "nome": "X", "documento": "11.222.333/0001-81", "cep": "123"},
    )
    assert "CEP inválido: informe os 8 dígitos." in r.content.decode()
    assert not Cliente.objects.exists()


def test_documento_repetido_mostra_quem_ja_tem(client_vendedor):
    criar_cliente("Papelaria Central Ltda", documento="11222333000181")
    r = client_vendedor.post(
        "/clientes/novo/", {"tipo": "PJ", "nome": "Outra", "documento": "11.222.333/0001-81"}
    )
    texto = r.content.decode()
    assert "Já existe um cliente com este CPF/CNPJ: Papelaria Central Ltda." in texto
    assert Cliente.objects.count() == 1


def test_editar_sem_mudar_o_documento_nao_acusa_repetido(client_vendedor):
    c = criar_cliente()
    r = client_vendedor.post(
        f"/clientes/{c.pk}/", {"tipo": c.tipo, "nome": "Novo nome", "documento": c.documento}
    )
    assert r.status_code == 302
    c.refresh_from_db()
    assert c.nome == "Novo nome"


def test_nada_e_obrigatorio_alem_do_tipo(client_vendedor):
    # Decisão 27: o cadastro de cliente não tem campo obrigatório.
    r = client_vendedor.post("/clientes/novo/", {"tipo": "PF"})
    assert "Este campo é obrigatório." not in r.content.decode()
    assert r.status_code == 302
    c = Cliente.objects.get()
    assert (c.nome, c.documento) == ("", None)


def test_varios_clientes_sem_documento_nao_colidem(client_vendedor):
    client_vendedor.post("/clientes/novo/", {"tipo": "PJ", "nome": "Primeiro"})
    r = client_vendedor.post("/clientes/novo/", {"tipo": "PJ", "nome": "Segundo"})
    assert r.status_code == 302
    assert Cliente.objects.count() == 2
    assert list(Cliente.objects.values_list("documento", flat=True)) == [None, None]


def test_telefone2_e_exige_nf_sao_gravados(client_vendedor):
    client_vendedor.post(
        "/clientes/novo/",
        {
            "tipo": "PJ",
            "nome": "Papelaria Central Ltda",
            "telefone": "(19) 3232-1000",
            "telefone2": "(19) 99999-0000",
            "exige_nf": "on",
        },
    )
    c = Cliente.objects.get()
    assert (c.telefone, c.telefone2, c.exige_nf) == ("(19) 3232-1000", "(19) 99999-0000", True)


def test_exige_nf_fica_desmarcada_por_padrao(client_vendedor):
    client_vendedor.post("/clientes/novo/", {"tipo": "PJ", "nome": "Papelaria"})
    assert Cliente.objects.get().exige_nf is False


def test_inativar_e_reativar(client_vendedor):
    c = criar_cliente()
    client_vendedor.post(f"/clientes/{c.pk}/inativar/")
    c.refresh_from_db()
    assert not c.ativo
    client_vendedor.post(f"/clientes/{c.pk}/reativar/")
    c.refresh_from_db()
    assert c.ativo


def test_inativar_so_aceita_post(client_vendedor):
    c = criar_cliente()
    assert client_vendedor.get(f"/clientes/{c.pk}/inativar/").status_code == 405
    assert client_vendedor.get(f"/clientes/{c.pk}/reativar/").status_code == 405


def test_alteracao_vai_para_o_historico(client_vendedor, vendedor):
    c = criar_cliente()
    dados = {
        "tipo": c.tipo,
        "nome": c.nome,
        "documento": c.documento,
        "telefone": "(19) 99999-0000",
    }
    client_vendedor.post(f"/clientes/{c.pk}/", dados)
    assert c.history.count() == 2
    assert c.history.first().history_user == vendedor


def test_lista_htmx_e_lista_vazia(client_vendedor):
    resposta = client_vendedor.get("/clientes/", headers={"HX-Request": "true"})
    assert "Nenhum cliente ainda. Cadastre o primeiro." in resposta.content.decode()
    criar_cliente("João da Silva", tipo="PF", documento="12345678909")
    r = client_vendedor.get("/clientes/?q=joao", headers={"HX-Request": "true"})
    assert "João da Silva" in r.content.decode()
    assert "<html" not in r.content.decode()


def test_lista_sem_htmx_traz_a_pagina_com_esqueleto(client_vendedor):
    texto = client_vendedor.get("/clientes/").content.decode()
    assert "<html" in texto
    assert 'hx-trigger="load"' in texto


def test_lista_esconde_inativos_ate_pedir(client_vendedor):
    criar_cliente("Gráfica Antiga", ativo=False)
    cabecalho = {"HX-Request": "true"}
    assert (
        "Gráfica Antiga"
        not in client_vendedor.get("/clientes/", headers=cabecalho).content.decode()
    )
    r = client_vendedor.get("/clientes/?inativos=1", headers=cabecalho)
    assert "Gráfica Antiga" in r.content.decode()


def test_busca_sem_resultado_avisa(client_vendedor):
    criar_cliente("João da Silva", tipo="PF")
    r = client_vendedor.get("/clientes/?q=zzz", headers={"HX-Request": "true"})
    assert "Nenhum cliente encontrado." in r.content.decode()


def _corrida(monkeypatch, documento):
    """Outro envio grava o mesmo documento depois da conferência do formulário e antes do save."""
    original = ClienteForm.is_valid

    def is_valid(self):
        valido = original(self)
        if valido:
            criar_cliente("Concorrente Ltda", documento=documento)
        return valido

    monkeypatch.setattr(ClienteForm, "is_valid", is_valid)


def test_corrida_no_documento_ao_criar_vira_erro_de_campo(client_vendedor, monkeypatch):
    _corrida(monkeypatch, "11222333000181")
    r = client_vendedor.post(
        "/clientes/novo/", {"tipo": "PJ", "nome": "Outra", "documento": "11.222.333/0001-81"}
    )
    assert r.status_code == 200
    assert "Já existe um cliente com este CPF/CNPJ: Concorrente Ltda." in r.content.decode()
    assert Cliente.objects.count() == 1


def test_corrida_no_documento_ao_editar_vira_erro_de_campo(client_vendedor, monkeypatch):
    c = criar_cliente("Papelaria")
    _corrida(monkeypatch, "11222333000181")
    r = client_vendedor.post(
        f"/clientes/{c.pk}/", {"tipo": "PJ", "nome": "Papelaria", "documento": "11222333000181"}
    )
    assert r.status_code == 200
    assert "Já existe um cliente com este CPF/CNPJ: Concorrente Ltda." in r.content.decode()


def test_filtro_de_inativos_nao_usa_changed(client_vendedor):
    html = client_vendedor.get("/clientes/").content.decode()
    gatilho = re.search(r'hx-trigger="([^"]*input changed[^"]*)"', html).group(1)
    partes = [p.strip() for p in gatilho.split(",")]
    assert any(p.startswith("change from:") and "inativos" in p for p in partes)
    assert not any("changed" in p and "inativos" in p for p in partes)


def test_paginacao(client_vendedor):
    for i in range(21):
        criar_cliente(f"Cliente {i:02d}")
    criar_cliente("Cliente Antigo", ativo=False)
    h = {"HX-Request": "true"}
    p1 = client_vendedor.get("/clientes/?q=Cliente&inativos=1", headers=h).content.decode()
    assert "1–20 de 22" in p1
    assert "Cliente 20" not in p1
    assert "pagina=2" in p1 and "q=Cliente" in p1 and "inativos=1" in p1
    p2 = client_vendedor.get("/clientes/?q=Cliente&inativos=1&pagina=2", headers=h).content.decode()
    assert "21–22 de 22" in p2
    assert "Cliente 20" in p2 and "Cliente Antigo" in p2
    for ruim in ("999", "abc", "-1"):
        r = client_vendedor.get(f"/clientes/?pagina={ruim}", headers=h)
        assert r.status_code == 200


def test_vazio_com_clientes_inativos_nao_diz_que_nao_ha_clientes(client_vendedor):
    criar_cliente("Gráfica Antiga", ativo=False)
    texto = client_vendedor.get("/clientes/", headers={"HX-Request": "true"}).content.decode()
    assert "Nenhum cliente encontrado." in texto
    assert "Nenhum cliente ainda" not in texto


def test_editar_nao_desfaz_inativacao_feita_em_outra_tela(client_vendedor, monkeypatch):
    # Revisão final (M4): a tela de edição abriu com o cliente ativo; outra pessoa o inativou
    # antes de salvar. Salvar a edição grava só os campos da tela.
    c = criar_cliente()
    original = ClienteForm.is_valid

    def is_valid(self):
        valido = original(self)
        Cliente.objects.filter(pk=c.pk).update(ativo=False)
        return valido

    monkeypatch.setattr(ClienteForm, "is_valid", is_valid)
    dados = {"tipo": c.tipo, "nome": "Novo nome", "documento": c.documento}
    assert client_vendedor.post(f"/clientes/{c.pk}/", dados).status_code == 302
    c.refresh_from_db()
    assert (c.nome, c.ativo) == ("Novo nome", False)
    assert c.history.first().ativo is False  # o histórico não registra reativação que não houve


def test_uf_vazia_aparece_em_portugues_e_curta(client_vendedor):
    html = client_vendedor.get("/clientes/novo/").content.decode()
    assert "Select an option" not in html
    assert '<option value="" selected>—</option>' in html


def test_cliente_sem_nome_aparece_como_sem_nome(client_vendedor):
    c = criar_cliente("")
    r = client_vendedor.get("/clientes/?inativos=1", headers={"HX-Request": "true"})
    html = r.content.decode()
    assert "(sem nome)" in html
    html_edicao = client_vendedor.get(f"/clientes/{c.pk}/").content.decode()
    assert "(sem nome)" in html_edicao


def test_cliente_com_nf_mostra_a_etiqueta_na_lista(client_vendedor):
    criar_cliente("Papelaria Central Ltda", exige_nf=True)
    criar_cliente("Gráfica Rápida", exige_nf=False)
    html = client_vendedor.get("/clientes/", headers={"HX-Request": "true"}).content.decode()
    assert html.count('class="etiqueta-azul">NF<') == 1


def test_documento_em_branco_vira_none_no_modelo(db):
    c = Cliente(tipo="PJ", nome="Sem documento", documento="")
    c.full_clean()
    assert c.documento is None


def test_nome_vem_antes_do_documento_e_recebe_o_cursor(client_vendedor):
    # Decisão 28: o Marco digitou o nome no primeiro campo (CPF/CNPJ) e a máscara mudou o texto.
    html = client_vendedor.get("/clientes/novo/").content.decode()
    assert html.index('name="nome"') < html.index('name="documento"')
    assert html.count("autofocus") == 1
    assert "autofocus" in html.split('name="nome"')[1].split(">")[0]


def test_editar_cliente_nao_rouba_o_cursor(client_vendedor):
    c = criar_cliente()
    assert "autofocus" not in client_vendedor.get(f"/clientes/{c.pk}/").content.decode()
