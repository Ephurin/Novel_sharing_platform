set local lock_timeout = '5s';

create table novel_slug_aliases (
  slug varchar(255) primary key,
  novel_id uuid not null references novels(novel_id) on delete cascade
);

create table profile_key_aliases (
  public_key varchar(80) primary key,
  user_id uuid not null references users(user_id) on delete cascade
);

create index novel_slug_aliases_novel_id_idx on novel_slug_aliases(novel_id);
create index profile_key_aliases_user_id_idx on profile_key_aliases(user_id);

create function resolve_novel_slug(reference text) returns uuid
language sql stable strict
as $$
  select coalesce(
    (select novel_id from novels where slug = reference),
    (select novel_id from novel_slug_aliases where slug = reference)
  )
$$;

create function resolve_profile_key(reference text) returns uuid
language sql stable strict
as $$
  select coalesce(
    (select user_id from users where public_key = reference),
    (select user_id from profile_key_aliases where public_key = reference)
  )
$$;

create function clean_fixture_url_segment(value text) returns text
language sql immutable strict
as $$
  select url_segment(regexp_replace(url_segment(value), '(^|-)seed(?=-|$)', '', 'g'))
$$;

do $$
declare
  fixture record;
begin
  for fixture in
    select novel_id, slug, title from novels
    where slug ~ '^admin-seed-novel-[0-9]+$'
       or (slug ~ '^seed-.+-[a-f0-9]{8}$' and url_segment(title) !~ '^seed(-|$)')
    order by novel_id
    for update
  loop
    insert into novel_slug_aliases(slug, novel_id) values (fixture.slug, fixture.novel_id);
    update novels
    set slug = allocate_url_identifier('novel', null, left(clean_fixture_url_segment(fixture.title), 200))
    where novel_id = fixture.novel_id;
  end loop;

  for fixture in
    select user_id, public_key from users
    where public_key ~ '(^|-)seed(-|$)' and url_segment(username) ~ '(^|-)seed(-|$)'
    order by user_id
    for update
  loop
    insert into profile_key_aliases(public_key, user_id) values (fixture.public_key, fixture.user_id);
    update users
    set public_key = allocate_url_identifier('profile', null, clean_fixture_url_segment(fixture.public_key), true)
    where user_id = fixture.user_id;
  end loop;
end
$$;

create or replace function assign_profile_url_identifier() returns trigger
language plpgsql as $$
begin
  if new.public_key is null then
    new.public_key := allocate_url_identifier('profile', null, clean_fixture_url_segment(new.username), true);
  end if;
  return new;
end
$$;
