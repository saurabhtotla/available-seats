-- Run this entire script in Supabase SQL Editor.
-- Public table: only seat number and status. It contains NO student names.
create table if not exists public.seat_status (
    seat_number integer primary key check (seat_number between 1 and 70),
    status text not null default 'Available'
        check (status in ('Available', 'Occupied', 'Blocked')),
    updated_at timestamptz not null default now()
);

-- Private table: student names. No public read access.
create table if not exists public.seat_assignments (
    seat_number integer primary key references public.seat_status(seat_number) on delete cascade,
    student_name text not null,
    updated_at timestamptz not null default now()
);

alter table public.seat_status enable row level security;
alter table public.seat_assignments enable row level security;

-- Allow anonymous visitors to read seat availability ONLY.
drop policy if exists "Anyone can see seat availability" on public.seat_status;
create policy "Anyone can see seat availability"
on public.seat_status for select
to anon, authenticated
using (true);

-- No policies are created for seat_assignments, so anonymous/authenticated
-- users cannot read or change names. The app uses the service-role key only
-- on the server side for admin operations.
grant select on public.seat_status to anon, authenticated;
revoke all on public.seat_assignments from anon, authenticated;

-- Seed 70 seats.
insert into public.seat_status (seat_number, status)
select n, 'Available'
from generate_series(1, 70) as n
on conflict (seat_number) do nothing;
