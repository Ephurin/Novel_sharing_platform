set local lock_timeout = '5s';

create function lock_public_url_identifier(resource text, candidate text) returns void
language sql strict
as $$
  select pg_advisory_xact_lock(hashtextextended(concat_ws(':', 'url-identifier', resource, candidate), 0))
$$;

-- Novel creation retries skipped candidates. Keep the reservation check and insert in one transaction.
create function public_url_alias_is_reserved(resource text, candidate text) returns boolean
language plpgsql strict as $$
begin
  perform lock_public_url_identifier(resource, candidate);
  if resource = 'profile' then
    return exists(select 1 from profile_key_aliases where public_key = candidate);
  end if;
  if resource = 'novel' then
    return exists(select 1 from novel_slug_aliases where slug = candidate);
  end if;
  raise exception 'Unknown public URL identifier resource %', resource;
end
$$;

create or replace function allocate_url_identifier(
  resource text,
  scope_id uuid,
  raw_base text,
  use_bare boolean default false,
  backfilling_profile boolean default false
) returns text
language plpgsql
as $$
declare
  base text := coalesce(nullif(url_segment(raw_base), ''), case resource
    when 'chapter' then 'chuong'
    when 'topic' then 'chu-de'
    when 'profile' then 'thanh-vien'
    else 'novel'
  end);
  max_length integer := case when resource = 'profile' then 80 else 255 end;
  candidate text;
  occupied boolean;
begin
  for attempt in 0..8 loop
    if attempt = 0 then
      if not use_bare or url_segment(raw_base) = '' then
        continue;
      end if;
      candidate := rtrim(left(base, max_length), '-');
    else
      candidate := rtrim(left(base, max_length - 9), '-') || '-' || encode(gen_random_bytes(4), 'hex');
    end if;

    perform pg_advisory_xact_lock(hashtextextended(concat_ws(':', 'url-identifier', resource, scope_id, candidate), 0));
    case resource
      when 'chapter' then
        select exists(select 1 from chapters where novel_id = scope_id and slug = candidate) into occupied;
      when 'topic' then
        select exists(select 1 from discussion_topics where slug = candidate) into occupied;
      when 'profile' then
        select exists(select 1 from users where public_key = candidate)
          or exists(select 1 from profile_key_aliases where public_key = candidate)
          or ((attempt <> 0 or not backfilling_profile) and exists(
            select 1 from users where public_key is null and url_segment(username) = candidate
          ))
          into occupied;
      when 'novel' then
        select exists(select 1 from novels where slug = candidate)
          or exists(select 1 from novel_slug_aliases where slug = candidate)
          into occupied;
      else
        raise exception 'Unknown URL identifier resource %', resource;
    end case;
    if not occupied then
      return candidate;
    end if;
  end loop;

  raise exception 'Could not allocate URL identifier for %', resource;
end
$$;

-- Enforce the same reservation for SQL and seed writers that supply an explicit identifier.
create function guard_canonical_public_url() returns trigger
language plpgsql as $$
declare
  resource text;
  candidate text;
  previous text;
begin
  if tg_table_name = 'users' then
    resource := 'profile';
    candidate := new.public_key;
    if tg_op = 'UPDATE' then previous := old.public_key; end if;
  else
    resource := 'novel';
    candidate := new.slug;
    if tg_op = 'UPDATE' then previous := old.slug; end if;
  end if;
  if candidate is not distinct from previous then return new; end if;

  -- Keep the previous key locked until the caller can record its alias.
  perform lock_public_url_identifier(resource, previous);
  if public_url_alias_is_reserved(resource, candidate) then
    raise unique_violation using message = 'Identifier is reserved by a historical URL',
      constraint = case resource when 'profile' then 'profile_key_alias_reserved' else 'novel_slug_alias_reserved' end;
  end if;
  return new;
end
$$;

create trigger users_guard_public_key_alias
  before insert or update of public_key on users
  for each row execute function guard_canonical_public_url();

create trigger novels_guard_slug_alias
  before insert or update of slug on novels
  for each row execute function guard_canonical_public_url();

-- Alias writers take the same lock and can only claim a key after it ceases to be canonical.
create function guard_historical_public_url() returns trigger
language plpgsql as $$
begin
  if tg_table_name = 'profile_key_aliases' then
    perform lock_public_url_identifier('profile', new.public_key);
    if exists(select 1 from users where public_key = new.public_key) then
      raise unique_violation using message = 'Profile key is already canonical',
        constraint = 'profile_key_alias_reserved';
    end if;
  else
    perform lock_public_url_identifier('novel', new.slug);
    if exists(select 1 from novels where slug = new.slug) then
      raise unique_violation using message = 'Novel slug is already canonical',
        constraint = 'novel_slug_alias_reserved';
    end if;
  end if;
  return new;
end
$$;

create trigger profile_key_aliases_guard_canonical
  before insert or update of public_key on profile_key_aliases
  for each row execute function guard_historical_public_url();

create trigger novel_slug_aliases_guard_canonical
  before insert or update of slug on novel_slug_aliases
  for each row execute function guard_historical_public_url();

do $$
begin
  if exists(select 1 from users join profile_key_aliases using (public_key))
      or exists(select 1 from novels join novel_slug_aliases using (slug)) then
    raise exception 'Resolve canonical and historical URL collisions before reserving aliases';
  end if;
end
$$;
