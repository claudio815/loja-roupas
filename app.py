from datetime import datetime
import os
from database import get_connection, hash_senha, inicializar_banco
import pandas as pd
import streamlit as st

# ==============================================================================
# 1. CONFIGURAÇÃO INICIAL DA PÁGINA (OTIMIZADA PARA CELULAR)
# ==============================================================================
st.set_page_config(
    page_title="Controle de Loja - Pedidos & Estoque",
    page_icon="👗",
    layout="centered",  # 'centered' fica excelente em telas verticais de smartphone
    initial_sidebar_state="collapsed",
)

# Garante que o banco e a pasta de fotos existam ao iniciar o app
inicializar_banco()
PASTA_FOTOS = "fotos_produtos"
os.makedirs(PASTA_FOTOS, exist_ok=True)

# Limite mínimo para disparar o alerta de estoque baixo
LIMITE_ESTOQUE_BAIXO = 3


# ==============================================================================
# 2. FUNÇÕES AUXILIARES DE BANCO DE DADOS E REGRAS DE NEGÓCIO
# ==============================================================================
def autenticar_usuario(usuario: str, senha: str):
  """Verifica login e senha no banco e retorna os dados do usuário se válidos."""
  conn = get_connection()
  cursor = conn.cursor()
  cursor.execute(
      "SELECT * FROM usuarios WHERE usuario = ? AND senha_hash = ?",
      (usuario.strip().lower(), hash_senha(senha)),
  )
  user = cursor.fetchone()
  conn.close()
  return dict(user) if user else None


def salvar_foto(uploaded_file) -> str | None:
  """Salva a imagem enviada pelo celular/PC na pasta local e retorna o caminho."""
  if uploaded_file is None:
    return None
  # Adiciona timestamp no nome para evitar sobrescrever fotos com mesmo nome
  timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
  nome_limpo = uploaded_file.name.replace(" ", "_")
  caminho_completo = os.path.join(PASTA_FOTOS, f"{timestamp}_{nome_limpo}")

  with open(caminho_completo, "wb") as f:
    f.write(uploaded_file.getbuffer())
  return caminho_completo


def registrar_pedido_transacional(
    cliente: str, forma_pagamento: str, carrinho: list
):
  """
    Grava o pedido, insere os itens e dá baixa no estoque dentro de uma
    única transação SQLite. Se faltar estoque no meio do processo, desfaz tudo.
    """
  conn = get_connection()
  cursor = conn.cursor()
  try:
    valor_total = sum(
        item["preco"] * item["quantidade"] for item in carrinho
    )
    data_atual = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 1. Cria o cabeçalho do pedido com status inicial 'Novo'
    cursor.execute(
        """
            INSERT INTO pedidos (cliente, forma_pagamento, status, valor_total, data_pedido)
            VALUES (?, ?, 'Novo', ?, ?)
        """,
        (cliente.strip(), forma_pagamento, valor_total, data_atual),
    )
    pedido_id = cursor.lastrowid

    # 2. Para cada item no carrinho, valida estoque, salva item e subtrai quantidade
    for item in carrinho:
      cursor.execute(
          "SELECT estoque, nome FROM produtos WHERE id = ?",
          (item["produto_id"],),
      )
      prod_atual = cursor.fetchone()

      if prod_atual["estoque"] < item["quantidade"]:
        raise ValueError(
            f"Estoque insuficiente para '{prod_atual['nome']}'. Disponível:"
            f" {prod_atual['estoque']}."
        )

      cursor.execute(
          """
                INSERT INTO itens_pedido (pedido_id, produto_id, quantidade, preco_unitario)
                VALUES (?, ?, ?, ?)
            """,
          (pedido_id, item["produto_id"], item["quantidade"], item["preco"]),
      )

      cursor.execute(
          """
                UPDATE produtos SET estoque = estoque - ? WHERE id = ?
            """,
          (item["quantidade"], item["produto_id"]),
      )

    conn.commit()
    return True, f"Pedido #{pedido_id} registrado e estoque atualizado!"
  except Exception as e:
    conn.rollback()  # Cancela qualquer alteração parcial se houver erro
    return False, f"Erro ao registrar pedido: {e}"
  finally:
    conn.close()


