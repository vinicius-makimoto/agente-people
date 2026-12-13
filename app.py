"""Interface Flask da Central de Recrutamento."""
from datetime import date, datetime, timedelta
import os
import secrets
from pathlib import Path
from zoneinfo import ZoneInfo

from flask import Flask, abort, redirect, render_template, request, send_from_directory, session, url_for
import requests

import agent
import google_tools as google
import recruiting_store as store
from resume_tools import extrair_texto_curriculo, salvar_curriculo_supabase

app = Flask(__name__)
ARTE_LOGIN = Path(app.root_path) / "img" / "agente-people-fundo-compartilhado.jpg"
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024
app.config.update(
    SECRET_KEY=os.getenv("FLASK_SECRET_KEY"),
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE") == "1",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
)
FUSO = ZoneInfo("America/Sao_Paulo")
ABAS = {
    "assistente": "Assistente de IA", "agenda": "Agenda",
    "candidatos": "Candidatos", "pipeline": "Pipeline",
    "resumo": "Resumo RAG", "dashboard": "Dashboard",
}


@app.before_request
def proteger_acesso():
    if request.endpoint in {"static", "arte_login", None}:
        return
    if not app.secret_key:
        return "Configure FLASK_SECRET_KEY no arquivo .env.", 503
    if request.endpoint != "autenticacao" and not session.get("usuario_id"):
        return redirect(url_for("autenticacao", tela="login"), code=303)
    if request.method == "POST":
        esperado = session.get("csrf", "")
        if not esperado or not secrets.compare_digest(esperado, request.form.get("csrf", "")):
            abort(400, "Formulário expirado. Recarregue a página.")


@app.context_processor
def contexto_sessao():
    return {"csrf": session.setdefault("csrf", secrets.token_urlsafe(32))} if app.secret_key else {}


def supabase_auth(caminho, dados, token=None):
    projeto = os.getenv("SUPABASE_URL", "").rstrip("/")
    chave = os.getenv("SUPABASE_PUBLISHABLE_KEY") or os.getenv("SUPABASE_ANON_KEY")
    if not projeto or not chave:
        raise ValueError("Configure SUPABASE_URL e SUPABASE_PUBLISHABLE_KEY.")
    headers = {"apikey": chave}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    metodo = requests.put if caminho == "user" else requests.post
    resposta = metodo(f"{projeto}/auth/v1/{caminho}", headers=headers, json=dados, timeout=15)
    return resposta.ok, resposta.json() if resposta.content else {}


@app.route("/conta/<tela>", methods=["GET", "POST"])
def autenticacao(tela):
    if tela not in {"login", "cadastro", "recuperar", "redefinir", "sair"}:
        abort(404)
    mensagem = erro = ""
    token_hash = request.form.get("token_hash") if request.method == "POST" else request.args.get("token_hash")
    if tela == "sair" and request.method != "POST":
        abort(405)
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        senha = request.form.get("senha", "")
        try:
            if tela == "sair":
                session.clear()
                return redirect(url_for("autenticacao", tela="login"), code=303)
            if tela in {"cadastro", "redefinir"} and (
                len(senha) < 8 or senha != request.form.get("confirmacao")
            ):
                raise ValueError("Use ao menos oito caracteres e confirme a mesma senha.")
            if tela == "login":
                ok, dados = supabase_auth("token?grant_type=password", {"email": email, "password": senha})
                if not ok or not dados.get("user", {}).get("id"):
                    raise ValueError("E-mail ou senha inválidos. Se acabou de se cadastrar, confirme o e-mail.")
                session.clear()
                session.permanent = True
                session["usuario_id"] = dados["user"]["id"]
                usuario = dados["user"]
                nome = (usuario.get("user_metadata") or {}).get("nome")
                session["usuario_nome"] = nome.strip()[:120] if isinstance(nome, str) else ""
                session["usuario_email"] = usuario.get("email") or email
                return redirect(url_for("inicio"), code=303)
            if tela == "cadastro":
                nome = request.form.get("nome", "").strip()
                if not nome:
                    raise ValueError("Informe seu nome.")
                ok, _ = supabase_auth("signup", {"email": email, "password": senha, "data": {"nome": nome}})
                if not ok:
                    raise ValueError("Não foi possível criar a conta. Confira os dados e tente novamente.")
                mensagem = "Cadastro recebido. Confira seu e-mail antes de entrar."
            if tela == "recuperar":
                supabase_auth("recover", {"email": email})
                mensagem = "Se houver uma conta para esse e-mail, você receberá um link de recuperação."
            if tela == "redefinir":
                if not token_hash:
                    raise ValueError("Link inválido. Solicite uma nova redefinição.")
                ok, dados = supabase_auth("verify", {"token_hash": token_hash, "type": "recovery"})
                if not ok or not dados.get("access_token"):
                    raise ValueError("Link inválido ou expirado. Solicite uma nova redefinição.")
                ok, _ = supabase_auth("user", {"password": senha}, dados["access_token"])
                if not ok:
                    raise ValueError("Não foi possível salvar essa senha. Solicite um novo link e tente novamente.")
                session.clear()
                return redirect(url_for("autenticacao", tela="login", redefinida="1"), code=303)
        except requests.RequestException:
            erro = "O serviço de autenticação está indisponível. Tente novamente."
        except ValueError as exc:
            erro = str(exc)
    if tela == "login" and request.args.get("redefinida") == "1":
        mensagem = "Senha redefinida. Entre com a nova senha."
    return render_template("autenticacao.html", tela=tela, mensagem=mensagem, erro=erro,
                           token_hash=token_hash,
                           tem_arte=ARTE_LOGIN.is_file()), 200, {
        "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
    }


