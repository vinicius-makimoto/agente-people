
# Etapa 1: Importar as bibliotecas
import os # Acessa os arquivos do sistema
import unicodedata # Remove caracteres especiais
import uuid # Gera um ID único para solicitar uma reunião do Google Meet
import base64
from email.mime.text import MIMEText
from datetime import datetime, timedelta # Trabalhar com datas
from google.auth.exceptions import RefreshError # Trata erros de autenticação
from google.auth.transport.requests import Request # Faz requisições para a API do Google
from google.oauth2.credentials import Credentials # Trabalha com credenciais do Google
from google_auth_oauthlib.flow import InstalledAppFlow # Faz o fluxo de autenticação do Google
from googleapiclient.discovery import build # Constrói o serviço da API do Google

# Etapa 2: Criar escopo de autenticação
SCOPES = [
    'https://www.googleapis.com/auth/spreadsheets', # Acesso à planilha do Google
    'https://www.googleapis.com/auth/calendar.events', # Acesso aos eventos do Google Calendar
]
GMAIL_SCOPES = ['https://www.googleapis.com/auth/gmail.send']

# Dicionário com os nomes das colunas na planilha
CAMPOS_DA_PLANILHA = {
    "nome": {"nome", "nome candidato"},
    "vaga": {"vaga", "cargo"},
    "data": {"data", "dataentrevista"},
    "hora": {"hora", "horario", "horarioentrevista"},
    "email": {"email", "emailcandidato"},
    "status": {"status", "situacao"},
}

# Etapa 3: Função para autenticar e criar o serviço da API do Google
def _autenticar_google(escopos, arquivo_token):
    """Autentica um conjunto isolado de APIs do Google."""
    credentials = None # Variável para armazenar as credenciais do Google

    if os.path.exists(arquivo_token):
        # Carrega as credenciais do arquivo de token
        credentials = Credentials.from_authorized_user_file(
            arquivo_token, escopos
        )
        if not credentials.has_scopes(escopos):
            credentials = None

    if credentials and credentials.expired and credentials.refresh_token:
        # Verifica se as credenciais expiraram
        try:
            credentials.refresh(Request()) # Atualiza as credenciais
        except RefreshError as erro:
            # Tokens emitidos antes da inclusão do Gmail não podem receber
            # novos escopos durante o refresh. Nesse caso, refaz o OAuth.
            erro_oauth = str(erro).lower()
            if not any(codigo in erro_oauth for codigo in ("invalid_grant", "invalid_scope")):
                raise
            credentials = None # Força uma nova autenticação

    if not credentials or not credentials.valid:
        # Cria o fluxo de autenticação
        fluxo = InstalledAppFlow.from_client_secrets_file(
            'credentials.json', escopos
        )
        credentials = fluxo.run_local_server(port=0)

    # Salva as credenciais no arquivo de token
    with open(arquivo_token, 'w') as arquivo:
        arquivo.write(credentials.to_json())

    return credentials # Retorna as credenciais


def autenticar_google():
    """Autentica Calendar e Sheets sem depender da permissão do Gmail."""
    return _autenticar_google(SCOPES, 'token.json')


def autenticar_gmail():
    """Autentica o Gmail em um token independente."""
    return _autenticar_google(GMAIL_SCOPES, 'token_gmail.json')


# Etapa 4: Agendar entrevista no Google Calendar
def agendar_entrevista_com_meet(
    nome_candidato,
    email_candidato,
    data_hora_inicio,
    data_hora_fim,
):
    """Agenda uma entrevista no Google Calendar com link do Google Meet."""

    # Cria o serviço do Google Calendar
    servico = build(
        'calendar',
        'v3',
        credentials=autenticar_google()
    )

    evento = {
        "summary": f"Entrevista com {nome_candidato}", # Título do evento
        "description": "Entrevista de alinhamento com o time de People",
        "start": {
            "dateTime": data_hora_inicio, # Data e hora de início
            "timeZone": "America/Sao_Paulo", # Fuso horário
        },
        "end": {
            "dateTime": data_hora_fim, # Data e hora de término
            "timeZone": "America/Sao_Paulo", # Fuso horário
        },
        "attendees": [
            {"email": email_candidato}, # Adiciona o candidato como participante
        ],
        "conferenceData": {
            "createRequest": {
                "requestId": str(uuid.uuid4()), # ID único da solicitação
                "conferenceSolutionKey": {"type": "hangoutsMeet"},
            }
        },
    }

    # POST - Cria o evento no Google Calendar
    evento_criado = servico.events().insert(
        calendarId='primary',
        body=evento,
        conferenceDataVersion=1,
        sendUpdates='all'
    ).execute()

    link_meet = evento_criado.get("hangoutLink") # Obtém o link do Google Meet

    return link_meet