# ==============================================================================
# 3. CONTROLE DE SESSÃO (LOGIN)
# ==============================================================================
if "usuario_logado" not in st.session_state:
  st.session_state.usuario_logado = None

if "carrinho" not in st.session_state:
  st.session_state.carrinho = []

# Tela de Login caso não esteja autenticado
if st.session_state.usuario_logado is None:
  st.title("👗 Gestão da Loja")
  st.subheader("Acesso Restrito")

  with st.form("form_login"):
    usuario_input = st.text_input(
        "Usuário", placeholder="Ex: dona ou funcionaria"
    )
    senha_input = st.text_input("Senha", type="password")
    entrar = st.form_submit_button("Entrar", use_container_width=True)

    if entrar:
      dados_user = autenticar_usuario(usuario_input, senha_input)
      if dados_user:
        st.session_state.usuario_logado = dados_user
        st.rerun()
      else:
        st.error("Usuário ou senha incorretos.")

  # Dica didática exibida na tela de login para facilitar seus testes
  st.info(
      "**Credenciais de teste:**\n"
      "- Dona: `dona` | Senha: `admin123`\n"
      "- Funcionária: `funcionaria` | Senha: `venda123`"
  )
  st.stop()  # Interrompe a execução aqui até o usuário fazer login


# ==============================================================================
# 4. CABEÇALHO LOGADO E ALERTA GLOBAL DE ESTOQUE BAIXO
# ==============================================================================
col_titulo, col_sair = st.columns([3, 1])
with col_titulo:
  st.markdown(f"### 👗 Olá, {st.session_state.usuario_logado['nome_exibicao']}")
with col_sair:
  if st.button("Sair", use_container_width=True):
    st.session_state.usuario_logado = None
    st.session_state.carrinho = []
    st.rerun()

# Verifica produtos acabando (estoque <= LIMITE_ESTOQUE_BAIXO) em qualquer tela
conn = get_connection()
produtos_baixos = pd.read_sql_query(
    f"SELECT nome, tamanho, cor, estoque FROM produtos WHERE estoque <= {LIMITE_ESTOQUE_BAIXO} ORDER BY estoque ASC",
    conn,
)
conn.close()

if not produtos_baixos.empty:
  with st.expander(
      f"⚠️ ALERTA: {len(produtos_baixos)} produto(s) com estoque baixo ou"
      " zerado!",
      expanded=False,
  ):
    for _, row in produtos_baixos.iterrows():
      if row["estoque"] == 0:
        st.error(
            f"**ESGOTADO:** {row['nome']} ({row['tamanho']} - {row['cor']})"
        )
      else:
        st.warning(
            f"**Restam {row['estoque']} un.:** {row['nome']} ({row['tamanho']}"
            f" - {row['cor']})"
        )

# Navegação por abas (funciona muito bem no toque do celular)
aba_resumo, aba_novo_pedido, aba_pedidos, aba_produtos = st.tabs([
    "📊 Resumo Mês",
    "🛒 Novo Pedido",
    "📦 Pedidos",
    "👕 Produtos",
])