@app.get("/conta/arte.jpg")
def arte_login():
    return send_from_directory(ARTE_LOGIN.parent, ARTE_LOGIN.name)


@app.route("/")
def inicio():
    return redirect(url_for("pagina", aba="assistente"))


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
        candidato_id = request.args.get("candidato_id")
        if candidato_id and request.method == "GET":
            contexto["agendamento_candidato"] = next(
                (item for item in store.listar_candidatos() if str(item["id"]) == candidato_id),
                None,
            )
        dia = date.fromisoformat(request.args.get("dia", datetime.now(FUSO).date().isoformat()))
        segunda = dia - timedelta(days=dia.weekday())
        inicio = datetime.combine(segunda, datetime.min.time(), FUSO)
        eventos = google.listar_eventos_agenda(inicio, inicio + timedelta(days=7))
        dias = [segunda + timedelta(days=i) for i in range(7)]
        grade, primeira, ultima = montar_grade(dias, eventos)
        livres = agent._horarios_livres(dia.isoformat())
        contexto.update(dia=dia, anterior=dia - timedelta(days=7), proximo=dia + timedelta(days=7),
                        dias=dias, grade=grade, horas=range(primeira, ultima),
                        livres=[horario[11:16] for horario in livres])
    elif aba == "pipeline":
        candidatos = store.listar_candidatos()
        vaga = request.args.get("vaga", "")
        colunas = {etapa: [] for etapa in store.ETAPAS_PIPELINE}
        for candidato in candidatos:
            if not vaga or candidato.get("vaga") == vaga:
                etapa = candidato.get("etapa") or "Inscrito"
                colunas.setdefault(etapa, []).append(candidato)
        contexto.update(
            vagas=sorted({c["vaga"] for c in candidatos if c.get("vaga")}, key=str.casefold),
            vaga_pipeline=vaga, total_pipeline=len(candidatos), colunas_pipeline=colunas,
        )
    elif aba in {"candidatos", "resumo"}:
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


def montar_grade(dias, eventos):
    grade = {dia: {"inteiros": [], "horarios": []} for dia in dias}
    primeira, ultima = 8, 19
    for evento in eventos:
        if evento.get("status") == "cancelled":
            continue
        inicio, fim = evento.get("start", {}), evento.get("end", {})
        titulo = evento.get("summary") or "Compromisso"
        if inicio.get("date") and fim.get("date"):
            for dia in dias:
                if inicio["date"] <= dia.isoformat() < fim["date"]:
                    grade[dia]["inteiros"].append(titulo)
        elif inicio.get("dateTime") and fim.get("dateTime"):
            a = datetime.fromisoformat(inicio["dateTime"])
            b = datetime.fromisoformat(fim["dateTime"])
            a = a.astimezone(FUSO) if a.tzinfo else a.replace(tzinfo=FUSO)
            b = b.astimezone(FUSO) if b.tzinfo else b.replace(tzinfo=FUSO)
            for dia in dias:
                zero = datetime.combine(dia, datetime.min.time(), FUSO)
                parte_inicio, parte_fim = max(a, zero), min(b, zero + timedelta(days=1))
                if parte_inicio >= parte_fim:
                    continue
                de = (parte_inicio - zero).total_seconds() / 60
                ate = (parte_fim - zero).total_seconds() / 60
                primeira, ultima = min(primeira, int(de // 60)), max(ultima, int((ate + 59.999) // 60))
                faixa = f"{parte_inicio:%H:%M}–{parte_fim:%H:%M}"
                grade[dia]["horarios"].append({
                    "de": de, "ate": ate, "titulo": titulo, "faixa": faixa,
                    "id": evento.get("id", ""), "meet": evento.get("hangoutLink") or "",
                    "nome": titulo.removeprefix("Entrevista com ") if titulo.startswith("Entrevista com ") else "",
                })
    for coluna in grade.values():
        finais = []
        for item in sorted(coluna["horarios"], key=lambda item: item["de"]):
            indice = next((i for i, fim in enumerate(finais) if fim <= item["de"]), len(finais))
            if indice == len(finais):
                finais.append(item["ate"])
            else:
                finais[indice] = item["ate"]
            item["faixa_index"] = indice
        coluna["largura"] = len(finais) or 1
    return grade, primeira, ultima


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
        evento_id = form.get("evento_id")
        if evento_id:
            evento = google.obter_evento_agenda(evento_id)
            titulo = evento.get("summary") or ""
            if not titulo.startswith("Entrevista com ") or evento.get("status") == "cancelled":
                raise ValueError("A entrevista selecionada não está disponível.")
            nome = titulo.removeprefix("Entrevista com ")
        else:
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
