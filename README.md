# VideoDrop

Sistema leve e seguro em **FastAPI + HTML/JS** para transferir múltiplos vídeos pesados (80 MB a 200 MB+) entre celular e PC com **contas individuais (login/cadastro)**, **pastas isoladas por usuário** e suporte a **HTTPS via Cloudflare Tunnel**.

## Estrutura do projeto

```text
├── backend/
│   ├── __init__.py
│   ├── auth.py          # Cadastro, hash PBKDF2-SHA256 e sessões em SQLite
│   ├── config.py        # Configurações (pasta de destino, porta, DB, chunks)
│   ├── main.py          # API FastAPI, upload em chunks de 10 MB e download seguro
│   └── utils.py         # Descoberta de IP local, sanitização e listagem isolada
├── frontend/
│   ├── index.html       # Tela de Login/Cadastro + Dashboard Bento responsivo
│   ├── styles.css       # Tema escuro e animações
│   └── app.js           # Autenticação, upload em chunks (Cloudflare-safe) e fila
├── tests/
│   └── test_upload.py   # Testes automatizados de auth, isolamento, chunked upload e download
├── start_cloudflare.ps1 # Script para subir servidor + túnel HTTPS Cloudflare
├── requirements.txt
├── run.py               # Script para iniciar apenas o servidor local
└── .gitignore
```

## Como rodar localmente (LAN)

1. **Crie o ambiente virtual e instale as dependências**:
   ```powershell
   uv venv .venv
   uv pip install -r requirements.txt
   ```
2. **Inicie o servidor**:
   ```powershell
   .venv\Scripts\python.exe run.py
   ```
3. Acesse `http://localhost:8000` no PC ou `http://<IP_LOCAL>:8000` no celular (ou escaneie o QR Code na tela), crie sua conta na aba **Criar Conta** e faça o envio.

## Como ativar HTTPS via Cloudflare Tunnel

Para proteger credenciais e acessar de qualquer lugar com **HTTPS válido**:

1. **Instale o `cloudflared`** (uma única vez):
   ```powershell
   winget install --id Cloudflare.cloudflared -e
   ```
2. **Execute o script do túnel**:
   ```powershell
   .\start_cloudflare.ps1
   ```
3. Copie a URL `https://....trycloudflare.com` exibida no terminal e abra no PC ou celular.
   - O sistema envia vídeos em **blocos (chunks) de 10 MB**, evitando o limite de 100 MB por requisição do Cloudflare para que arquivos de 200 MB+ subam normalmente.
   - O cookie de sessão recebe automaticamente a flag `Secure` quando acessado via `https://`.
   - Para uma URL fixa com domínio próprio no Cloudflare, configure um Named Tunnel no painel Zero Trust e rode `cloudflared tunnel run --token <SEU_TOKEN>`.

## Organização das pastas no PC

Cada usuário tem sua própria pasta isolada dentro da Área de Trabalho:

- Com tag: `Área de Trabalho/videos/drop/<usuario>/<tag>/AAAA-MM-DD/<arquivo>`
- Sem tag: `Área de Trabalho/videos/drop/<usuario>/AAAA-MM-DD/<arquivo>`

### Enviar vídeos do PC para o celular
1. Faça login na plataforma pelo PC (ou coloque o vídeo dentro de `Área de Trabalho/videos/drop/<seu_usuario>/`).
2. No celular, logado na mesma conta, o vídeo aparece na lista **Seus Vídeos (PC ⇄ Celular)** com o botão **Baixar**.

## Configurações opcionais (variáveis de ambiente)

- `VIDEO_UPLOAD_DIR`: pasta raiz dos usuários (padrão: `Área de Trabalho/videos/drop`).
- `VIDEO_DB_PATH`: caminho do banco SQLite de usuários/sessões (padrão: `./data/videodrop.db`).
- `VIDEO_PORT`: porta do servidor HTTP (padrão: `8000`).
- `VIDEO_CHUNK_SIZE`: tamanho do chunk de gravação em disco (padrão: `1048576` = 1 MB).
- `VIDEO_RECENT_LIMIT`: quantidade de arquivos recentes listados (padrão: `20`).

## Rodando os testes

```powershell
.venv\Scripts\pytest.exe -v
```