# ==============================================================================
# ABA 1: RESUMO DO MÊS (TOTAL VENDIDO, MAIS VENDIDOS E PENDENTES)
# ==============================================================================
with aba_resumo:
  st.subheader("Resumo Financeiro e Operacional")

  mes_atual = datetime.now().strftime("%Y-%m")  # Ex: '2026-12'
  conn = get_connection()

  # Total vendido no mês atual (desconsiderando pedidos cancelados, se houver)
  df_vendas_mes = pd.read_sql_query(
      """
        SELECT COALESCE(SUM(valor_total), 0) AS total
        FROM pedidos
        WHERE strftime('%Y-%m', data_pedido) = ?
    """,
      conn,
      params=(mes_atual,),
  )
  total_vendido = float(df_vendas_mes["total"].iloc[0])

  # Pedidos pendentes (tudo que ainda não foi marcado como 'Entregue')
  df_pendentes = pd.read_sql_query(
      """
        SELECT COUNT(*) AS qtd
        FROM pedidos
        WHERE status != 'Entregue'
    """,
      conn,
  )
  qtd_pendentes = int(df_pendentes["qtd"].iloc[0])

  # Cards de métricas lado a lado
  m1, m2 = st.columns(2)
  m1.metric("Total Vendido (Mês)", f"R$ {total_vendido:,.2f}")
  m2.metric("Pedidos Pendentes", f"{qtd_pendentes} pedido(s)")

  st.divider()
  st.markdown("#### 🏆 Produtos Mais Vendidos (Mês Atual)")
  df_mais_vendidos = pd.read_sql_query(
      """
        SELECT
            pr.nome || ' (' || pr.tamanho || ' - ' || pr.cor || ')' AS Produto,
            SUM(ip.quantidade) AS Unidades_Vendidas,
            SUM(ip.quantidade * ip.preco_unitario) AS Faturamento
        FROM itens_pedido ip
        JOIN pedidos pe ON ip.pedido_id = pe.id
        JOIN produtos pr ON ip.produto_id = pr.id
        WHERE strftime('%Y-%m', pe.data_pedido) = ?
        GROUP BY pr.id
        ORDER BY Unidades_Vendidas DESC
        LIMIT 5
    """,
      conn,
      params=(mes_atual,),
  )
  conn.close()

  if df_mais_vendidos.empty:
    st.info("Nenhuma venda registrada neste mês ainda.")
  else:
    st.dataframe(
        df_mais_vendidos,
        use_container_width=True,
        hide_index=True,
        column_config={
            "Unidades_Vendidas": "Qtd. Vendida",
            "Faturamento": st.column_config.NumberColumn(
                "Total (R$)", format="R$ %.2f"
            ),
        },
    )


# ==============================================================================
# ABA 2: REGISTRO DE NOVO PEDIDO (COM CARRINHO E TRAVA DE ESTOQUE)
# ==============================================================================
with aba_novo_pedido:
  st.subheader("Registrar Venda")

  conn = get_connection()
  # Busca apenas produtos que realmente têm saldo > 0 para evitar venda sem estoque
  df_disponiveis = pd.read_sql_query(
      "SELECT * FROM produtos WHERE estoque > 0 ORDER BY nome", conn
  )
  conn.close()

  if df_disponiveis.empty:
    st.warning("Não há produtos com estoque disponível para venda no momento.")
  else:
    # Etapa 1: Adicionar peças ao carrinho
    st.markdown("**1. Adicionar Peças ao Pedido**")

    # Cria um dicionário amigável para o selectbox
    opcoes_produtos = {
        f"{row['nome']} | Tam: {row['tamanho']} | Cor: {row['cor']} (R$ {row['preco']:.2f} - Disp: {row['estoque']})": dict(
            row
        )
        for _, row in df_disponiveis.iterrows()
    }

    escolha_label = st.selectbox(
        "Selecione o produto", list(opcoes_produtos.keys())
    )
    prod_selecionado = opcoes_produtos[escolha_label]

    # Calcula quanto desse produto já está no carrinho para não ultrapassar o estoque real
    qtd_no_carrinho = sum(
        item["quantidade"]
        for item in st.session_state.carrinho
        if item["produto_id"] == prod_selecionado["id"]
    )
    max_permitido = prod_selecionado["estoque"] - qtd_no_carrinho

    if max_permitido > 0:
      qtd_add = st.number_input(
          "Quantidade", min_value=1, max_value=max_permitido, value=1, step=1
      )
      if st.button("➕ Adicionar Item ao Pedido", use_container_width=True):
        # Se o produto já está no carrinho, apenas soma a quantidade
        encontrado = False
        for item in st.session_state.carrinho:
          if item["produto_id"] == prod_selecionado["id"]:
            item["quantidade"] += qtd_add
            encontrado = True
            break

        if not encontrado:
          st.session_state.carrinho.append({
              "produto_id": prod_selecionado["id"],
              "descricao": (
                  f"{prod_selecionado['nome']} ({prod_selecionado['tamanho']}"
                  f" - {prod_selecionado['cor']})"
              ),
              "preco": prod_selecionado["preco"],
              "quantidade": qtd_add,
          })
        st.rerun()
    else:
      st.error(
          "Você já adicionou todo o estoque disponível deste item ao pedido."
      )

    # Etapa 2: Revisar carrinho e finalizar pedido
    if st.session_state.carrinho:
      st.divider()
      st.markdown("**2. Itens do Pedido Atual**")
      total_carrinho = 0.0

      for idx, item in enumerate(st.session_state.carrinho):
        subtotal = item["preco"] * item["quantidade"]
        total_carrinho += subtotal
        c1, c2 = st.columns([4, 1])
        c1.write(
            f"• **{item['quantidade']}x** {item['descricao']} — R$"
            f" {subtotal:.2f}"
        )
        if c2.button("❌", key=f"rem_{idx}"):
          st.session_state.carrinho.pop(idx)
          st.rerun()

      st.markdown(f"#### Total do Pedido: **R$ {total_carrinho:.2f}**")

      with st.form("form_finalizar_pedido"):
        cliente_nome = st.text_input(
            "Nome do Cliente (ou @ Instagram / WhatsApp)"
        )
        forma_pag = st.selectbox(
            "Forma de Pagamento",
            [
                "Pix",
                "Cartão de Crédito",
                "Cartão de Débito",
                "Dinheiro",
                "Link de Pagamento",
            ],
        )
        finalizar = st.form_submit_button(
            "✅ Confirmar Pedido e Baixar Estoque", use_container_width=True
        )

        if finalizar:
          if not cliente_nome.strip():
            st.error("Informe o nome do cliente.")
          else:
            sucesso, msg = registrar_pedido_transacional(
                cliente_nome, forma_pag, st.session_state.carrinho
            )
            if sucesso:
              st.session_state.carrinho = []
              st.success(msg)
              st.rerun()
            else:
              st.error(msg)