def listar_eventos_agenda(data_inicio, data_fim):
    """Lista eventos do calendário principal dentro de um intervalo."""
    servico = build('calendar', 'v3', credentials=autenticar_google())
    resposta = servico.events().list(
        calendarId='primary', timeMin=data_inicio.isoformat(),
        timeMax=data_fim.isoformat(), singleEvents=True, orderBy='startTime'
    ).execute()
    return resposta.get("items", [])


def buscar_evento_entrevista(nome_candidato):
    """Encontra a entrevista futura mais próxima pelo nome do candidato."""
    agora = datetime.now().astimezone()
    termo = nome_candidato.casefold().strip()
    eventos = listar_eventos_agenda(agora, agora + timedelta(days=365))
    return next((evento for evento in eventos
                 if termo in evento.get("summary", "").casefold()
                 and "entrevista" in evento.get("summary", "").casefold()), None)


def obter_evento_agenda(evento_id):
    servico = build('calendar', 'v3', credentials=autenticar_google())
    return servico.events().get(calendarId='primary', eventId=evento_id).execute()


def remarcar_entrevista(evento_id, data_hora_inicio, data_hora_fim):
    """Atualiza os horários de um evento e avisa os participantes."""
    servico = build('calendar', 'v3', credentials=autenticar_google())
    evento = servico.events().get(calendarId='primary', eventId=evento_id).execute()
    evento["start"] = {"dateTime": data_hora_inicio, "timeZone": "America/Sao_Paulo"}
    evento["end"] = {"dateTime": data_hora_fim, "timeZone": "America/Sao_Paulo"}
    return servico.events().update(
        calendarId='primary', eventId=evento_id, body=evento, sendUpdates='all'
    ).execute()


def cancelar_entrevista(evento_id):
    """Cancela um evento e avisa os participantes."""
    servico = build('calendar', 'v3', credentials=autenticar_google())
    servico.events().delete(
        calendarId='primary', eventId=evento_id, sendUpdates='all'
    ).execute()
    return True


def enviar_email_recrutamento(destinatario, assunto, corpo):
    """Envia uma comunicação previamente aprovada pelo recrutador."""
    mensagem = MIMEText(corpo, "plain", "utf-8")
    mensagem["to"] = destinatario
    mensagem["subject"] = assunto
    bruto = base64.urlsafe_b64encode(mensagem.as_bytes()).decode("utf-8")
    servico = build('gmail', 'v1', credentials=autenticar_gmail())
    return servico.users().messages().send(
        userId='me', body={"raw": bruto}
    ).execute()


def atualizar_status_candidato(id_planilha, nome_candidato, novo_status):
    """Atualiza o status do registro mais recente do candidato na planilha."""
    servico = build('sheets', 'v4', credentials=autenticar_google())
    planilha = servico.spreadsheets().get(
        spreadsheetId=id_planilha,
        fields="sheets(properties(sheetId,title))"
    ).execute()
    aba = next(
        (item for item in planilha.get("sheets", [])
         if item.get("properties", {}).get("sheetId") == 0),
        None,
    )
    if not aba:
        raise ValueError("Aba da planilha não encontrada.")

    nome_aba = aba["properties"]["title"]
    nome_aba_escapado = nome_aba.replace("'", "''")
    resposta = servico.spreadsheets().values().get(
        spreadsheetId=id_planilha,
        range=f"'{nome_aba_escapado}'!A:Z",
    ).execute()
    linhas = resposta.get("values", [])
    if not linhas:
        raise ValueError("A planilha não possui registros.")

    def normalizar_valor(texto):
        texto = unicodedata.normalize("NFKD", str(texto))
        return "".join(
            caractere for caractere in texto
            if not unicodedata.combining(caractere)
        ).strip().casefold().replace(" ", "")

    cabecalhos = [normalizar_valor(valor) for valor in linhas[0]]

    def encontrar_coluna(campo):
        alternativas = {normalizar_valor(item) for item in CAMPOS_DA_PLANILHA[campo]}
        return next(
            (indice for indice, cabecalho in enumerate(cabecalhos)
             if cabecalho in alternativas),
            None,
        )

    coluna_nome = encontrar_coluna("nome")
    coluna_status = encontrar_coluna("status")
    if coluna_nome is None or coluna_status is None:
        raise ValueError("A planilha precisa ter as colunas Nome e Status.")

    nome_procurado = normalizar_valor(nome_candidato)
    numero_linha = next(
        (indice for indice in range(len(linhas) - 1, 0, -1)
         if coluna_nome < len(linhas[indice])
         and nome_procurado in normalizar_valor(linhas[indice][coluna_nome])),
        None,
    )
    if numero_linha is None:
        raise ValueError(f"Candidato '{nome_candidato}' não encontrado na planilha.")

    def letra_coluna(indice):
        resultado = ""
        indice += 1
        while indice:
            indice, resto = divmod(indice - 1, 26)
            resultado = chr(65 + resto) + resultado
        return resultado

    celula = f"'{nome_aba_escapado}'!{letra_coluna(coluna_status)}{numero_linha + 1}"
    servico.spreadsheets().values().update(
        spreadsheetId=id_planilha,
        range=celula,
        valueInputOption="USER_ENTERED",
        body={"values": [[novo_status]]},
    ).execute()
    return "Status do candidato atualizado com sucesso."


