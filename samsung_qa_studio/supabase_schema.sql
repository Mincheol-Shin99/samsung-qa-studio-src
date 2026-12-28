-- ============================================================================
-- Samsung QA Studio - Supabase Auth & User Management Schema
-- 실행 위치: Supabase Dashboard -> SQL Editor -> New Query -> 붙여넣기 후 [Run] 클릭
-- ============================================================================

-- 1. 가입 정책 설정 테이블 (단일 행 유지)
create table if not exists public.ssq_settings (
    id int primary key default 1 check (id = 1),
    approval_mode text not null default 'manual' check (approval_mode in ('manual', 'invite_code')),
    invite_code text not null default '',
    updated_at timestamptz not null default now()
);

insert into public.ssq_settings (id, approval_mode, invite_code)
values (1, 'manual', '')
on conflict (id) do nothing;

-- 2. 사용자 프로필 및 승인/권한 테이블
create table if not exists public.ssq_profiles (
    id uuid primary key references auth.users(id) on delete cascade,
    email text not null,
    name text not null default '',
    department text not null default '',
    role text not null default 'member' check (role in ('super_admin', 'admin', 'member')),
    status text not null default 'pending' check (status in ('pending', 'active', 'blocked', 'rejected')),
    created_at timestamptz not null default now(),
    last_login_at timestamptz
);

alter table public.ssq_settings enable row level security;
alter table public.ssq_profiles enable row level security;

-- 3. 관리자 여부 확인 헬퍼 함수 (RLS 무한 재귀 방지용 SECURITY DEFINER)
create or replace function public.ssq_is_active_admin()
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
          and role in ('super_admin', 'admin')
    );
$$;

create or replace function public.ssq_is_super_admin()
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
          and role = 'super_admin'
    );
$$;

-- 4. 회원가입 시 자동으로 ssq_profiles 행을 생성하는 트리거
--    * 최초 1번째 가입자는 자동으로 최고 관리자(super_admin) + 즉시 승인(active) 처리!
--    * 2번째 가입자부터는 기본 '승인 대기(pending)' 상태로 등록 (초대코드 모드일 때만 코드 일치 시 자동 승인)
create or replace function public.ssq_handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
declare
    v_count int;
    v_mode text;
    v_code text;
    v_submitted_code text;
    v_name text;
    v_dept text;
    v_role text := 'member';
    v_status text := 'pending';
begin
    select count(*) into v_count from public.ssq_profiles;
    v_name := coalesce(new.raw_user_meta_data->>'name', split_part(new.email, '@', 1));
    v_dept := coalesce(new.raw_user_meta_data->>'department', '');
    v_submitted_code := coalesce(new.raw_user_meta_data->>'invite_code', '');

    if v_count = 0 then
        v_role := 'super_admin';
        v_status := 'active';
    else
        select approval_mode, invite_code
          into v_mode, v_code
          from public.ssq_settings
         where id = 1;

        if v_mode = 'invite_code' and length(trim(coalesce(v_code, ''))) > 0 and trim(v_submitted_code) = trim(v_code) then
            v_status := 'active';
        else
            v_status := 'pending';
        end if;
    end if;

    insert into public.ssq_profiles (id, email, name, department, role, status, created_at)
    values (new.id, coalesce(new.email, ''), v_name, v_dept, v_role, v_status, now())
    on conflict (id) do nothing;

    return new;
end;
$$;

drop trigger if exists on_ssq_auth_user_created on auth.users;
create trigger on_ssq_auth_user_created
    after insert on auth.users
    for each row execute function public.ssq_handle_new_user();

-- 5. RLS 보안 정책 (본인 정보 조회 + 활성 관리자만 전체 조회)
drop policy if exists "Users can read own profile" on public.ssq_profiles;
create policy "Users can read own profile"
    on public.ssq_profiles
    for select
    to authenticated
    using (auth.uid() = id or public.ssq_is_active_admin());

drop policy if exists "Admins can read settings" on public.ssq_settings;
create policy "Admins can read settings"
    on public.ssq_settings
    for select
    to authenticated
    using (public.ssq_is_active_admin());

-- 6. 안전한 서버단 RPC 함수들 (권한 위변조 원천 차단)

