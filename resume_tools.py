"""Extração de currículos e persistência opcional no Supabase."""

import os
import re
import uuid
from datetime import datetime
from io import BytesIO
from pathlib import Path
from urllib.parse import quote

import requests


EXTENSOES_PERMITIDAS = {".pdf", ".docx"}


def _chave_supabase():
    """Obtém somente uma chave apropriada para operações privadas no servidor."""
    return os.getenv("SUPABASE_SECRET_KEY") or os.getenv("SUPABASE_KEY")


def _cabecalhos_supabase(chave):
    """Monta cabeçalhos para chaves modernas sb_* ou JWTs legados."""
    cabecalhos = {"apikey": chave}
    if not chave.startswith("sb_"):
        cabecalhos["Authorization"] = f"Bearer {chave}"
    return cabecalhos


def _validar_resposta(resposta, operacao):
    if resposta.ok:
        return
    try:
        detalhe = resposta.json()
    except ValueError:
        detalhe = resposta.text[:500]
    raise ValueError(
        f"Supabase recusou a operação '{operacao}' "
        f"(HTTP {resposta.status_code}): {detalhe}"
    )


def extrair_texto_curriculo(nome_arquivo, conteudo):
    """Extrai texto de um currículo PDF ou DOCX."""
    extensao = Path(nome_arquivo).suffix.lower()
    if extensao not in EXTENSOES_PERMITIDAS:
        raise ValueError("Envie um arquivo PDF ou DOCX.")
    if extensao == ".pdf":
        from pypdf import PdfReader

        leitor = PdfReader(BytesIO(conteudo))
        texto = "\n".join((pagina.extract_text() or "") for pagina in leitor.pages)
    else:
        from docx import Document

        documento = Document(BytesIO(conteudo))
        texto = "\n".join(paragrafo.text for paragrafo in documento.paragraphs)
    texto = re.sub(r"[ \t]+", " ", texto)
    texto = re.sub(r"\n{3,}", "\n\n", texto).strip()
    if len(texto) < 40:
        raise ValueError("Não foi possível extrair texto suficiente do currículo.")
    return texto


def supabase_configurado():
    return bool(os.getenv("SUPABASE_URL") and _chave_supabase())


def salvar_curriculo_supabase(nome_arquivo, conteudo, dados):
    """Salva o arquivo no Storage e os dados revisados na tabela configurada."""
    if not supabase_configurado():
        raise ValueError(
            "Configure SUPABASE_URL e SUPABASE_SECRET_KEY no arquivo .env."
        )
    url = os.environ["SUPABASE_URL"].rstrip("/")
    chave = _chave_supabase()
    bucket = os.getenv("SUPABASE_BUCKET", "curriculos")
    tabela = os.getenv("SUPABASE_TABLE", "candidatos_curriculos")
    extensao = Path(nome_arquivo).suffix.lower()
    caminho = f"{uuid.uuid4()}{extensao}"
    tipo = "application/pdf" if extensao == ".pdf" else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    cabecalhos = _cabecalhos_supabase(chave)
    resposta_arquivo = requests.post(
        f"{url}/storage/v1/object/{quote(bucket)}/{quote(caminho)}",
        headers={**cabecalhos, "Content-Type": tipo, "x-upsert": "false"},
        data=conteudo,
        timeout=60,
    )
    _validar_resposta(resposta_arquivo, "upload do arquivo")
    registro = {
        "nome": dados.get("nome"),
        "email": dados.get("email"),
        "telefone": dados.get("telefone"),
        "vaga": dados.get("vaga"),
        "experiencias": dados.get("experiencias"),
        "habilidades": dados.get("habilidades"),
        "formacao": dados.get("formacao"),
        "resumo": dados.get("resumo"),
        "texto_extraido": dados.get("texto_extraido"),
        "arquivo_path": caminho,
        "updated_at": datetime.now().astimezone().isoformat(),
    }
    email = str(registro.get("email") or "").strip()
    candidato_existente = []
    if email and email.casefold() != "não informado":
        consulta = requests.get(
            f"{url}/rest/v1/{quote(tabela)}",
            headers=cabecalhos,
            params={"select": "id", "email": f"ilike.{email}", "limit": "1"},
            timeout=30,
        )
        _validar_resposta(consulta, "consulta de candidato existente")
        candidato_existente = consulta.json() or []

    metodo = requests.patch if candidato_existente else requests.post
    parametros = {"id": f"eq.{candidato_existente[0]['id']}"} if candidato_existente else None
    resposta = metodo(
        f"{url}/rest/v1/{quote(tabela)}",
        headers={**cabecalhos, "Content-Type": "application/json", "Prefer": "return=representation"},
        params=parametros,
        json=registro,
        timeout=30,
    )
    _validar_resposta(resposta, "inserção dos dados do candidato")
    dados_resposta = resposta.json()
    return dados_resposta[0] if dados_resposta else registro


def listar_candidatos_supabase():
    """Retorna candidatos já persistidos para a tela de resumo."""
    if not supabase_configurado():
        return []
    url = os.environ["SUPABASE_URL"].rstrip("/")
    chave = _chave_supabase()
    tabela = os.getenv("SUPABASE_TABLE", "candidatos_curriculos")
    resposta = requests.get(
        f"{url}/rest/v1/{quote(tabela)}",
        headers=_cabecalhos_supabase(chave),
        params={"select": "*", "order": "created_at.desc", "limit": "100"},
        timeout=30,
    )
    _validar_resposta(resposta, "consulta de candidatos")
    return resposta.json() or []