# Etapa 5: Registrar candidato na planilha
def registrar_candidato_planilha(
    id_planilha,
    nome,
    email,
    vaga=None,
    status=None,
    data_hora_inicio=None,
    data_hora_fim=None
):
    """Prepara os dados do candidato para registro no Google Sheets."""

    servico = build(
        'sheets',
        'v4',
        credentials=autenticar_google()
    )

    # GET - Consulta as propriedades da planilha
    planilha = servico.spreadsheets().get(
        spreadsheetId=id_planilha,
        fields="sheets(properties(sheetId,title))"
    ).execute()

    aba = next(
        (
            item
            for item in planilha.get("sheets", [])
            if item.get("properties", {}).get("sheetId") == 0
        ),
        None
    )

    if not aba: # Se não encontrar a aba
        raise ValueError("Aba da planilha não encontrada.")

    # Obtém o nome da aba selecionada
    nome_aba = aba["properties"]["title"]
    nome_aba_escapado = nome_aba.replace("'", "''")
    intervalo = f"'{nome_aba_escapado}'!A1:F1"

    # GET - Consulta os cabeçalhos da planilha
    resposta = servico.spreadsheets().values().get(
        spreadsheetId=id_planilha,
        range=intervalo
    ).execute()

    linhas = resposta.get("values", [])
    cabecalhos = linhas[0] if linhas else []

    # Normaliza os nomes dos cabeçalhos
    def normalizar(texto):
        texto = unicodedata.normalize("NFKD", str(texto))
        texto = "".join(
            caractere for caractere in texto
            if not unicodedata.combining(caractere)
        )
        return texto.strip().lower().replace(" ", "")

    # Identifica as colunas existentes
    colunas = {}

    for indice, cabecalho in enumerate(cabecalhos):
        cabecalho_normalizado = normalizar(cabecalho)

        for campo, alternativas in CAMPOS_DA_PLANILHA.items():
            alternativas_normalizadas = {
                normalizar(alternativa)
                for alternativa in alternativas
            }

            if cabecalho_normalizado in alternativas_normalizadas:
                colunas[campo] = indice
                break

    # Prepara os dados do candidato
    dados = {
        "nome": nome,
        "email": email,
        "vaga": vaga,
        "status": status,
    }

    if data_hora_inicio and "data" in colunas:
        try:
            inicio = datetime.fromisoformat(data_hora_inicio)
            dados["data"] = inicio.strftime("%d/%m/%Y") # Formata a data

            if "hora" in colunas:
                hora = inicio.strftime("%H:%M") # Formata a hora
                if data_hora_fim:
                    fim = datetime.fromisoformat(data_hora_fim)
                    hora += f" - {fim.strftime('%H:%M')}" # Formata a hora de término

                dados["hora"] = hora
        except ValueError:
            raise ValueError("Formato de data/hora inválido. Use o formato YYYY-MM-DDTHH:MM:SS.")

    # Prepara uma lista com strings para cobrir toda a planilha
    valores = [""] * (max(colunas.values()) + 1) #cria uma lista de strings vazias com o tamanho da maior coluna
    for campo, valor in dados.items():
        if campo in colunas:
            valores[colunas[campo]] = valor #atribui o valor do campo na posição correta da lista

    #adiciona os valores na planilha
    resultado = servico.spreadsheets().values().append(
        spreadsheetId=id_planilha,
        range=intervalo,
        valueInputOption="USER_ENTERED",
        body={"values": [valores]}
    ).execute()

    return "Candidato registrado com sucesso na planilha."
