
"""Interpreta pedidos dos usuários e executa as ações do Google."""

import json #converter os dados das ferramentas do Google em JSON
import os #interagir com o sistema operacional / arquivos
import unicodedata #normalizar strings Unicode (data/hora)
from datetime import datetime, timedelta

from dotenv import load_dotenv #carregar variáveis de ambiente do arquivo .env
from openai import OpenAI #interagir com a API compatível com OpenAI

from google_tools import (
    agendar_entrevista_com_meet, atualizar_status_candidato,
    buscar_evento_entrevista, cancelar_entrevista, listar_eventos_agenda,
    registrar_candidato_planilha, remarcar_entrevista,
)

#carregar a groq_api_key
load_dotenv() #carrega as variáveis de ambiente do arquivo .env
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

client = OpenAI(
    api_key=GROQ_API_KEY,
    base_url="https://api.groq.com/openai/v1",
) if GROQ_API_KEY else None

#definir o modelo e indicar o id da planilha
MODELO_GROQ = "openai/gpt-oss-20b" #modelo open source da OpenAI
PLANILHA_ID = os.environ.get("PLANILHA_ID") #ID da planilha do Google Sheets (armazenado no arquivo .env)

#criando as ferramentas do agente
FERRAMENTAS = [
    {
        "type": "function", #tipo de ferramenta (função)
        "function": {
            "name": "agendar_entrevista_com_meet", #nome da função
            "description": "Agendar uma entrevista no Google Calendar com link do Google Meet.", #descrição da função
            "parameters": {
                "type": "object",
                "properties": {
                    "nome_candidato": {"type": "string"},
                    "email_candidato": {"type": "string"},
                    "vaga": {"type": "string"},
                    "status": {"type": "string"},
                    "data_hora_inicio": {
                        "type": "string",
                        "description": "Data e hora de início da entrevista no formato ISO 8601 (ex: 2026-11-10T14:00:00)."
                    },
                    "data_hora_fim": {
                        "type": "string",
                        "description": "Data e hora de término da entrevista no formato ISO 8601 (ex: 2026-11-10T15:00:00)."
                    }
                },
                "required": [
                    "nome_candidato",
                    "email_candidato",
                    "data_hora_inicio",
                    "data_hora_fim"
                ]
            }
        }
    },
    {
        "type": "function", #tipo de ferramenta (função)
        "function": {
            "name": "registrar_candidato_planilha", #nome da função
            "description": "Registrar informações do candidato na planilha do Google Sheets.", #descrição da função
            "parameters": {
                "type": "object", #tipo de parâmetro (objeto)
                "properties": { #propriedades do objeto candidato
                    "nome": {"type": "string"},
                    "email": {"type": "string"},
                    "vaga": {"type": "string"},
                    "status": {"type": "string"},
                    "data_hora_inicio": {"type": "string"},
                    "data_hora_fim": {"type": "string"}
                },
                "required": ["nome", "email"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "consultar_disponibilidade",
            "description": (
                "Listar horários livres quando o usuário pedir sugestões ou perguntar pela disponibilidade. "
                "Não use esta ferramenta como única ação quando o usuário já informou um horário e pediu para agendar."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "data": {"type": "string", "description": "Data no formato AAAA-MM-DD."},
                    "duracao_minutos": {"type": "integer", "default": 60}
                },
                "required": ["data"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "remarcar_entrevista",
            "description": "Remarcar uma entrevista existente pelo nome do candidato.",
            "parameters": {
                "type": "object",
                "properties": {
                    "nome_candidato": {"type": "string"},
                    "data_hora_inicio": {"type": "string"},
                    "data_hora_fim": {"type": "string"}
                },
                "required": ["nome_candidato", "data_hora_inicio", "data_hora_fim"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "cancelar_entrevista",
            "description": "Cancelar uma entrevista existente pelo nome do candidato.",
            "parameters": {
                "type": "object",
                "properties": {"nome_candidato": {"type": "string"}},
                "required": ["nome_candidato"]
            }
        }
    }
]

#prompt para definir as regras do agente e os padrões para os dados informados
PROMPT = (
    "Você é um agente de recrutamento que interage com recrutadores e gerencia entrevistas. "
    "Seu objetivo é coletar informações dos candidatos, agendar entrevistas no Google Calendar com link do Google Meet, "
    "e registrar os dados na planilha do Google Sheets. A própria ferramenta de agendamento valida conflitos. "
    "Siga as ações solicitadas pelo usuário. Para agendar uma nova entrevista, obtenha nome, e-mail, vaga, status e data/hora de início "
    "no formato ISO 8601 (ex: 2026-11-10T14:00:00); se não houver horário de término, use duração padrão de 1 hora. "
    "Sempre que agendar uma entrevista, registre também o candidato na planilha com os mesmos dados e horários. "
    "Quando o usuário já fornecer nome, e-mail, data e horário e usar verbos como agende ou marque, chame diretamente "
    "agendar_entrevista_com_meet; não encerre a solicitação apenas consultando disponibilidade. "
    "Se o usuário pedir apenas para registrar os dados, ou informar que a reunião já está agendada, use somente a ferramenta da planilha "
    "e não crie outro evento no Calendar."
)


def _horarios_livres(data_texto, duracao_minutos=60):
    """Retorna horários úteis sem conflito, em intervalos de 30 minutos."""
    dia = datetime.fromisoformat(data_texto).date()
    inicio_dia = datetime.combine(dia, datetime.min.time()).astimezone()
    fim_dia = inicio_dia + timedelta(days=1)
    eventos = listar_eventos_agenda(inicio_dia, fim_dia)
    ocupados = []
    for evento in eventos:
        inicio = evento.get("start", {}).get("dateTime")
        fim = evento.get("end", {}).get("dateTime")
        if inicio and fim:
            ocupados.append((datetime.fromisoformat(inicio).replace(tzinfo=None),
                             datetime.fromisoformat(fim).replace(tzinfo=None)))
    duracao = timedelta(minutes=int(duracao_minutos or 60))
    cursor = datetime.combine(dia, datetime.min.time()).replace(hour=9)
    limite = cursor.replace(hour=18)
    livres = []
    while cursor + duracao <= limite:
        if not any(cursor < fim and cursor + duracao > inicio for inicio, fim in ocupados):
            livres.append(cursor.isoformat(timespec="minutes"))
        cursor += timedelta(minutes=30)
    return livres


def _intervalo_disponivel(inicio_texto, fim_texto):
    inicio, fim = datetime.fromisoformat(inicio_texto), datetime.fromisoformat(fim_texto)
    eventos = listar_eventos_agenda(inicio.astimezone(), fim.astimezone())
    return not eventos


def analisar_curriculo(texto_curriculo, nome="", vaga=""):
    """Estrutura os dados do currículo e produz um resumo para recrutamento."""
    if client is None:
        raise ValueError("Configure GROQ_API_KEY para analisar currículos.")
    instrucao = (
        "Analise o currículo abaixo para recrutamento. Responda somente com JSON válido "
        "contendo as chaves nome, email, telefone, experiencias, habilidades, formacao e resumo. "
        "Experiencias, habilidades e formacao devem ser textos objetivos em português. "
        "Não invente informações; use 'Não informado' quando necessário. "
        f"Nome informado: {nome or 'não informado'}. Vaga: {vaga or 'não informada'}.\n\n"
        f"CURRÍCULO:\n{texto_curriculo[:30000]}"
    )
    mensagens = [
        {"role": "system", "content": "Você é um analista de currículos preciso e objetivo."},
        {"role": "user", "content": instrucao},
    ]
    try:
        resposta = client.chat.completions.create(
            model=MODELO_GROQ,
            messages=mensagens,
            response_format={"type": "json_object"},
        )
    except Exception:
        # Alguns modelos da Groq falham antes de responder no modo JSON estrito.
        resposta = client.chat.completions.create(
            model=MODELO_GROQ,
            messages=mensagens,
        )

    conteudo = (resposta.choices[0].message.content or "").strip()
    texto_json = conteudo
    if "```" in texto_json:
        blocos = texto_json.split("```")
        texto_json = next(
            (bloco.removeprefix("json").strip() for bloco in blocos
             if "{" in bloco and "}" in bloco),
            texto_json,
        )
    inicio, fim = texto_json.find("{"), texto_json.rfind("}")
    if inicio >= 0 and fim > inicio:
        try:
            return json.loads(texto_json[inicio:fim + 1])
        except json.JSONDecodeError:
            pass

    # Mantém o fluxo revisável mesmo se o modelo responder texto não estruturado.
    return {
        "nome": nome or "Não informado",
        "email": "Não informado",
        "telefone": "Não informado",
        "experiencias": "Revisar no texto extraído do currículo.",
        "habilidades": "Revisar no texto extraído do currículo.",
        "formacao": "Revisar no texto extraído do currículo.",
        "resumo": conteudo or "O modelo não retornou uma análise estruturada.",
    }


def gerar_resumo_rag(dados_candidato, pergunta=""):
    """Gera síntese usando como contexto apenas os dados recuperados do candidato."""
    if client is None:
        raise ValueError("Configure GROQ_API_KEY para gerar o resumo.")
    contexto = json.dumps(dados_candidato, ensure_ascii=False, default=str)
    prompt = (
        "Use exclusivamente o contexto recuperado abaixo. Produza um resumo executivo do candidato "
        "com perfil, experiências relevantes, habilidades, formação, aderência à vaga, pontos fortes "
        "e pontos que precisam ser validados em entrevista. Não invente dados. "
        "Use títulos curtos e listas com marcadores. Não use tabelas, HTML ou linhas muito longas. "
        f"Pergunta adicional: {pergunta or 'nenhuma'}.\n\nCONTEXTO RECUPERADO:\n{contexto[:30000]}"
    )
    resposta = client.chat.completions.create(
        model=MODELO_GROQ,
        messages=[
            {"role": "system", "content": "Você resume candidatos usando somente evidências recuperadas."},
            {"role": "user", "content": prompt},
        ],
    )
    return resposta.choices[0].message.content or "Não foi possível gerar o resumo."

#função para normalizar os dados de entrada do usuário
def normalizar(texto):
    """Normalizar, removendo acentos e convertendo o pedido para minúsculas."""
    sem_acento = unicodedata.normalize("NFKD", texto)
    return "".join(
        letra for letra in sem_acento
        if not unicodedata.combining(letra)
    ).lower()

#função para executar o agente de recrutamento
def executar_agente_rh(mensagem_usuario, _apos_consulta=False):
    """Executa o agente de recrutamento, interpretando a mensagem do usuário e chamando as funções apropriadas."""

    if client is None:
        return [("erro", "Configure a chave de API do Groq para usar o agente.")]

    #enviar a mensagem do usuário para o modelo gpt-oss-20b hospedado na Groq
    resposta = client.chat.completions.create(
        model=MODELO_GROQ,
        messages=[
            {"role": "system", "content": PROMPT}, #papel/comportamento do agente
            {"role": "user", "content": mensagem_usuario} #mensagem do usuário
        ],
        tools=FERRAMENTAS, #ferramentas disponíveis para o agente
        tool_choice="auto" #o agente escolhe automaticamente a ferramenta apropriada
    )

    #extrair a mensagem retornada pela IA dentro da resposta da API
    mensagem = resposta.choices[0].message

    #busca as ferramentas disponíveis pelo modelo
    tool_calls = mensagem.tool_calls or []

    #se não chamar nenhuma ferramenta, retorna a resposta textual
    if not tool_calls:
        return [("texto", mensagem.content or "Ops, não sei fazer isso.")]

    resultados = []
    argumentos_agendamento = None
    argumentos_planilha = None
    consulta_realizada = False
    resumo_disponibilidade = ""

    for chamada in tool_calls:
        nome = chamada.function.name
        argumentos = json.loads(chamada.function.arguments)
        if nome == "agendar_entrevista_com_meet":
            argumentos_agendamento = argumentos
        elif nome == "registrar_candidato_planilha":
            argumentos_planilha = argumentos
        elif nome == "consultar_disponibilidade":
            try:
                livres = _horarios_livres(argumentos["data"], argumentos.get("duracao_minutos", 60))
                texto = ", ".join(hora[11:16] for hora in livres) or "Nenhum horário livre."
                resumo_disponibilidade = f"Horários disponíveis em {argumentos['data']}: {texto}"
                consulta_realizada = True
                resultados.append(("texto", resumo_disponibilidade))
            except Exception as erro:
                resultados.append(("erro", f"Falha ao consultar disponibilidade: {erro}"))
        elif nome == "remarcar_entrevista":
            try:
                evento = buscar_evento_entrevista(argumentos["nome_candidato"])
                if not evento:
                    raise ValueError("entrevista futura não encontrada")
                if not _intervalo_disponivel(argumentos["data_hora_inicio"], argumentos["data_hora_fim"]):
                    livres = _horarios_livres(argumentos["data_hora_inicio"][:10], 60)[:5]
                    raise ValueError("horário ocupado. Sugestões: " + ", ".join(h[11:16] for h in livres))
                remarcar_entrevista(evento["id"], argumentos["data_hora_inicio"], argumentos["data_hora_fim"])
                resultados.append(("calendar", "Entrevista remarcada com sucesso."))
            except Exception as erro:
                resultados.append(("erro", f"Falha ao remarcar entrevista: {erro}"))
        elif nome == "cancelar_entrevista":
            try:
                evento = buscar_evento_entrevista(argumentos["nome_candidato"])
                if not evento:
                    raise ValueError("entrevista futura não encontrada")
                cancelar_entrevista(evento["id"])
                if PLANILHA_ID:
                    atualizar_status_candidato(PLANILHA_ID, argumentos["nome_candidato"], "Entrevista cancelada")
                resultados.append(("calendar", "Entrevista cancelada e cadastro atualizado."))
            except Exception as erro:
                resultados.append(("erro", f"Falha ao cancelar entrevista: {erro}"))
        else:
            resultados.append(("erro", f"Função desconhecida: {nome}"))

    # Alguns modelos primeiro consultam a agenda e encerram o turno. Para um
    # pedido explícito de agendamento, fazemos uma segunda etapa automática e
    # orientamos o modelo a executar a ação solicitada.
    pedido_normalizado = normalizar(mensagem_usuario)
    pediu_agendamento = any(
        termo in pedido_normalizado
        for termo in ("agende", "agendar", "marque", "marcar entrevista")
    )
    if (consulta_realizada and pediu_agendamento and not argumentos_agendamento
            and not _apos_consulta):
        continuacao = executar_agente_rh(
            mensagem_usuario
            + "\n\nA consulta de disponibilidade já foi concluída: "
            + resumo_disponibilidade
            + "\nAgora execute o agendamento solicitado no horário informado, gere o Google Meet "
              "e registre o candidato na planilha. Não consulte a disponibilidade novamente.",
            _apos_consulta=True,
        )
        if any(tipo in ("calendar", "sheets") for tipo, _ in continuacao):
            return continuacao
        return resultados + continuacao

    agendamento_concluido = False
    if argumentos_agendamento:
        try:
            if not _intervalo_disponivel(
                argumentos_agendamento["data_hora_inicio"],
                argumentos_agendamento["data_hora_fim"],
            ):
                livres = _horarios_livres(argumentos_agendamento["data_hora_inicio"][:10], 60)[:5]
                raise ValueError("horário ocupado. Sugestões: " + ", ".join(h[11:16] for h in livres))
            link_meet = agendar_entrevista_com_meet(
                argumentos_agendamento["nome_candidato"],
                argumentos_agendamento["email_candidato"],
                argumentos_agendamento["data_hora_inicio"],
                argumentos_agendamento["data_hora_fim"]
            )
            resultados.append(("calendar", link_meet))
            agendamento_concluido = True
        except Exception as erro:
            resultados.append(("erro", f"Falha ao agendar entrevista: {erro}"))

    if argumentos_planilha or agendamento_concluido:
        dados_candidato = {
            **(argumentos_agendamento or {}),
            **(argumentos_planilha or {}),
        }
        nome = dados_candidato.get("nome") or dados_candidato.get("nome_candidato")
        email = dados_candidato.get("email") or dados_candidato.get("email_candidato")

        if not PLANILHA_ID:
            resultados.append(("erro", "Configure PLANILHA_ID no arquivo .env para registrar candidatos."))
        elif not nome or not email:
            resultados.append(("erro", "Nome e e-mail são obrigatórios para registrar o candidato na planilha."))
        else:
            try:
                resultado = registrar_candidato_planilha(
                    PLANILHA_ID,
                    nome,
                    email,
                    vaga=dados_candidato.get("vaga", "Não informada"),
                    status=dados_candidato.get("status", ""),
                    data_hora_inicio=dados_candidato.get("data_hora_inicio"),
                    data_hora_fim=dados_candidato.get("data_hora_fim"),
                )
                resultados.append(("sheets", resultado))
            except Exception as erro:
                resultados.append(("erro", f"Falha ao registrar candidato no Google Sheets: {erro}"))

    return resultados