# ==============================================================================
# ABA 3: ACOMPANHAMENTO E STATUS DOS PEDIDOS
# ==============================================================================
with aba_pedidos:
  st.subheader("Gerenciar Pedidos")

  filtro_status = st.selectbox(
      "Filtrar por Status",
      ["Todos", "Novo", "Pago", "Enviado", "Entregue"],
      index=0,
  )

  conn = get_connection()
  if filtro_status == "Todos":
    df_pedidos = pd.read_sql_query(
        "SELECT * FROM pedidos ORDER BY id DESC", conn
    )
  else:
    df_pedidos = pd.read_sql_query(
        "SELECT * FROM pedidos WHERE status = ? ORDER BY id DESC",
        conn,
        params=(filtro_status,),
    )

  if df_pedidos.empty:
    st.info("Nenhum pedido encontrado para este filtro.")
  else:
    lista_status = ["Novo", "Pago", "Enviado", "Entregue"]

    for _, ped in df_pedidos.iterrows():
      # Busca os itens específicos deste pedido
      itens = pd.read_sql_query(
          """
                SELECT ip.quantidade, ip.preco_unitario, pr.nome, pr.tamanho, pr.cor
                FROM itens_pedido ip
                JOIN produtos pr ON ip.produto_id = pr.id
                WHERE ip.pedido_id = ?
            """,
          conn,
          params=(ped["id"],),
      )

      with st.container(border=True):
        st.markdown(
            f"**Pedido #{ped['id']} — {ped['cliente']}** | Status atual:"
            f" `{ped['status']}`"
        )
        st.caption(
            f"Data: {ped['data_pedido']} • Pagamento: {ped['forma_pagamento']}"
            f" • Total: R$ {ped['valor_total']:.2f}"
        )

        for _, it in itens.iterrows():
          st.write(
              f"  - {it['quantidade']}x {it['nome']} ({it['tamanho']} -"
              f" {it['cor']}) — R$ {it['preco_unitario']:.2f} un."
          )

        # Controle para atualizar o status do pedido
        col_st, col_btn = st.columns([2, 1])
        novo_st = col_st.selectbox(
            "Alterar status",
            lista_status,
            index=lista_status.index(ped["status"]),
            key=f"st_sel_{ped['id']}",
            label_visibility="collapsed",
        )
        if col_btn.button(
            "Atualizar", key=f"btn_st_{ped['id']}", use_container_width=True
        ):
          cursor = conn.cursor()
          cursor.execute(
              "UPDATE pedidos SET status = ? WHERE id = ?",
              (novo_st, ped["id"]),
          )
          conn.commit()
          st.success(f"Status do pedido #{ped['id']} alterado para {novo_st}!")
          st.rerun()
  conn.close()


