"""Persistência das operações de recrutamento no Supabase REST."""

import os
from urllib.parse import quote

import requests

from resume_tools import _cabecalhos_supabase, _chave_supabase, _validar_resposta


ETAPAS_PIPELINE = [
    "Inscrito", "Triagem", "Entrevista RH", "Entrevista Técnica",
    "Proposta", "Contratado", "Reprovado",
]


def _config():
    url, chave = os.getenv("SUPABASE_URL", "").rstrip("/"), _chave_supabase()
    if not url or not chave:
        raise ValueError("Configure SUPABASE_URL e SUPABASE_SECRET_KEY.")
    return url, chave, os.getenv("SUPABASE_TABLE", "candidatos_curriculos")


def _rest(method, tabela, *, params=None, dados=None, prefer="return=representation"):
    url, chave, _ = _config()
    headers = {**_cabecalhos_supabase(chave), "Content-Type": "application/json"}
    if prefer:
        headers["Prefer"] = prefer
    resposta = requests.request(
        method, f"{url}/rest/v1/{quote(tabela)}", headers=headers,
        params=params, json=dados, timeout=30,
    )
    _validar_resposta(resposta, f"{method} em {tabela}")
    return resposta.json() if resposta.content else []


def listar_candidatos(busca="", vaga="", etapa=""):
    _, _, tabela = _config()
    candidatos = _rest("GET", tabela, params={"select": "*", "order": "created_at.desc"})
    termo = busca.casefold().strip()
    return [c for c in candidatos if
            (not termo or termo in str(c.get("nome", "")).casefold() or termo in str(c.get("email", "")).casefold())
            and (not vaga or vaga.casefold() in str(c.get("vaga", "")).casefold())
            and (not etapa or c.get("etapa") == etapa)]


def atualizar_candidato(candidato_id, dados):
    _, _, tabela = _config()
    return _rest("PATCH", tabela, params={"id": f"eq.{candidato_id}"}, dados=dados)


def mover_candidato(candidato, nova_etapa, responsavel="", observacao=""):
    etapa_anterior = candidato.get("etapa") or "Inscrito"
    atualizar_candidato(candidato["id"], {"etapa": nova_etapa, "responsavel": responsavel})
    return _rest("POST", "movimentacoes_pipeline", dados={
        "candidato_id": candidato["id"], "etapa_anterior": etapa_anterior,
        "etapa_nova": nova_etapa, "responsavel": responsavel,
        "observacao": observacao,
    })


def listar_movimentacoes(candidato_id=None):
    params = {"select": "*", "order": "created_at.desc"}
    if candidato_id:
        params["candidato_id"] = f"eq.{candidato_id}"
    return _rest("GET", "movimentacoes_pipeline", params=params)


def salvar_feedback(dados):
    return _rest("POST", "feedbacks_entrevista", dados=dados)


def listar_feedbacks(candidato_id):
    return _rest("GET", "feedbacks_entrevista", params={
        "select": "*", "candidato_id": f"eq.{candidato_id}", "order": "created_at.desc"
    })


def registrar_comunicacao(dados):
    return _rest("POST", "comunicacoes", dados=dados)


def dados_dashboard():
    candidatos = listar_candidatos()
    movimentos = listar_movimentacoes()
    etapas = {etapa: 0 for etapa in ETAPAS_PIPELINE}
    for candidato in candidatos:
        etapas[candidato.get("etapa") or "Inscrito"] = etapas.get(candidato.get("etapa") or "Inscrito", 0) + 1
    return {"total": len(candidatos), "etapas": etapas, "movimentacoes": len(movimentos)}
