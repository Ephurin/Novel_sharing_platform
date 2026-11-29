-- Restore the username-based allocator for preview databases that ran an earlier 058.
create or replace function assign_profile_url_identifier() returns trigger
language plpgsql as $$
begin
  if new.public_key is null then
    new.public_key := allocate_url_identifier('profile', null, new.username, true);
  end if;
  return new;
end
$$;

drop function if exists clean_fixture_url_segment(text);
