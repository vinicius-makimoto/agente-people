"""Interface Streamlit da Central de Recrutamento."""

import html
import hashlib
import json
import os
import re
from datetime import date, datetime, time, timedelta
from pathlib import Path

import streamlit as st

from agent import (MODELO_GROQ, PLANILHA_ID, analisar_curriculo,
                   executar_agente_rh, gerar_resumo_rag)
from google_tools import (agendar_entrevista_com_meet, buscar_evento_entrevista,
                          atualizar_status_candidato, cancelar_entrevista,
                          enviar_email_recrutamento, listar_eventos_agenda,
                          remarcar_entrevista, registrar_candidato_planilha)
from recruiting_store import (ETAPAS_PIPELINE, atualizar_candidato,
                              dados_dashboard, listar_candidatos,
                              listar_movimentacoes, mover_candidato,
                              registrar_comunicacao)
from resume_tools import (extrair_texto_curriculo, listar_candidatos_supabase,
                          salvar_curriculo_supabase, supabase_configurado)

st.set_page_config(page_title="Central de Recrutamento", page_icon="💼", layout="wide")
st.markdown(f"<style>{Path(__file__).with_name('styles.css').read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


def inicio_da_semana(dia):
    return dia - timedelta(days=dia.weekday())


def horario_evento(evento, chave):
    dados = evento.get(chave, {})
    valor = dados.get("dateTime")
    if valor:
        return datetime.fromisoformat(valor)
    # Eventos de dia inteiro usam apenas a propriedade "date".
    data_evento = dados.get("date")
    return datetime.combine(date.fromisoformat(data_evento), time.min) if data_evento else None


def carregar_semana(segunda):
    inicio = datetime.combine(segunda, time.min).astimezone()
    fim = datetime.combine(segunda + timedelta(days=7), time.min).astimezone()
    return listar_eventos_agenda(inicio, fim)


def intervalos_livres(eventos, dia, duracao=60):
    ocupados = []
    for evento in eventos:
        inicio, fim = horario_evento(evento, "start"), horario_evento(evento, "end")
        if inicio and fim and inicio.date() == dia:
            ocupados.append((inicio.replace(tzinfo=None), fim.replace(tzinfo=None)))
    livres, cursor = [], datetime.combine(dia, time(9))
    limite, passo, tamanho = datetime.combine(dia, time(18)), timedelta(minutes=30), timedelta(minutes=duracao)
    while cursor + tamanho <= limite:
        if not any(cursor < fim and cursor + tamanho > inicio for inicio, fim in ocupados):
            livres.append(cursor)
        cursor += passo
    return livres


def seletor_data_hora(prefixo, data_padrao):
    col_data, col_hora = st.columns([1.45, 1])
    dia = col_data.date_input("Data", value=data_padrao, key=f"{prefixo}_data")
    hora = col_hora.time_input("Horário", value=time(10), step=1800, key=f"{prefixo}_hora")
    return datetime.combine(dia, hora)


def navegar_agenda_modal(deslocamento=0, ir_para_hoje=False):
    """Atualiza o dia do modal antes que seus componentes sejam renderizados."""
    data_atual = st.session_state.get("agenda_modal_data", date.today())
    st.session_state.agenda_modal_data = (
        date.today() if ir_para_hoje else data_atual + timedelta(days=deslocamento)
    )


def processar_upload_curriculo(arquivo, nome="", vaga=""):
    """Extrai, estrutura e salva um currículo no Supabase."""
    bytes_curriculo = arquivo.getvalue()
    texto_curriculo = extrair_texto_curriculo(arquivo.name, bytes_curriculo)
    dados_extraidos = analisar_curriculo(texto_curriculo, nome, vaga)
    linhas_texto = [linha.strip() for linha in texto_curriculo.splitlines() if linha.strip()]
    nome_extraido = next(
        (linha for linha in linhas_texto[:8]
         if 2 <= len(linha.split()) <= 6 and len(linha) <= 80
         and not any(termo in linha.casefold() for termo in
                     ("currículo", "curriculum", "experiência", "formação", "email", "telefone"))),
        "Não informado",
    )
    email_encontrado = re.search(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", texto_curriculo)
    telefone_encontrado = re.search(
        r"(?:\+?55\s*)?(?:\(?\d{2}\)?\s*)?\d{4,5}[-\s]?\d{4}", texto_curriculo
    )
    if not dados_extraidos.get("nome") or dados_extraidos.get("nome") == "Não informado":
        dados_extraidos["nome"] = nome or nome_extraido
    if not dados_extraidos.get("email") or dados_extraidos.get("email") == "Não informado":
        dados_extraidos["email"] = email_encontrado.group(0) if email_encontrado else "Não informado"
    if not dados_extraidos.get("telefone") or dados_extraidos.get("telefone") == "Não informado":
        dados_extraidos["telefone"] = telefone_encontrado.group(0) if telefone_encontrado else "Não informado"
    for campo in ("experiencias", "habilidades", "formacao"):
        if isinstance(dados_extraidos.get(campo), list):
            dados_extraidos[campo] = "\n".join(
                f"• {item}" for item in dados_extraidos[campo]
            )
    dados_extraidos.update({
        "nome": dados_extraidos.get("nome") or nome,
        "vaga": vaga or dados_extraidos.get("vaga", ""),
        "texto_extraido": texto_curriculo,
    })
    st.session_state.curriculo_revisao = dados_extraidos
    st.session_state.curriculo_arquivo = {
        "nome": arquivo.name,
        "conteudo": bytes_curriculo,
    }
    registro = salvar_curriculo_supabase(
        arquivo.name, bytes_curriculo, dados_extraidos
    )
    st.session_state.curriculo_salvo = registro
    st.session_state.curriculo_hash = hashlib.sha256(bytes_curriculo).hexdigest()
    return dados_extraidos


def exibir_detalhes_curriculo(candidato, resumo_gerado=""):
    """Apresenta todos os dados diretamente na página, sem modal."""
    identificador = str(
        candidato.get("id") or candidato.get("arquivo_path") or candidato.get("nome")
    )
    sufixo = hashlib.sha1(identificador.encode("utf-8")).hexdigest()[:10]
    resumo = resumo_gerado or candidato.get("resumo") or "Não informado"
    resumo = re.sub(r"<br\s*/?>", "\n", str(resumo), flags=re.I)
    with st.container(border=True, key="candidate_details_panel"):
        st.markdown(f"### {candidato.get('nome') or 'Candidato sem nome'}")
        st.caption(candidato.get("vaga") or "Vaga não informada")
        contato1, contato2 = st.columns(2)
        contato1.text_input(
            "E-mail", value=candidato.get("email") or "Não informado",
            disabled=True, key=f"det_email_{sufixo}",
        )
        contato2.text_input(
            "Telefone", value=candidato.get("telefone") or "Não informado",
            disabled=True, key=f"det_tel_{sufixo}",
        )
        st.text_area(
            "Resumo RAG" if resumo_gerado else "Resumo extraído",
            value=resumo, height=180, disabled=True, key=f"det_resumo_{sufixo}",
        )
        st.text_area(
            "Experiências", value=str(candidato.get("experiencias") or "Não informado"),
            height=180, disabled=True, key=f"det_exp_{sufixo}",
        )
        st.text_area(
            "Habilidades", value=str(candidato.get("habilidades") or "Não informado"),
            height=160, disabled=True, key=f"det_hab_{sufixo}",
        )
        st.text_area(
            "Formação", value=str(candidato.get("formacao") or "Não informado"),
            height=140, disabled=True, key=f"det_form_{sufixo}",
        )


@st.dialog("Agenda semanal", width="large")
def exibir_agenda_completa():
    """Exibe a semana em uma janela ampla sem alongar a página principal."""
    if "agenda_modal_data" not in st.session_state:
        st.session_state.agenda_modal_data = date.today()

    seletor, _ = st.columns([1.15, 3])
    data_modal = seletor.date_input("Ir para data", key="agenda_modal_data")
    segunda_modal = inicio_da_semana(data_modal)
    dias = [segunda_modal + timedelta(days=indice) for indice in range(7)]

    anterior, hoje, proxima, _ = st.columns(
        [.28, .5, .28, 6.5], gap="small", vertical_alignment="center"
    )
    anterior.button(
        "‹", help="Dia anterior", use_container_width=True,
        on_click=navegar_agenda_modal, args=(-1,)
    )
    hoje.button(
        "Hoje", use_container_width=True, on_click=navegar_agenda_modal,
        kwargs={"ir_para_hoje": True},
    )
    proxima.button(
        "›", help="Próximo dia", use_container_width=True,
        on_click=navegar_agenda_modal, args=(1,)
    )
    try:
        eventos = carregar_semana(segunda_modal)
    except Exception as erro:
        st.error(f"Não foi possível carregar o Google Calendar: {erro}")
        eventos = []

    nomes_dias = ["SEG", "TER", "QUA", "QUI", "SEX", "SÁB", "DOM"]
    def html_do_dia(dia, nome_dia):
        destaque = " selecionado" if dia == data_modal else ""
        indicador = '<span class="selected-badge">Selecionado</span>' if dia == data_modal else ""
        partes = [
            f'<div class="agenda-day-row{destaque}">',
            '<div class="agenda-day-date">',
            f'<b>{nome_dia}</b><strong>{dia.strftime("%d/%m/%Y")}</strong>{indicador}',
            '</div><div class="agenda-day-content">'
        ]
        eventos_dia = [
            evento for evento in eventos
            if horario_evento(evento, "start")
            and horario_evento(evento, "start").date() == dia
        ]
        for evento in eventos_dia:
            inicio = horario_evento(evento, "start")
            fim = horario_evento(evento, "end")
            titulo = evento.get("summary", "Compromisso")
            classe = "interview" if "entrevista" in titulo.lower() else "busy"
            dia_inteiro = "date" in evento.get("start", {})
            faixa = "Dia inteiro" if dia_inteiro else (
                f'{inicio.strftime("%H:%M")}–{fim.strftime("%H:%M")}'
                if fim else inicio.strftime("%H:%M")
            )
            partes.append(
                f'<div class="agenda-list-event {classe}"><b>{faixa}</b>'
                f'<span>{html.escape(titulo)}</span></div>'
            )
        if not eventos_dia:
            partes.append('<div class="agenda-no-events">Nenhum compromisso</div>')
        livres = intervalos_livres(eventos, dia)
        texto = " · ".join(item.strftime("%H:%M") for item in livres)
        partes.append(
            f'<div class="agenda-free"><b>Horários livres:</b> '
            f'{texto or "Sem horários disponíveis"}</div>'
        )
        partes.append('</div></div>')
        return "".join(partes)

    semana_html = "".join(
        html_do_dia(dia, nome) for dia, nome in zip(dias, nomes_dias)
    )
    st.markdown(
        f'<div class="agenda-week-list">{semana_html}</div>',
        unsafe_allow_html=True,
    )


groq_configurado = bool(os.environ.get("GROQ_API_KEY"))
google_configurado = os.path.exists("credentials.json")
planilha_configurada = bool(PLANILHA_ID)
supabase_ok = supabase_configurado()

with st.sidebar:
    st.markdown('<div class="brand-mark">TALENT WORKSPACE</div>', unsafe_allow_html=True)
    st.markdown("## Central de RH")
    st.caption("Assistente de recrutamento")
    st.divider()
    st.markdown("#### Integrações")
    for label, configurado in (("Assistente de IA", groq_configurado), ("Google Workspace", google_configurado), ("Planilha de candidatos", planilha_configurada), ("Currículos no Supabase", supabase_ok)):
        classe = "ok" if configurado else "off"
        st.markdown(f'<div class="status-line"><span class="status-dot {classe}"></span><span>{label}</span></div>', unsafe_allow_html=True)
        if not configurado:
            if label == "Currículos no Supabase" and os.getenv("SUPABASE_PUBLISHABLE_KEY"):
                st.caption("Configure SUPABASE_SECRET_KEY para dados privados.")
            else:
                st.caption("Verificar configuração")
    st.divider()
    st.caption("Modelo de IA")
    st.code(MODELO_GROQ, language=None)
    st.caption("Conectado via Groq Cloud")

st.markdown('<div class="eyebrow">OPERAÇÕES DE TALENT ACQUISITION</div>', unsafe_allow_html=True)
st.title("Gestão de recrutamento")
st.markdown('<div class="page-subtitle">Encontre horários livres, gerencie entrevistas e mantenha os dados dos candidatos em um único fluxo.</div>', unsafe_allow_html=True)

aba_agenda, aba_candidatos, aba_pipeline, aba_assistente, aba_resumo, aba_dashboard = st.tabs(
    ["Agenda", "Candidatos", "Pipeline", "Assistente de IA", "Resumo RAG", "Dashboard"]
)

with aba_agenda:
    topo_titulo, topo_data = st.columns([2.5, 1])
    with topo_titulo:
        st.markdown("### Disponibilidade do recrutador")
        st.caption("Visualize conflitos do Google Calendar antes de confirmar uma entrevista.")
    with topo_data:
        data_referencia = st.date_input("Semana de", value=date.today(), key="semana_referencia")

    segunda = inicio_da_semana(data_referencia)
    # A semana completa evita esconder entrevistas marcadas no fim de semana.
    dias = [segunda + timedelta(days=indice) for indice in range(7)]
    try:
        eventos_semana, erro_agenda = carregar_semana(segunda), None
    except Exception as erro:
        eventos_semana, erro_agenda = [], str(erro)
    if erro_agenda:
        st.warning(f"Não foi possível carregar o Google Calendar: {erro_agenda}")
    if "mensagem_agenda" in st.session_state:
        st.success(st.session_state.pop("mensagem_agenda"))

    metricas = st.columns(3)
    metricas[0].metric("Entrevistas na semana", sum("entrevista" in e.get("summary", "").lower() for e in eventos_semana))
    metricas[1].metric("Compromissos", len(eventos_semana))
    metricas[2].metric("Horários disponíveis", sum(len(intervalos_livres(eventos_semana, dia)) for dia in dias))

    if st.button("Ver agenda completa", type="primary", use_container_width=True):
        st.session_state.agenda_modal_data = data_referencia
        exibir_agenda_completa()

    st.markdown("### Gerenciar entrevista")
    acao = st.segmented_control("Ação", ["Agendar", "Remarcar", "Cancelar"], default="Agendar", label_visibility="collapsed")

    if acao == "Agendar":
        with st.form("form_agendar"):
            col1, col2 = st.columns(2)
            nome = col1.text_input("Nome do candidato", placeholder="Ana Souza")
            email = col2.text_input("E-mail", placeholder="ana@email.com")
            vaga = col1.text_input("Vaga", placeholder="Analista de Dados")
            duracao = col2.selectbox("Duração", [30, 45, 60, 90], index=2, format_func=lambda valor: f"{valor} min")
            inicio = seletor_data_hora("novo", date.today() + timedelta(days=1))
            curriculo_agendamento = st.file_uploader(
                "Currículo do candidato (opcional)",
                type=["pdf", "docx"],
                key="curriculo_agendamento",
            )
            confirmar = st.form_submit_button("Confirmar agendamento", type="primary", use_container_width=True)
        if confirmar:
            fim = inicio + timedelta(minutes=duracao)
            conflitos = [e for e in eventos_semana if horario_evento(e, "start") and horario_evento(e, "end") and inicio < horario_evento(e, "end").replace(tzinfo=None) and fim > horario_evento(e, "start").replace(tzinfo=None)]
            if not nome.strip() or not email.strip():
                st.error("Informe o nome e o e-mail do candidato.")
            elif conflitos:
                st.error("Este horário tem conflito na agenda. Escolha um dos horários livres exibidos acima.")
            else:
                try:
                    link = agendar_entrevista_com_meet(nome, email, inicio.isoformat(), fim.isoformat())
                    if PLANILHA_ID:
                        registrar_candidato_planilha(PLANILHA_ID, nome, email, vaga=vaga, status="Entrevista agendada", data_hora_inicio=inicio.isoformat(), data_hora_fim=fim.isoformat())
                    mensagem = f"Entrevista agendada e convite enviado. Google Meet: {link}"
                    if curriculo_agendamento:
                        try:
                            processar_upload_curriculo(
                                curriculo_agendamento, nome=nome, vaga=vaga
                            )
                            mensagem += " Currículo extraído e salvo no Supabase."
                        except Exception as erro_curriculo:
                            mensagem += f" O currículo não pôde ser processado: {erro_curriculo}"
                    st.session_state.mensagem_agenda = mensagem
                    st.rerun()
                except Exception as erro:
                    st.error(f"Não foi possível agendar: {erro}")

    elif acao == "Remarcar":
        with st.form("form_remarcar"):
            nome = st.text_input("Nome do candidato", placeholder="Ana")
            duracao = st.selectbox("Duração", [30, 45, 60, 90], index=2, format_func=lambda valor: f"{valor} min", key="duracao_remarcar")
            inicio = seletor_data_hora("remarcar", date.today() + timedelta(days=1))
            confirmar = st.form_submit_button("Reagendar e enviar atualização", type="primary", use_container_width=True)
        if confirmar:
            try:
                evento = buscar_evento_entrevista(nome)
                if not evento:
                    st.error("Não encontrei uma entrevista futura para esse candidato.")
                else:
                    remarcar_entrevista(evento["id"], inicio.isoformat(), (inicio + timedelta(minutes=duracao)).isoformat())
                    st.session_state.mensagem_agenda = "Entrevista reagendada. Os participantes receberam a atualização."
                    st.rerun()
            except Exception as erro:
                st.error(f"Não foi possível remarcar: {erro}")
    else:
        with st.form("form_cancelar"):
            nome = st.text_input("Nome do candidato", placeholder="Ana")
            confirmar = st.form_submit_button("Cancelar entrevista", type="primary", use_container_width=True)
        if confirmar:
            try:
                evento = buscar_evento_entrevista(nome)
                if not evento:
                    st.error("Não encontrei uma entrevista futura para esse candidato.")
                else:
                    cancelar_entrevista(evento["id"])
                    mensagem = "Entrevista cancelada e participantes notificados."
                    if PLANILHA_ID:
                        try:
                            atualizar_status_candidato(
                                PLANILHA_ID, nome, "Entrevista cancelada"
                            )
                            mensagem += " Status atualizado na planilha."
                        except Exception as erro_planilha:
                            mensagem += f" Porém, a planilha não foi atualizada: {erro_planilha}"
                    else:
                        mensagem += " A planilha não está configurada para atualizar o status."
                    st.session_state.mensagem_agenda = mensagem
                    st.rerun()
            except Exception as erro:
                st.error(f"Não foi possível cancelar: {erro}")

with aba_candidatos:
    st.markdown("### Gerenciamento de candidatos")
    with st.form("filtros_candidatos"):
        f1, f2, f3 = st.columns(3)
        busca_candidato = f1.text_input("Nome ou e-mail")
        filtro_vaga = f2.text_input("Vaga")
        filtro_etapa = f3.selectbox("Etapa", [""] + ETAPAS_PIPELINE, format_func=lambda x: x or "Todas")
        pesquisar = st.form_submit_button("Pesquisar", type="primary")
    if pesquisar or "lista_candidatos" not in st.session_state:
        try:
            st.session_state.lista_candidatos = listar_candidatos(
                busca_candidato, filtro_vaga, filtro_etapa
            )
        except Exception as erro:
            st.error(f"Não foi possível consultar candidatos: {erro}")
            st.session_state.lista_candidatos = []

    lista_candidatos = st.session_state.get("lista_candidatos", [])
    if lista_candidatos:
        candidato_idx = st.selectbox(
            "Selecionar candidato", range(len(lista_candidatos)),
            format_func=lambda i: f'{lista_candidatos[i].get("nome", "Sem nome")} · {lista_candidatos[i].get("vaga") or "Sem vaga"} · {lista_candidatos[i].get("etapa") or "Inscrito"}',
        )
        candidato_gestao = lista_candidatos[candidato_idx]
        with st.container(border=True):
            st.markdown(f'#### {candidato_gestao.get("nome") or "Candidato"}')
            c1, c2, c3 = st.columns(3)
            c1.metric("Etapa", candidato_gestao.get("etapa") or "Inscrito")
            c2.markdown(f'**E-mail**  \n{candidato_gestao.get("email") or "Não informado"}')
            c3.markdown(f'**Responsável**  \n{candidato_gestao.get("responsavel") or "Não definido"}')

        st.markdown("#### Atualizar pipeline")
        with st.form("mover_candidato_form"):
            m1, m2 = st.columns(2)
            nova_etapa = m1.selectbox("Nova etapa", ETAPAS_PIPELINE)
            responsavel = m2.text_input("Responsável", value=candidato_gestao.get("responsavel") or "")
            observacao = st.text_area("Observação da movimentação")
            mover = st.form_submit_button("Atualizar etapa", type="primary")
        if mover:
            try:
                mover_candidato(candidato_gestao, nova_etapa, responsavel, observacao)
                st.success("Etapa atualizada e movimentação registrada.")
                st.session_state.pop("lista_candidatos", None)
                st.rerun()
            except Exception as erro:
                st.error(f"Não foi possível atualizar: {erro}")

        with st.expander("Histórico do candidato"):
            try:
                historico = listar_movimentacoes(candidato_gestao.get("id"))
                if historico:
                    for item in historico:
                        st.markdown(
                            f'**{item.get("etapa_anterior") or "—"} → {item.get("etapa_nova")}**  \n'
                            f'{item.get("responsavel") or "Sem responsável"} · {item.get("observacao") or "Sem observação"}'
                        )
                        st.divider()
                else:
                    st.caption("Nenhuma movimentação registrada.")
            except Exception as erro:
                st.warning(f"Histórico indisponível: {erro}")

        with st.expander("Enviar e-mail ao candidato"):
            modelos = {
                "Confirmação de entrevista": "Olá, {nome}. Confirmamos sua entrevista para o processo seletivo.",
                "Lembrete de entrevista": "Olá, {nome}. Este é um lembrete sobre sua entrevista agendada.",
                "Atualização do processo": "Olá, {nome}. Temos uma atualização sobre seu processo seletivo.",
                "Personalizado": "",
            }
            modelo = st.selectbox("Modelo", list(modelos))
            assunto = st.text_input("Assunto", value=modelo)
            corpo_padrao = modelos[modelo].format(nome=candidato_gestao.get("nome") or "candidato")
            corpo_email = st.text_area("Mensagem", value=corpo_padrao, height=150)
            aprovar_email = st.checkbox("Revisei e aprovo o envio desta mensagem")
            if st.button("Enviar e-mail", type="primary", disabled=not aprovar_email):
                try:
                    enviar_email_recrutamento(candidato_gestao.get("email"), assunto, corpo_email)
                    registrar_comunicacao({
                        "candidato_id": candidato_gestao.get("id"),
                        "destinatario": candidato_gestao.get("email"),
                        "assunto": assunto, "corpo": corpo_email, "status": "Enviado",
                    })
                    st.success("E-mail enviado e registrado no histórico.")
                except Exception as erro:
                    st.error(f"Não foi possível enviar: {erro}")
    else:
        st.info("Nenhum candidato encontrado.")

with aba_pipeline:
    st.markdown("### Pipeline de recrutamento")
    try:
        candidatos_pipeline = listar_candidatos()
        colunas_pipeline = st.columns(len(ETAPAS_PIPELINE))
        for coluna, etapa in zip(colunas_pipeline, ETAPAS_PIPELINE):
            with coluna:
                itens = [c for c in candidatos_pipeline if (c.get("etapa") or "Inscrito") == etapa]
                st.markdown(f"#### {etapa}")
                st.caption(f"{len(itens)} candidato(s)")
                for item in itens:
                    with st.container(border=True):
                        st.markdown(f'**{item.get("nome") or "Sem nome"}**')
                        st.caption(item.get("vaga") or "Sem vaga")
                        if item.get("responsavel"):
                            st.caption(f'Resp.: {item.get("responsavel")}')
    except Exception as erro:
        st.error(f"Não foi possível carregar o pipeline: {erro}")

with aba_assistente:
    st.markdown("### Solicitação em linguagem natural")
    st.caption('Exemplo: “Reagende a entrevista da Ana para quinta-feira às 15h e atualize o cadastro.”')
    st.markdown("Descreva a ação desejada. O assistente interpreta o pedido e executa as alterações nas integrações conectadas.")

    arquivo_curriculo = st.file_uploader(
        "Currículo em PDF ou DOCX",
        type=["pdf", "docx"],
        key="upload_curriculo_assistente",
        help="Após o upload, os dados serão extraídos e salvos automaticamente.",
    )
    if arquivo_curriculo:
        hash_atual = hashlib.sha256(arquivo_curriculo.getvalue()).hexdigest()
        if hash_atual != st.session_state.get("curriculo_hash"):
            try:
                with st.spinner("Lendo e estruturando o currículo..."):
                    processar_upload_curriculo(arquivo_curriculo)
                st.success("Dados do currículo extraídos e salvos com sucesso.")
            except Exception as erro:
                st.error(f"Não foi possível processar o currículo: {erro}")

    with st.form("solicitacao_recrutamento"):
        prompt_usuario = st.text_area("Instruções", key="prompt_input", height=150, placeholder="Ex.: Agende uma entrevista com Ana na quinta-feira às 15h para a vaga de Analista Financeiro.")
        submitted = st.form_submit_button("Processar solicitação", type="primary", use_container_width=True)
    if submitted:
        if not prompt_usuario.strip() and "curriculo_revisao" not in st.session_state:
            st.session_state.pop("resultado_processamento", None)
            st.warning("Escreva uma instrução ou envie um currículo antes de continuar.")
        else:
            with st.spinner("Processando a solicitação..."):
                mensagem_completa = prompt_usuario.strip() or (
                    "Analise os dados do currículo anexado e apresente as informações relevantes."
                )
                if "curriculo_revisao" in st.session_state:
                    dados_curriculo = st.session_state.curriculo_revisao
                    contexto_curriculo = {
                        chave: valor for chave, valor in dados_curriculo.items()
                        if chave != "texto_extraido"
                    }
                    contexto_curriculo["texto_extraido"] = dados_curriculo.get(
                        "texto_extraido", ""
                    )[:12000]
                    mensagem_completa += (
                        "\n\nDados extraídos do currículo anexado:\n"
                        + json.dumps(contexto_curriculo, ensure_ascii=False)
                    )
                st.session_state.resultado_processamento = executar_agente_rh(
                    mensagem_completa
                )
    if "resultado_processamento" in st.session_state:
        st.markdown("### Resultado da solicitação")
        for tipo, conteudo in st.session_state.resultado_processamento:
            if tipo == "calendar":
                st.success(f"**Google Calendar e Meet**  \n{conteudo}")
            elif tipo == "sheets":
                st.success(f"**Google Sheets**  \n{conteudo}")
            elif tipo == "texto":
                st.info(conteudo)
            elif tipo == "erro":
                st.error(conteudo)

with aba_resumo:
    st.markdown("### Resumo do candidato")
    st.caption("Recupere os dados revisados do candidato e gere uma síntese baseada somente nessas evidências.")
    if not supabase_configurado():
        st.info("Supabase ainda não configurado. Você pode analisar o currículo processado nesta sessão.")

    col_atualizar, _ = st.columns([1, 3])
    if col_atualizar.button("Atualizar candidatos"):
        try:
            st.session_state.candidatos_supabase = listar_candidatos_supabase()
        except Exception as erro:
            st.error(f"Não foi possível consultar o Supabase: {erro}")

    candidatos = list(st.session_state.get("candidatos_supabase", []))
    if "curriculo_revisao" in st.session_state:
        candidatos.insert(0, {**st.session_state.curriculo_revisao, "_origem": "Sessão atual"})

    for item in candidatos:
        texto_item = item.get("texto_extraido") or ""
        linhas_item = [linha.strip() for linha in texto_item.splitlines() if linha.strip()]
        if (not item.get("nome") or item.get("nome") == "Não informado") and linhas_item:
            item["nome"] = next(
                (linha for linha in linhas_item[:8]
                 if 2 <= len(linha.split()) <= 6 and len(linha) <= 80),
                "Candidato sem nome",
            )
        if not item.get("email") or item.get("email") == "Não informado":
            email_item = re.search(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", texto_item)
            if email_item:
                item["email"] = email_item.group(0)

    if candidatos:
        indices = range(len(candidatos))
        indice = st.selectbox(
            "Candidato",
            indices,
            format_func=lambda i: f'{candidatos[i].get("nome", "Sem nome")} · {candidatos[i].get("vaga", "Vaga não informada")}',
        )
        candidato = candidatos[indice]
        pergunta_rag = st.text_input(
            "Foco da análise (opcional)",
            placeholder="Ex.: aderência à vaga de Analista de Dados",
        )
        identificador_candidato = str(
            candidato.get("id") or candidato.get("arquivo_path") or candidato.get("nome")
        )
        botao_resumo, botao_detalhes, _ = st.columns([1, 1.15, 2])
        if botao_resumo.button("Gerar resumo com RAG", type="primary"):
            try:
                with st.spinner("Recuperando evidências e gerando resumo..."):
                    st.session_state.resumo_rag = gerar_resumo_rag(
                        candidato, pergunta_rag
                    )
                    st.session_state.resumo_rag_candidato = identificador_candidato
                    st.session_state.detalhes_candidato_id = identificador_candidato
            except Exception as erro:
                st.error(f"Não foi possível gerar o resumo: {erro}")
        resumo_atual = (
            st.session_state.get("resumo_rag", "")
            if st.session_state.get("resumo_rag_candidato") == identificador_candidato
            else ""
        )
        if botao_detalhes.button("Ver detalhes do currículo"):
            st.session_state.detalhes_candidato_id = identificador_candidato
        if resumo_atual:
            st.success("Resumo gerado com sucesso.")
        if st.session_state.get("detalhes_candidato_id") == identificador_candidato:
            st.markdown("---")
            exibir_detalhes_curriculo(candidato, resumo_atual)
    else:
        st.warning("Envie e processe um currículo para gerar o primeiro resumo.")

with aba_dashboard:
    st.markdown("### Dashboard de recrutamento")
    st.caption("Acompanhe o volume de candidatos e a conversão entre as etapas do processo.")
    try:
        indicadores = dados_dashboard()
        etapas_dashboard = indicadores["etapas"]
        em_entrevista = etapas_dashboard.get("Entrevista RH", 0) + etapas_dashboard.get("Entrevista Técnica", 0)
        d1, d2, d3, d4 = st.columns(4)
        d1.metric("Total de candidatos", indicadores["total"])
        d2.metric("Em entrevistas", em_entrevista)
        d3.metric("Contratados", etapas_dashboard.get("Contratado", 0))
        d4.metric("Movimentações", indicadores["movimentacoes"])
        st.markdown("#### Candidatos por etapa")
        st.bar_chart(etapas_dashboard, horizontal=True)
        if indicadores["total"]:
            conversao = etapas_dashboard.get("Contratado", 0) / indicadores["total"] * 100
            st.metric("Conversão geral em contratação", f"{conversao:.1f}%")
        st.caption("Use os filtros da aba Candidatos para consultar por nome, vaga ou etapa.")
    except Exception as erro:
        st.error(f"Não foi possível carregar o dashboard: {erro}")
