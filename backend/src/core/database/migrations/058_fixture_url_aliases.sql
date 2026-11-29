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

-- Match the fixed IDs derived by seed-admin.ts. The legacy identifier alone is not proof of origin.
create temporary table admin_url_fixtures on commit drop as
with seeds(kind, fixture_number) as (
  select 'user', n from generate_series(0, 24) n
  union all
  select 'novel', n from generate_series(1, 12) n
), hashes as (
  select kind, fixture_number,
    encode(digest('storycraft-admin-v1:' || kind || ':' || fixture_number, 'sha256'), 'hex') as hash
  from seeds
)
select kind, fixture_number,
  (substr(hash, 1, 12) || '4' || substr(hash, 14, 3) || 'a' || substr(hash, 18, 15))::uuid as fixture_id
from hashes;

do $$
declare
  fixture record;
begin
  for fixture in
    select n.novel_id, n.slug, n.title
    from novels n join admin_url_fixtures a on a.kind = 'novel' and a.fixture_id = n.novel_id
    where n.slug = 'admin-seed-novel-' || a.fixture_number
    order by n.novel_id
    for update of n
  loop
    insert into novel_slug_aliases(slug, novel_id) values (fixture.slug, fixture.novel_id);
    update novels
    set slug = allocate_url_identifier('novel', null, left(url_segment(fixture.title), 200))
    where novel_id = fixture.novel_id;
  end loop;

  for fixture in
    select u.user_id, u.public_key,
      case when a.fixture_number = 0 then 'admin' else 'admin-' || a.fixture_number end as new_key
    from users u join admin_url_fixtures a on a.kind = 'user' and a.fixture_id = u.user_id
    where u.public_key = case when a.fixture_number = 0 then 'admin-seed' else 'admin-seed-' || a.fixture_number end
    order by u.user_id
    for update of u
  loop
    insert into profile_key_aliases(public_key, user_id) values (fixture.public_key, fixture.user_id);
    update users
    set public_key = allocate_url_identifier('profile', null, fixture.new_key, true)
    where user_id = fixture.user_id;
  end loop;
end
$$;
