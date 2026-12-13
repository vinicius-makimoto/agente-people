# Agente People

Central de recrutamento em Python com assistente de IA, agenda de entrevistas, gestão de candidatos e análise de currículos.

## Versões

| Branch | Interface | Entrada |
| --- | --- | --- |
| `codex/flask` | Flask, Jinja e Bootstrap | `app.py` |
| `codex/streamlit` | Streamlit | `main.py` |

A versão Flask inclui cadastro e login com Supabase Auth, recuperação de senha, agenda semanal, Assistente de IA, Candidatos, Pipeline, Resumo RAG e Dashboard. A versão Streamlit preserva a interface anterior.

## Instalação

Clone o repositório e selecione uma das branches antes de instalar as dependências.

```powershell
git clone https://github.com/vinicius-makimoto/agente-people.git
cd agente-people
git switch codex/flask
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Para usar Streamlit, selecione `codex/streamlit` no lugar de `codex/flask`.

## Configuração

Crie um arquivo `.env` local. Use o formato `NOME=valor` em cada linha.

| Variável | Finalidade |
| --- | --- |
| `GROQ_API_KEY` | Assistente, extração de dados e resumo de currículos |
| `PLANILHA_ID` | Planilha Google Sheets para registrar entrevistas |
| `SUPABASE_URL` | URL do projeto Supabase |
| `SUPABASE_SECRET_KEY` | Chave de servidor para acessar os cadastros e o Storage |
| `SUPABASE_PUBLISHABLE_KEY` | Chave pública para Supabase Auth na versão Flask |
| `FLASK_SECRET_KEY` | Chave aleatória para assinar as sessões Flask |
| `SESSION_COOKIE_SECURE` | Defina `1` quando a aplicação Flask usar HTTPS |

No SQL Editor do Supabase, execute [supabase_setup.sql](supabase_setup.sql). Revise a migração antes de executá-la em uma base existente, pois ela consolida cadastros com e-mails duplicados. Na branch Flask, execute também `supabase_auth_setup.sql` para criar os perfis de recrutadores.

No Supabase Auth, habilite cadastro por e-mail e senha, configure a confirmação de e-mail e use como **Site URL** o endereço publicado do Flask (por exemplo, `http://127.0.0.1:5000` em desenvolvimento). No modelo **Reset Password**, use:

```html
<a href="{{ .SiteURL }}/conta/redefinir?token_hash={{ .TokenHash }}">Redefinir minha senha</a>
```

No Google Cloud, habilite as APIs Calendar, Sheets e Gmail. Salve as credenciais OAuth de aplicativo desktop como `credentials.json` na raiz. Os tokens são obtidos localmente na autorização. A planilha deve ter colunas como **Nome**, **E-mail**, **Vaga**, **Status**, **Data** e **Horário**.

## Executar

**Flask** (na branch `codex/flask`):

```powershell
.\.venv\Scripts\python.exe -m flask --app app run
```

**Streamlit** (na branch `codex/streamlit`):

```powershell
.\.venv\Scripts\python.exe -m streamlit run main.py
```

## Dados e testes

Use currículos fictícios nos testes e mantenha os PDFs na pasta local `curriculos/`. Para testar convites e mensagens, use somente endereços autorizados. As contas Flask identificam usuários individuais, mas os candidatos e a agenda são compartilhados na configuração atual. Mantenha chaves, credenciais, tokens e currículos fora do Git.
