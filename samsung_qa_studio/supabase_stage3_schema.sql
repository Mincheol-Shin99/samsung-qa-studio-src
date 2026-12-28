-- ============================================================================
-- Samsung QA Studio - Stage 3 Team Sync, Shared Triage & Remote Config Schema
-- 실행 위치: Supabase Dashboard -> SQL Editor -> New Query -> 붙여넣기 후 [Run] 클릭
-- ============================================================================

-- 활성 사용자 여부 확인 헬퍼 (승인된 active 팀원만 팀 데이터 접근 가능)
create or replace function public.ssq_is_active_member()
returns boolean
language sql
security definer
set search_path = public
stable
as $$
    select exists (
        select 1
        from public.ssq_profiles
        where id = auth.uid()
          and status = 'active'
    );
$$;

-- 1. 팀 전체 검증 실행 기록 & 요약 통계 테이블
create table if not exists public.ssq_team_runs (
    id uuid primary key default gen_random_uuid(),
    user_id uuid references auth.users(id) on delete set null,
    runner_name text not null default '',
    runner_email text not null default '',
    urls jsonb not null default '[]'::jsonb,
    url_count int not null default 0,
    countries jsonb not null default '[]'::jsonb,
    device text not null default 'desktop',
    mode text not null default 'auto',
    stopped boolean not null default false,
    summary jsonb not null default '{"critical":0,"high":0,"medium":0,"low":0,"total":0}'::jsonb,
    top_defects jsonb not null default '[]'::jsonb,
    created_at timestamptz not null default now()
);

-- 2. 팀 실시간 공유 오탐 제외(정상 디자인 무시) 규칙 테이블
create table if not exists public.ssq_team_ignore_rules (
    rule_sig text primary key,
    exact_sig text not null default '',
    jira_title text not null default '',
    detail_kr text not null default '',
    section_title text not null default '',
    page_url text not null default '',
    img_src text not null default '',
    created_by text not null default '',
    created_by_id uuid references auth.users(id) on delete set null,
    created_at timestamptz not null default now()
);

-- 3. 팀 실시간 공유 Jira 티켓 등록 완료 도장 테이블 (팀원 간 중복 티켓 방지)
create table if not exists public.ssq_team_jira_links (
    exact_sig text primary key,
    ticket_key text not null,
    ticket_url text not null default '',
    jira_title text not null default '',
    created_by text not null default '',
    created_by_id uuid references auth.users(id) on delete set null,
    created_at timestamptz not null default now()
);

-- 4. 원격 설정 배포 테이블 (팀 공지사항, 원격 검증 시나리오 Hot-Config, 웹훅 알림)
create table if not exists public.ssq_remote_config (
    id int primary key default 1 check (id = 1),
    team_notice text not null default '',
    scenarios jsonb,
    webhook_url text not null default '',
    updated_by text not null default '',
    updated_at timestamptz not null default now()
);

insert into public.ssq_remote_config (id, team_notice, scenarios, webhook_url)
values (1, '', null, '')
on conflict (id) do nothing;

-- RLS 활성화
alter table public.ssq_team_runs enable row level security;
alter table public.ssq_team_ignore_rules enable row level security;
alter table public.ssq_team_jira_links enable row level security;
alter table public.ssq_remote_config enable row level security;

-- RLS 정책: ssq_team_runs
drop policy if exists "Active members read team runs" on public.ssq_team_runs;
create policy "Active members read team runs"
    on public.ssq_team_runs for select to authenticated
    using (public.ssq_is_active_member());

drop policy if exists "Active members insert team runs" on public.ssq_team_runs;
create policy "Active members insert team runs"
    on public.ssq_team_runs for insert to authenticated
    with check (public.ssq_is_active_member());

drop policy if exists "Admins delete team runs" on public.ssq_team_runs;
create policy "Admins delete team runs"
    on public.ssq_team_runs for delete to authenticated
    using (public.ssq_is_active_admin() or auth.uid() = user_id);

-- RLS 정책: ssq_team_ignore_rules
drop policy if exists "Active members read ignore rules" on public.ssq_team_ignore_rules;
create policy "Active members read ignore rules"
    on public.ssq_team_ignore_rules for select to authenticated
    using (public.ssq_is_active_member());

drop policy if exists "Active members upsert ignore rules" on public.ssq_team_ignore_rules;
create policy "Active members upsert ignore rules"
    on public.ssq_team_ignore_rules for insert to authenticated
    with check (public.ssq_is_active_member());

drop policy if exists "Active members delete ignore rules" on public.ssq_team_ignore_rules;
create policy "Active members delete ignore rules"
    on public.ssq_team_ignore_rules for delete to authenticated
    using (public.ssq_is_active_member());

-- RLS 정책: ssq_team_jira_links
drop policy if exists "Active members read jira links" on public.ssq_team_jira_links;
create policy "Active members read jira links"
    on public.ssq_team_jira_links for select to authenticated
    using (public.ssq_is_active_member());

drop policy if exists "Active members insert jira links" on public.ssq_team_jira_links;
create policy "Active members insert jira links"
    on public.ssq_team_jira_links for insert to authenticated
    with check (public.ssq_is_active_member());

drop policy if exists "Active members update jira links" on public.ssq_team_jira_links;
create policy "Active members update jira links"
    on public.ssq_team_jira_links for update to authenticated
    using (public.ssq_is_active_member());

drop policy if exists "Active members delete jira links" on public.ssq_team_jira_links;
create policy "Active members delete jira links"
    on public.ssq_team_jira_links for delete to authenticated
    using (public.ssq_is_active_member());

-- RLS 정책: ssq_remote_config (모든 활성 팀원 읽기 가능, 관리자만 수정 가능)
drop policy if exists "Active members read remote config" on public.ssq_remote_config;
create policy "Active members read remote config"
    on public.ssq_remote_config for select to authenticated
    using (public.ssq_is_active_member());

drop policy if exists "Admins update remote config" on public.ssq_remote_config;
create policy "Admins update remote config"
    on public.ssq_remote_config for update to authenticated
    using (public.ssq_is_active_admin())
    with check (public.ssq_is_active_admin());

-- PostgREST 역할 테이블 접근 권한 부여 (실제 행 단위 제어는 위 RLS 정책이 엄격히 검증)
grant usage on schema public to anon, authenticated;
grant select on public.ssq_settings, public.ssq_profiles to authenticated;
grant select, insert, delete on public.ssq_team_runs to authenticated;
grant select, insert, update, delete on public.ssq_team_ignore_rules, public.ssq_team_jira_links to authenticated;
grant select, insert, update on public.ssq_remote_config to authenticated;
grant execute on all functions in schema public to authenticated;
