begin;
create table if not exists public.perfis_recrutadores (
    id uuid primary key references auth.users(id) on delete cascade,
    nome text not null default '',
    criado_em timestamptz not null default now()
);
alter table public.perfis_recrutadores enable row level security;
revoke all on public.perfis_recrutadores from anon, authenticated;
grant select on public.perfis_recrutadores to authenticated;
drop policy if exists ler_proprio_perfil on public.perfis_recrutadores;
create policy ler_proprio_perfil on public.perfis_recrutadores
for select to authenticated using ((select auth.uid()) = id);

create or replace function public.criar_perfil_recrutador()
returns trigger language plpgsql security definer set search_path = ''
as $$
begin
    insert into public.perfis_recrutadores (id, nome)
    values (new.id, left(coalesce(new.raw_user_meta_data ->> 'nome', ''), 120))
    on conflict (id) do nothing;
    return new;
end;
$$;
drop trigger if exists criar_perfil_recrutador on auth.users;
create trigger criar_perfil_recrutador after insert on auth.users
for each row execute function public.criar_perfil_recrutador();
revoke execute on function public.criar_perfil_recrutador() from public, anon, authenticated;

insert into public.perfis_recrutadores (id, nome)
select id, left(coalesce(raw_user_meta_data ->> 'nome', ''), 120) from auth.users
on conflict (id) do nothing;
commit;