-- (1) 로그인 시 최근 접속 시각 기록 및 내 프로필 반환
create or replace function public.ssq_touch_login()
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
    v_prof public.ssq_profiles;
begin
    if auth.uid() is null then
        raise exception 'Not authenticated';
    end if;

    update public.ssq_profiles
       set last_login_at = now()
     where id = auth.uid()
    returning * into v_prof;

    if v_prof.id is null then
        return null;
    end if;

    return to_jsonb(v_prof);
end;
$$;

-- (2) 내 이름 / 부서 수정
create or replace function public.ssq_update_my_profile(p_name text, p_department text)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
    v_prof public.ssq_profiles;
begin
    if auth.uid() is null then
        raise exception 'Not authenticated';
    end if;

    update public.ssq_profiles
       set name = coalesce(nullif(trim(p_name), ''), name),
           department = coalesce(trim(p_department), department)
     where id = auth.uid()
    returning * into v_prof;

    return to_jsonb(v_prof);
end;
$$;

-- (3) 관리자 전용: 사용자 승인 / 거절 / 차단(잠금) 상태 변경
create or replace function public.ssq_admin_set_status(p_target_id uuid, p_status text)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
    v_target public.ssq_profiles;
    v_updated public.ssq_profiles;
begin
    if not public.ssq_is_active_admin() then
        raise exception '관리자 권한이 없습니다.';
    end if;

    if p_status not in ('pending', 'active', 'blocked', 'rejected') then
        raise exception '올바르지 않은 상태 값입니다.';
    end if;

    if p_target_id = auth.uid() and p_status <> 'active' then
        raise exception '본인 계정을 직접 잠그거나 거절할 수 없습니다.';
    end if;

    select * into v_target from public.ssq_profiles where id = p_target_id;
    if v_target.id is null then
        raise exception '대상 사용자를 찾을 수 없습니다.';
    end if;

    if v_target.role = 'super_admin' and not public.ssq_is_super_admin() then
        raise exception '최고 관리자 계정은 변경할 수 없습니다.';
    end if;

    update public.ssq_profiles
       set status = p_status
     where id = p_target_id
    returning * into v_updated;

    return to_jsonb(v_updated);
end;
$$;

-- (4) 최고 관리자 전용: 권한 등급 변경 (admin <-> member)
create or replace function public.ssq_admin_set_role(p_target_id uuid, p_role text)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
    v_updated public.ssq_profiles;
begin
    if not public.ssq_is_super_admin() then
        raise exception '최고 관리자만 권한 등급을 변경할 수 있습니다.';
    end if;

    if p_role not in ('admin', 'member') then
        raise exception '변경 가능한 권한은 admin 또는 member 입니다.';
    end if;

    if p_target_id = auth.uid() then
        raise exception '최고 관리자 본인의 권한은 해제할 수 없습니다.';
    end if;

    update public.ssq_profiles
       set role = p_role
     where id = p_target_id
    returning * into v_updated;

    if v_updated.id is null then
        raise exception '대상 사용자를 찾을 수 없습니다.';
    end if;

    return to_jsonb(v_updated);
end;
$$;

-- (5) 관리자 전용: 가입 방식(수동 승인 vs 초대 코드) 설정 변경
create or replace function public.ssq_admin_update_settings(p_mode text, p_invite_code text)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
    v_row public.ssq_settings;
begin
    if not public.ssq_is_active_admin() then
        raise exception '관리자 권한이 없습니다.';
    end if;

    if p_mode not in ('manual', 'invite_code') then
        raise exception '올바르지 않은 가입 모드입니다.';
    end if;

    update public.ssq_settings
       set approval_mode = p_mode,
           invite_code = coalesce(trim(p_invite_code), ''),
           updated_at = now()
     where id = 1
    returning * into v_row;

    return to_jsonb(v_row);
end;
$$;

-- 7. PostgREST 역할 권한 부여 (RLS 보안 정책 하에서 로그인된 사용자만 허용된 행 접근)
grant usage on schema public to anon, authenticated;
grant select on public.ssq_settings, public.ssq_profiles to authenticated;
grant execute on all functions in schema public to authenticated;