# ==============================================================================
# ABA 4: CADASTRO E CONTROLE DE ESTOQUE DE PRODUTOS
# ==============================================================================
with aba_produtos:
  st.subheader("Cadastrar Novo Produto")

  with st.form("form_cadastro_produto", clear_on_submit=True):
    nome_prod = st.text_input(
        "Nome da Peça", placeholder="Ex: Vestido Midi Floral"
    )

    c1, c2 = st.columns(2)
    tamanho_prod = c1.selectbox(
        "Tamanho", ["PP", "P", "M", "G", "GG", "XG", "Único"]
    )
    cor_prod = c2.text_input("Cor", placeholder="Ex: Verde Militar")

    c3, c4 = st.columns(2)
    preco_prod = c3.number_input(
        "Preço (R$)", min_value=0.01, value=59.90, step=5.0, format="%.2f"
    )
    estoque_prod = c4.number_input(
        "Qtd. em Estoque", min_value=0, value=5, step=1
    )

    foto_upload = st.file_uploader(
        "Foto do Produto (Opcional)", type=["png", "jpg", "jpeg", "webp"]
    )

    cadastrar = st.form_submit_button(
        "💾 Salvar Produto", use_container_width=True
    )

    if cadastrar:
      if not nome_prod.strip() or not cor_prod.strip():
        st.error("Preencha pelo menos o nome e a cor do produto.")
      else:
        caminho_foto = salvar_foto(foto_upload)
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
                    INSERT INTO produtos (nome, tamanho, cor, preco, estoque, foto_path)
                    VALUES (?, ?, ?, ?, ?, ?)
                """,
            (
                nome_prod.strip(),
                tamanho_prod,
                cor_prod.strip(),
                preco_prod,
                estoque_prod,
                caminho_foto,
            ),
        )
        conn.commit()
        conn.close()
        st.success(f"Produto '{nome_prod}' cadastrado com sucesso!")
        st.rerun()

  st.divider()
  st.subheader("Catálogo & Ajuste Rápido de Estoque")

  conn = get_connection()
  df_todos_produtos = pd.read_sql_query(
      "SELECT * FROM produtos ORDER BY nome ASC", conn
  )

  if df_todos_produtos.empty:
    st.info("Nenhum produto cadastrado ainda.")
  else:
    for _, prod in df_todos_produtos.iterrows():
      with st.container(border=True):
        col_img, col_info = st.columns([1, 2])

        with col_img:
          if prod["foto_path"] and os.path.exists(prod["foto_path"]):
            st.image(prod["foto_path"], use_container_width=True)
          else:
            st.markdown("📷 *Sem foto*")

        with col_info:
          st.markdown(f"**{prod['nome']}**")
          st.write(f"Tamanho: **{prod['tamanho']}** | Cor: **{prod['cor']}**")
          st.write(
              f"Preço: **R$ {prod['preco']:.2f}** | Estoque atual:"
              f" **{prod['estoque']} un.**"
          )

          # Botões rápidos para repor estoque quando chegar mercadoria nova
          b1, b2 = st.columns(2)
          if b1.button("➕ Repor +1", key=f"add1_{prod['id']}"):
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE produtos SET estoque = estoque + 1 WHERE id = ?",
                (prod["id"],),
            )
            conn.commit()
            st.rerun()
          if b2.button("➕ Repor +5", key=f"add5_{prod['id']}"):
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE produtos SET estoque = estoque + 5 WHERE id = ?",
                (prod["id"],),
            )
            conn.commit()
            st.rerun()
  conn.close()
