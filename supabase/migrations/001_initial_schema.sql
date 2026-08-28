-- Apply in Supabase SQL editor. RLS policies should bind rows to auth.uid().
create table if not exists cases (id uuid primary key, owner_id uuid, customer_name text not null, status text not null default 'draft', created_at timestamptz default now());
create table if not exists documents (id uuid primary key, case_id uuid references cases(id) on delete cascade, name text not null, storage_path text, type text, extracted_text text, created_at timestamptz default now());
create table if not exists invoices (id uuid primary key, case_id uuid references cases(id) on delete cascade, number text, amount numeric(14,2), issue_date date, due_date date);
create table if not exists payments (id uuid primary key, case_id uuid references cases(id) on delete cascade, reference text, amount numeric(14,2), paid_date date);
create table if not exists credit_notes (id uuid primary key, case_id uuid references cases(id) on delete cascade, reference text, amount numeric(14,2));
create table if not exists contracts (id uuid primary key, case_id uuid references cases(id) on delete cascade, terms jsonb not null default '{}');
create table if not exists evidence (id uuid primary key, case_id uuid references cases(id) on delete cascade, document_id uuid references documents(id), page int, location text, value text, confidence numeric(4,3));
create table if not exists agent_runs (id uuid primary key, case_id uuid references cases(id) on delete cascade, agent text, status text, event jsonb, created_at timestamptz default now());
create table if not exists conflicts (id uuid primary key, case_id uuid references cases(id) on delete cascade, subject text, status text, description text);
create table if not exists verification_results (id uuid primary key, case_id uuid references cases(id) on delete cascade, status text, resolution text);
create table if not exists recovery_recommendations (id uuid primary key, case_id uuid references cases(id) on delete cascade, action text, rationale text, requires_human_approval boolean default true);
create table if not exists human_approvals (id uuid primary key, case_id uuid references cases(id) on delete cascade, decision text, created_at timestamptz default now());
alter table cases enable row level security; alter table documents enable row level security;
