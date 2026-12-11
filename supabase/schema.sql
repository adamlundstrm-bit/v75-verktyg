-- V75-verktyget: kör hela filen i Supabase → SQL Editor → New query → Run

create table if not exists public.v75_forslag (
  spel_id          text primary key,
  spelform         text,
  datum            date,
  bana             text,
  strategi         text,
  rader            integer,
  kostnad          numeric(6,2) check (kostnad <= 100),
  system           jsonb,
  reserver         jsonb,
  systemrad        text,
  p_alla_ratt      double precision,
  vardekvot        double precision,
  analys           jsonb,
  sammanfattning   jsonb,
  forutsattningar  jsonb,
  skapad           timestamptz default now(),
  html             text,
  utfall           jsonb,
  ratt             integer
);

create table if not exists public.hist_lopp (
  lopp_id          text primary key,
  spel_id          text,
  spelform         text,
  datum            date,
  bana             text,
  avd              integer,
  distans          double precision,
  startmetod       text,
  underlag         text,
  temp             double precision,
  nederbord        double precision,
  sport            text,
  antal_startande  integer,
  vinnare_nr       integer
);
create index if not exists hist_lopp_bana_idx on public.hist_lopp (bana, startmetod);
create index if not exists hist_lopp_datum_idx on public.hist_lopp (datum);

create table if not exists public.hist_starter (
  lopp_id   text references public.hist_lopp(lopp_id) on delete cascade,
  nr        integer,
  namn      text,
  spar      double precision,
  tillagg   double precision,
  odds      double precision,
  slutodds  double precision,
  v_andel   double precision,
  plac      integer,
  kusk      text,
  tranare   text,
  struken   boolean,
  primary key (lopp_id, nr)
);

-- Säkerhet: allt låst som standard. Skriptet använder secret/service_role-nyckeln (går förbi RLS).
alter table public.v75_forslag  enable row level security;
alter table public.hist_lopp    enable row level security;
alter table public.hist_starter enable row level security;

-- Mobilsidan använder den publika nyckeln och får BARA läsa förslagen.
drop policy if exists "las forslag" on public.v75_forslag;
create policy "las forslag" on public.v75_forslag for select to anon using (true);

-- Uppföljning: hur ofta har systemet träffat?
create or replace view public.v75_traffsakerhet with (security_invoker = true) as
select count(*)                                   as omgangar,
       count(*) filter (where ratt = 7)           as sju_ratt,
       count(*) filter (where ratt >= 6)          as minst_sex,
       count(*) filter (where ratt >= 5)          as minst_fem,
       round(avg(ratt)::numeric, 2)               as snitt_ratt,
       round(sum(kostnad)::numeric, 2)            as total_insats
from public.v75_forslag
where ratt is not null;

-- Behörigheter: nyare Supabase-projekt ger inte nya tabeller rättigheter automatiskt
grant usage on schema public to anon, service_role;
grant select, insert, update, delete
  on public.v75_forslag, public.hist_lopp, public.hist_starter
  to service_role;
grant select on public.v75_forslag to anon;
grant select on public.v75_traffsakerhet to service_role;


-- ===== Tillägg 2026-12-11: oddsbilder för oddsrörelser (dagsform) =====
create table if not exists public.odds_snapshot (
  spel_id  text,
  lopp_id  text,
  nr       integer,
  tid      text,
  odds     double precision,
  v_andel  double precision,
  primary key (spel_id, lopp_id, nr, tid)
);
alter table public.odds_snapshot enable row level security;
grant select, insert, update, delete on public.odds_snapshot to service_role;
