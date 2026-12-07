-- Execute no SQL Editor do Supabase antes de salvar o primeiro currículo.
create table if not exists public.candidatos_curriculos (
    id uuid primary key default gen_random_uuid(),
    nome text,
    email text,
    telefone text,
    vaga text,
    experiencias text,
    habilidades text,
    formacao text,
    resumo text,
    texto_extraido text,
    arquivo_path text,
    etapa text not null default 'Inscrito',
    responsavel text,
    updated_at timestamptz not null default now(),
    created_at timestamptz not null default now()
);

alter table public.candidatos_curriculos add column if not exists etapa text not null default 'Inscrito';
alter table public.candidatos_curriculos add column if not exists responsavel text;
alter table public.candidatos_curriculos add column if not exists updated_at timestamptz not null default now();

create table if not exists public.movimentacoes_pipeline (
    id uuid primary key default gen_random_uuid(), candidato_id uuid references public.candidatos_curriculos(id) on delete cascade,
    etapa_anterior text, etapa_nova text not null, responsavel text, observacao text,
    created_at timestamptz not null default now()
);

create table if not exists public.feedbacks_entrevista (
    id uuid primary key default gen_random_uuid(), candidato_id uuid references public.candidatos_curriculos(id) on delete cascade,
    recrutador text, competencia_tecnica integer, comunicacao integer, aderencia_cultural integer,
    comentarios text, proximos_passos text, recomendacao text,
    created_at timestamptz not null default now()
);

create table if not exists public.comunicacoes (
    id uuid primary key default gen_random_uuid(), candidato_id uuid references public.candidatos_curriculos(id) on delete set null,
    destinatario text not null, assunto text not null, corpo text, status text not null default 'Enviado',
    created_at timestamptz not null default now()
);

-- Consolida candidatos repetidos pelo e-mail, preservando o cadastro mais recente.
-- Os históricos existentes são transferidos antes da remoção das cópias.
do $$
declare duplicado record;
begin
    for duplicado in
        with ordenados as (
            select id,
                   first_value(id) over (
                       partition by lower(trim(email))
                       order by updated_at desc nulls last, created_at desc, id
                   ) as id_preservado,
                   row_number() over (
                       partition by lower(trim(email))
                       order by updated_at desc nulls last, created_at desc, id
                   ) as posicao
            from public.candidatos_curriculos
            where email is not null
              and trim(email) <> ''
              and lower(trim(email)) <> lower('Não informado')
        )
        select id, id_preservado from ordenados where posicao > 1
    loop
        update public.movimentacoes_pipeline
           set candidato_id = duplicado.id_preservado
         where candidato_id = duplicado.id;
        update public.feedbacks_entrevista
           set candidato_id = duplicado.id_preservado
         where candidato_id = duplicado.id;
        update public.comunicacoes
           set candidato_id = duplicado.id_preservado
         where candidato_id = duplicado.id;
        delete from public.candidatos_curriculos where id = duplicado.id;
    end loop;
end $$;

create unique index if not exists candidatos_curriculos_email_unique
on public.candidatos_curriculos (lower(trim(email)))
where email is not null and trim(email) <> '' and lower(trim(email)) <> lower('Não informado');

grant usage on schema public to service_role;
grant select, insert, update on table public.candidatos_curriculos to service_role;
grant select, insert, update on table public.movimentacoes_pipeline to service_role;
grant select, insert, update on table public.feedbacks_entrevista to service_role;
grant select, insert, update on table public.comunicacoes to service_role;

insert into storage.buckets (id, name, public)
values ('curriculos', 'curriculos', false)
on conflict (id) do nothing;

-- A aplicação deve usar uma chave de servidor protegida no .env.
-- Nunca exponha essa chave em código enviado ao navegador ou no repositório.
