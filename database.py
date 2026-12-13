import sqlite3
import hashlib

# Nome do arquivo do banco de dados local
DB_NAME = "loja_roupas.db"


def get_connection():
  """Cria e retorna uma conexão com o banco SQLite."""
  # check_same_thread=False evita erros de concorrência no Streamlit
  conn = sqlite3.connect(DB_NAME, check_same_thread=False)
  # Permite acessar colunas pelo nome (ex: row['nome']) além do índice
  conn.row_factory = sqlite3.Row
  return conn


def hash_senha(senha: str) -> str:
  """Transforma a senha em texto puro em um hash SHA-256 para segurança básica."""
  return hashlib.sha256(senha.encode("utf-8")).hexdigest()


def inicializar_banco():
  """Cria as tabelas necessárias caso ainda não existam e insere usuários padrão."""
  conn = get_connection()
  cursor = conn.cursor()

  # 1. Tabela de Usuários (Dona e Funcionária)
  cursor.execute("""
        CREATE TABLE IF NOT EXISTS usuarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario TEXT UNIQUE NOT NULL,
            senha_hash TEXT NOT NULL,
            nome_exibicao TEXT NOT NULL,
            perfil TEXT NOT NULL
        )
    """)

  # 2. Tabela de Produtos
  cursor.execute("""
        CREATE TABLE IF NOT EXISTS produtos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL,
            tamanho TEXT NOT NULL,
            cor TEXT NOT NULL,
            preco REAL NOT NULL,
            estoque INTEGER NOT NULL,
            foto_path TEXT
        )
    """)

  # 3. Tabela de Pedidos (Cabeçalho do pedido)
  cursor.execute("""
        CREATE TABLE IF NOT EXISTS pedidos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cliente TEXT NOT NULL,
            forma_pagamento TEXT NOT NULL,
            status TEXT NOT NULL,
            valor_total REAL NOT NULL,
            data_pedido TEXT NOT NULL
        )
    """)

  # 4. Tabela de Itens do Pedido (Relaciona cada pedido aos produtos comprados)
  cursor.execute("""
        CREATE TABLE IF NOT EXISTS itens_pedido (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pedido_id INTEGER NOT NULL,
            produto_id INTEGER NOT NULL,
            quantidade INTEGER NOT NULL,
            preco_unitario REAL NOT NULL,
            FOREIGN KEY (pedido_id) REFERENCES pedidos(id),
            FOREIGN KEY (produto_id) REFERENCES produtos(id)
        )
    """)

  # Insere os dois logins solicitados pela cliente (se ainda não existirem)
  usuarios_iniciais = [
      ("dona", hash_senha("admin123"), "Proprietária", "Admin"),
      ("funcionaria", hash_senha("venda123"), "Funcionária", "Vendedor"),
  ]
  cursor.executemany(
      """
        INSERT OR IGNORE INTO usuarios (usuario, senha_hash, nome_exibicao, perfil)
        VALUES (?, ?, ?, ?)
    """,
      usuarios_iniciais,
  )

  conn.commit()
  conn.close()
