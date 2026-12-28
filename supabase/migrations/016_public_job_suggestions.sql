-- Let visitors suggest a job without an account. Nothing is published until an
-- administrator approves it. Visitors can add a suggestion but never read one.

alter table public.employer_submissions
    alter column submitted_by drop not null;

alter table public.employer_submissions
    add constraint employer_submissions_size check (
        length(title) between 3 and 200
        and length(company) between 2 and 200
        and length(source_url) <= 500
        and source_url ~* '^https?://[^[:space:]]+$'
        and length(coalesce(location, '')) <= 200
        and length(coalesce(description, '')) <= 10000
    ) not valid;

revoke all on public.employer_submissions from anon;
grant insert (title, company, source_url, location, description)
    on public.employer_submissions to anon;

create policy "visitors suggest jobs"
    on public.employer_submissions for insert to anon
    with check (status = 'pending' and submitted_by is null);

-- Visitors cannot call is_admin(), so this rule must not run for them.
alter policy "admins manage employer submissions"
    on public.employer_submissions to authenticated;

-- Stops a script from filling the review queue or the free database.
create or replace function public.limit_job_suggestions()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
    if new.status = 'pending' and (
        select count(*) from public.employer_submissions
        where status = 'pending'
    ) >= 200 then
        raise exception 'Too many suggestions. Please try again later.';
    end if;
    if (
        select count(*) from public.employer_submissions
        where created_at > now() - interval '1 hour'
    ) >= 20 then
        raise exception 'Too many suggestions. Please try again later.';
    end if;
    return new;
end;
$$;

revoke all on function public.limit_job_suggestions() from public, anon, authenticated;

create trigger limit_job_suggestions
    before insert on public.employer_submissions
    for each row execute function public.limit_job_suggestions();

-- The daily run reads approved suggestions.
grant select on public.employer_submissions to service_role;
