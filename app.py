"""Interface Flask da Central de Recrutamento."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from flask import Flask, redirect, render_template, request, url_for

import agent
import google_tools as google
import recruiting_store as store
from resume_tools import extrair_texto_curriculo, salvar_curriculo_supabase

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024
FUSO = ZoneInfo("America/Sao_Paulo")
ABAS = {
    "agenda": "Agenda", "assistente": "Assistente de IA",
    "candidatos": "Candidatos", "pipeline": "Pipeline",
    "resumo": "Resumo RAG", "dashboard": "Dashboard",
}


@app.route("/")
def inicio():
    return redirect(url_for("pagina", aba="agenda"))


@app.route("/<aba>", methods=["GET", "POST"])
def pagina(aba):
    if aba not in ABAS:
        return "Página indisponível", 404
    contexto = {"aba": aba, "abas": ABAS, "resultados": [], "etapas": store.ETAPAS_PIPELINE}
    try:
        if request.method == "POST":
            processar(aba, contexto)
        carregar(aba, contexto)
    except Exception as erro:
        contexto["resultados"].append(("erro", str(erro)))
    return render_template("recrutamento.html", **contexto)


def carregar(aba, contexto):
    if aba == "agenda":
        dia = date.fromisoformat(request.args.get("dia", datetime.now(FUSO).date().isoformat()))
        segunda = dia - timedelta(days=dia.weekday())
        inicio = datetime.combine(segunda, datetime.min.time(), FUSO)
        eventos = google.listar_eventos_agenda(inicio, inicio + timedelta(days=7))
        livres = agent._horarios_livres(dia.isoformat())
        contexto.update(dia=dia, anterior=dia - timedelta(days=1), proximo=dia + timedelta(days=1),
                        dias=[segunda + timedelta(days=i) for i in range(7)], eventos=eventos,
                        livres=[horario[11:16] for horario in livres])
    elif aba in {"candidatos", "pipeline", "resumo"}:
        contexto["candidatos"] = store.listar_candidatos(
            request.args.get("busca", ""), request.args.get("vaga", ""), request.args.get("etapa", "")
        )
        selecionado = request.args.get("id")
        if selecionado:
            contexto["candidato"] = next((c for c in contexto["candidatos"] if c["id"] == selecionado), None)
            if aba == "candidatos" and contexto["candidato"]:
                contexto["historico"] = store.listar_movimentacoes(selecionado)
    elif aba == "dashboard":
        contexto["indicadores"] = store.dados_dashboard()


def processar(aba, contexto):
    form = request.form
    resultados = contexto["resultados"]
    acao = form.get("acao")
    if aba in {"agenda", "assistente"} and acao == "upload":
        arquivo = request.files["curriculo"]
        conteudo = arquivo.read()
        texto = extrair_texto_curriculo(arquivo.filename, conteudo)
        dados = agent.analisar_curriculo(texto, form.get("nome", ""), form.get("vaga", ""))
        salvar_curriculo_supabase(arquivo.filename, conteudo, {
            **dados, "texto_extraido": texto, "vaga": form.get("vaga") or None,
        })
        resultados.append(("sucesso", "Currículo processado e salvo."))
    elif aba == "assistente" and acao == "assistente":
        pedido = form.get("pedido", "").strip()
        if not pedido:
            raise ValueError("Escreva uma instrução para o assistente.")
        resultados.extend(agent.executar_agente_rh(pedido))
    elif aba == "agenda":
        processar_agenda(acao, form, resultados)
    elif aba in {"candidatos", "resumo"}:
        candidato = next((c for c in store.listar_candidatos() if c["id"] == form.get("id")), None)
        if candidato is None:
            raise ValueError("Candidato indisponível.")
        if aba == "resumo" and acao == "resumo":
            contexto["resumo"] = agent.gerar_resumo_rag(candidato, form.get("foco", ""))
        elif aba == "candidatos" and acao == "mover":
            etapa = form["etapa"]
            if etapa not in store.ETAPAS_PIPELINE:
                raise ValueError("Etapa inválida.")
            store.mover_candidato(candidato, etapa, form.get("responsavel", ""), form.get("observacao", ""))
            resultados.append(("sucesso", "Etapa atualizada."))
        elif aba == "candidatos" and acao == "email" and form.get("aprovar") == "sim":
            google.enviar_email_recrutamento(candidato["email"], form["assunto"], form["mensagem"])
            resultados.append(("sucesso", "E-mail enviado."))
            store.registrar_comunicacao({
                "candidato_id": candidato["id"], "destinatario": candidato["email"],
                "assunto": form["assunto"], "corpo": form["mensagem"], "status": "Enviado",
            })


def processar_agenda(acao, form, resultados):
    nome = form["nome"].strip()
    evento = None
    if acao in {"remarcar", "cancelar"}:
        evento = google.buscar_evento_entrevista(nome)
        if not evento:
            raise ValueError("Entrevista futura não encontrada.")
    if acao == "cancelar":
        google.cancelar_entrevista(evento["id"])
        resultados.append(("sucesso", "Entrevista cancelada."))
        if agent.PLANILHA_ID:
            google.atualizar_status_candidato(agent.PLANILHA_ID, nome, "Entrevista cancelada")
        return
    if acao not in {"agendar", "remarcar"}:
        raise ValueError("Ação de agenda inválida.")
    inicio = datetime.fromisoformat(form["inicio"]).replace(tzinfo=FUSO)
    minutos = int(form["duracao"])
    if minutos not in {30, 45, 60, 90}:
        raise ValueError("Duração inválida.")
    fim = inicio + timedelta(minutes=minutos)
    conflitos = google.listar_eventos_agenda(inicio, fim)
    if any(not evento or item.get("id") != evento["id"] for item in conflitos):
        sugestoes = agent._horarios_livres(inicio.date().isoformat(), minutos)
        raise ValueError("Horário ocupado. Horários livres: " + (", ".join(h[11:16] for h in sugestoes) or "nenhum"))
    if evento:
        google.remarcar_entrevista(evento["id"], inicio.isoformat(), fim.isoformat())
        resultados.append(("sucesso", "Entrevista remarcada."))
        return
    email = form.get("email", "").strip()
    if not email:
        raise ValueError("Informe o e-mail do candidato.")
    link = google.agendar_entrevista_com_meet(nome, email, inicio.isoformat(), fim.isoformat())
    resultados.append(("calendar", link))
    if agent.PLANILHA_ID:
        resultado = google.registrar_candidato_planilha(
            agent.PLANILHA_ID, nome, email, vaga=form.get("vaga", ""),
            data_hora_inicio=inicio.isoformat(), data_hora_fim=fim.isoformat(),
        )
        resultados.append(("sheets", resultado))
    else:
        resultados.append(("erro", "Configure PLANILHA_ID para registrar a entrevista na planilha."))
