# 🤖 Agente People — Assistente Inteligente de Recrutamento

![Python](https://img.shields.io/badge/Python-3.10%2B-blue?logo=python)
![Streamlit](https://img.shields.io/badge/Streamlit-Interface-red?logo=streamlit)
![Groq](https://img.shields.io/badge/Groq-Cloud-orange)
![Google Calendar](https://img.shields.io/badge/Google-Calendar-4285F4?logo=googlecalendar)
![Google Sheets](https://img.shields.io/badge/Google-Sheets-34A853?logo=googlesheets)

## 📌 Sobre o projeto

O **Agente People** é uma aplicação desenvolvida em Python que utiliza Inteligência Artificial Generativa para automatizar tarefas operacionais de recrutamento e seleção.

A solução permite que profissionais de Recursos Humanos realizem solicitações em linguagem natural para agendar entrevistas, gerar reuniões no Google Meet e registrar informações de candidatos no Google Sheets.

O projeto combina **Large Language Models (LLMs), Function Calling, APIs REST e autenticação OAuth 2.0**, demonstrando como agentes de IA podem executar ações em serviços externos.

## 🎯 Objetivo

Reduzir tarefas repetitivas dos processos de recrutamento, centralizando o agendamento de entrevistas e o registro de candidatos em uma interface intuitiva.

A proposta é facilitar a rotina dos recrutadores por meio de automações orientadas por Inteligência Artificial.

## 🚀 Funcionalidades

### 📅 Agendamento de entrevistas

- Criação de eventos no Google Calendar.
- Geração de links de videoconferência pelo Google Meet.
- Inclusão do candidato como participante.
- Envio de convites por meio do Google Calendar.
- Definição de data e horário da entrevista.
- Registro automático do candidato após um agendamento bem-sucedido.

### 📊 Gestão de candidatos

- Cadastro de candidatos no Google Sheets.
- Registro de nome, e-mail, vaga e status.
- Armazenamento de data e horário da entrevista.
- Reconhecimento de diferentes nomenclaturas de colunas.
- Registro independente, sem necessidade de criar uma reunião.

### 🧠 Inteligência Artificial

- Interpretação de solicitações em linguagem natural.
- Integração com o modelo `openai/gpt-oss-20b`.
- Inferência realizada pela Groq Cloud.
- Seleção de funções por meio de Function Calling.
- Extração de parâmetros estruturados a partir das solicitações.
- Execução de ações por meio das APIs do Google.

### 🖥️ Interface

A aplicação utiliza Streamlit para disponibilizar:

- Formulário de solicitações.
- Indicadores de configuração das integrações.
- Visualização do modelo de IA utilizado.
- Mensagens de confirmação e erro.
- Interface personalizada com CSS.

## 🛠️ Tecnologias utilizadas

| Tecnologia | Finalidade |
|---|---|
| Python | Linguagem principal |
| Streamlit | Interface web |
| Groq Cloud | Inferência do modelo de IA |
| GPT-OSS 20B | Interpretação de solicitações |
| OpenAI Python SDK | Comunicação com a API compatível da Groq |
| Google Calendar API | Agendamento de entrevistas |
| Google Meet | Videoconferências |
| Google Sheets API | Registro de candidatos |
| OAuth 2.0 | Autenticação e autorização Google |
| python-dotenv | Gerenciamento de variáveis de ambiente |
| HTML e CSS | Personalização visual |

## 🏗️ Arquitetura

O funcionamento da aplicação segue o fluxo:

```text
Usuário / Recrutador
        |
        v
Interface Streamlit
        |
        v
      agent.py
        |
        v
    Groq Cloud
   GPT-OSS 20B
        |
        v
  Function Calling
        |
        v
   google_tools.py
        |
        +----------------------+
        |                      |
        v                      v
 Google Calendar          Google Sheets
        |                      |
        v                      v
  Google Meet          Registro do candidato
        |                      |
        +----------+-----------+
                   |
                   v
          Resultado no Streamlit
```

O agente identifica quais ferramentas devem ser utilizadas com base na solicitação do recrutador.

Quando uma entrevista é agendada com sucesso, o sistema também tenta registrar os dados do candidato na planilha configurada.

## 📂 Estrutura do projeto

```text
agente-people/
│
├── agent.py
├── google_tools.py
├── main.py
├── styles.css
├── requirements.txt
├── .gitignore
│
├── .env              # Configuração local
├── credentials.json  # Credenciais OAuth locais
├── token.json        # Token gerado após autorização
│
└── README.md
```

**Descrição dos arquivos:**

- `agent.py`: configura o modelo de IA, define as ferramentas disponíveis e interpreta as solicitações.
- `google_tools.py`: implementa a autenticação OAuth e as operações com Google Calendar e Google Sheets.
- `main.py`: constrói a interface Streamlit e apresenta os resultados das operações.
- `styles.css`: define a identidade visual da aplicação.
- `requirements.txt`: relaciona as dependências Python.
- `.gitignore`: impede o versionamento de arquivos locais e sensíveis.

Os arquivos `.env`, `credentials.json` e `token.json` são criados localmente e não devem ser publicados no repositório.

## ⚙️ Instalação e configuração

### 1. Clonar o repositório

```bash
git clone https://github.com/vinicius-makimoto/agente-people.git
cd agente-people
```

### 2. Criar um ambiente virtual

```bash
python -m venv .venv
```

No Windows:

```powershell
.\.venv\Scripts\Activate.ps1
```

No Linux ou macOS:

```bash
source .venv/bin/activate
```

### 3. Instalar as dependências

```bash
pip install -r requirements.txt
```

### 4. Configurar a Groq Cloud

Acesse:

https://console.groq.com/

Crie uma chave de API e configure um arquivo `.env` na raiz do projeto:

```env
GROQ_API_KEY=sua_chave_groq
PLANILHA_ID=id_da_planilha_google
```

O modelo configurado no código é:

```python
MODELO_GROQ = "openai/gpt-oss-20b"
```

A comunicação utiliza o endpoint compatível com a API da OpenAI:

```text
https://api.groq.com/openai/v1
```

### 5. Configurar o Google Cloud

Acesse:

https://console.cloud.google.com/

Realize os seguintes procedimentos:

1. Crie ou selecione um projeto no Google Cloud.
2. Ative a Google Calendar API.
3. Ative a Google Sheets API.
4. Configure a tela de consentimento OAuth.
5. Adicione os usuários de teste, quando necessário.
6. Crie um cliente OAuth do tipo aplicativo para computador.
7. Faça o download do arquivo JSON de credenciais.
8. Renomeie o arquivo para `credentials.json`.
9. Coloque o arquivo na raiz do projeto.

Na primeira utilização de uma integração Google, será iniciado o fluxo de autenticação no navegador.

Após a autorização, a aplicação poderá armazenar as credenciais em `token.json` para reutilização.

### 6. Configurar o Google Sheets

Crie uma planilha com os seguintes cabeçalhos na primeira linha da aba principal:

| Nome | Vaga | Data | Hora | Email | Status |
|---|---|---|---|---|---|
| Ana Silva | Analista de TI | 20/11/2026 | 14:00 - 15:00 | ana@exemplo.com | Entrevista |

A implementação identifica colunas pelos seus nomes, permitindo algumas variações de nomenclatura.

**Importante:** a versão atual utiliza a aba com identificador `sheetId = 0` e consulta os cabeçalhos no intervalo `A1:F1`.

Copie o ID da planilha a partir de sua URL:

```text
https://docs.google.com/spreadsheets/d/ID_DA_PLANILHA/edit
```

Adicione o identificador à variável `PLANILHA_ID` no arquivo `.env`.

## ▶️ Executando a aplicação

Com o ambiente virtual ativado, execute:

```bash
streamlit run main.py
```

A aplicação normalmente ficará disponível em:

```text
http://localhost:8501
```

Abra o endereço no navegador para acessar a Central de Recrutamento.

## 💬 Exemplos de utilização

### Exemplo 1 — Agendar entrevista

**Solicitação:**

> Agende uma entrevista com Ana Silva, e-mail ana@exemplo.com, para a vaga de Analista de Sistemas, no dia 20/11/2026, das 14h às 15h. Status: Entrevista agendada.

**Fluxo esperado:**

1. O modelo interpreta a solicitação.
2. Identifica os dados necessários.
3. Seleciona a função de agendamento.
4. O Google Calendar cria o evento e solicita o link do Google Meet.
5. Após o agendamento, o agente registra o candidato no Google Sheets.
6. A interface apresenta os resultados das operações.

### Exemplo 2 — Registrar candidato

**Solicitação:**

> Registre o candidato Carlos Oliveira, e-mail carlos@exemplo.com, para a vaga de Desenvolvedor Python, com status Em análise.

**Fluxo esperado:**

1. O agente interpreta a solicitação.
2. Seleciona a função de registro.
3. Os dados são adicionados à planilha configurada.
4. O sistema apresenta a confirmação.

Nesse cenário, não é criado um evento no Google Calendar.

## 🧩 Function Calling

O projeto utiliza Function Calling para permitir que o modelo selecione operações previamente definidas.

As principais funções são:

### `agendar_entrevista_com_meet()`

Responsável por criar eventos no Google Calendar e solicitar links do Google Meet.

Parâmetros principais:

```python
agendar_entrevista_com_meet(
    nome_candidato,
    email_candidato,
    data_hora_inicio,
    data_hora_fim
)
```

### `registrar_candidato_planilha()`

Responsável por adicionar os dados dos candidatos ao Google Sheets.

```python
registrar_candidato_planilha(
    id_planilha,
    nome,
    email,
    vaga=None,
    status=None,
    data_hora_inicio=None,
    data_hora_fim=None
)
```

O modelo não executa diretamente as APIs do Google. Ele retorna chamadas de ferramentas com argumentos estruturados, que são interpretados e executados pelo código Python.

## 🔐 Segurança

O projeto utiliza autenticação OAuth 2.0 para acessar os serviços Google mediante autorização.

Os escopos utilizados são:

```text
https://www.googleapis.com/auth/spreadsheets
https://www.googleapis.com/auth/calendar.events
```

Boas práticas recomendadas:

- Nunca publicar chaves de API ou credenciais OAuth.
- Manter `.env`, `credentials.json` e `token.json` fora do controle de versão.
- Utilizar permissões mínimas necessárias.
- Proteger os dados pessoais dos candidatos.
- Revisar as solicitações antes de executar ações em ambientes reais.
- Observar os requisitos da LGPD no tratamento dos dados.

## ⚠️ Limitações da versão atual

O projeto é uma implementação funcional em desenvolvimento, com oportunidades de evolução:

- A execução depende das APIs externas e de credenciais válidas.
- Não há verificação automática de conflitos de agenda antes da criação de eventos.
- Não existe mecanismo próprio de prevenção de candidatos duplicados.
- O agendamento e o registro na planilha são operações independentes, sem transação atômica.
- O fluxo de Function Calling realiza uma rodada de interpretação, sem um ciclo completo de múltiplas interações com ferramentas.
- A interface não implementa autenticação própria para diferentes recrutadores.
- O código utiliza o fuso horário `America/Sao_Paulo`.
- A aplicação foi estruturada principalmente para execução local.

## 🔮 Melhorias futuras

Possíveis evoluções:

- Consulta de disponibilidade antes do agendamento.
- Reagendamento e cancelamento de entrevistas.
- Histórico de operações e auditoria.
- Identificação e prevenção de cadastros duplicados.
- Confirmação explícita antes de ações sensíveis.
- Autenticação de usuários e controle de permissões.
- Dashboard com indicadores de recrutamento.
- Integração com bancos de dados.
- Notificações automáticas por e-mail.
- Testes automatizados e validação de entradas.
- Implantação segura em ambiente de produção.

## 📚 Conceitos aplicados

O desenvolvimento explora conceitos de Engenharia de Inteligência Artificial:

- Inteligência Artificial Generativa.
- Large Language Models (LLMs).
- Prompt Engineering.
- Function Calling / Tool Calling.
- Integração de APIs REST.
- Autenticação OAuth 2.0.
- Automação de processos.
- Orquestração de ferramentas.
- Desenvolvimento de interfaces com Python.

## 👨‍💻 Desenvolvedor

**Vinícius Kenji Makimoto**

Desenvolvedor e profissional de Tecnologia da Informação, com interesse em Inteligência Artificial, automação, engenharia de software e integração de sistemas.

**GitHub:** https://github.com/vinicius-makimoto

**Portfólio:** https://kenjidevbr.com.br/

---

Projeto desenvolvido para fins de estudo, experimentação e aplicação prática de Inteligência Artificial na automação de processos de Recursos Humanos.
