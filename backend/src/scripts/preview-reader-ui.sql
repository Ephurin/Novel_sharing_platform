-- Run explicitly against the local reader preview database.
begin;

select pg_advisory_xact_lock(hashtextextended('storycraft-reader-ui-preview', 0));

create temporary table preview_topics (
  key text primary key,
  category text not null,
  username text not null,
  title text not null,
  body text not null,
  pinned boolean not null default false,
  locked boolean not null default false,
  age_minutes integer not null
) on commit drop;

insert into preview_topics values
  ('chao-mung-goc-doc', 'thong-bao-cong-dong', 'admin_seed',
   'Chào mừng bạn đến với Góc đọc StoryCraft',
   'Hãy giới thiệu cuốn truyện bạn đang đọc và làm quen với những người cùng gu. Khi nhắc đến tình tiết quan trọng, nhớ ghi rõ chương để mọi người tránh tiết lộ nội dung.',
   true, false, 90),
  ('lich-doc-thang-nay', 'thong-bao-cong-dong', 'admin_seed',
   'Lịch đọc chung tháng này',
   'Tuần này chúng ta đọc ba chương đầu của Bến Sông Mùa Lá Rụng. Chủ nhật sẽ có bài trao đổi riêng để ai cũng có thời gian đọc theo nhịp của mình.',
   false, true, 150),
  ('ru-nhau-doc-ben-song', 'thao-luan-chung', 'admin_seed_13',
   'Đọc cùng nhau: Bến Sông Mùa Lá Rụng',
   'Chương đầu làm mình nhớ những lần về quê lúc trời sắp tối. Ai đang đọc cùng thì để lại cảm nhận về bối cảnh, hoặc giới thiệu một truyện có không khí tương tự nhé.',
   true, false, 220),
  ('truyen-doc-mua-mua', 'thao-luan-chung', 'admin_seed_14',
   'Truyện nào hợp đọc vào một ngày mưa?',
   'Mình đang tìm truyện có nhịp chậm và không khí ấm áp. Bạn có gợi ý nào đọc được trong một hoặc hai buổi không?',
   false, false, 125),
  ('bia-truyen-ban-thich', 'thao-luan-chung', 'admin_seed_17',
   'Bìa truyện nào khiến bạn dừng lại xem?',
   'Mình thường để ý bìa có bố cục đơn giản và màu tương phản nhẹ. Chia sẻ một bìa bạn thích và lý do bạn nhớ nó nhé.',
   false, false, 370),
  ('doc-kiem-hiep-lan-dau', 'thao-luan-chung', 'admin_seed_15',
   'Bắt đầu đọc kiếm hiệp từ đâu?',
   'Mình muốn thử một bộ dễ theo dõi, có ít nhân vật ở những chương đầu. Các bạn thường giới thiệu truyện nào cho người mới?',
   false, false, 420),
  ('nhip-mo-dau', 'goc-tac-gia', 'admin_seed_1',
   'Các bạn viết đoạn mở đầu như thế nào?',
   'Mình đang cân nhắc giữa mở bằng một cảnh hành động và một chi tiết nhỏ về nhân vật. Bạn thường chỉnh nhịp mở đầu ở bản viết thứ mấy?',
   false, false, 100),
  ('ghi-chu-nhan-vat', 'goc-tac-gia', 'admin_seed_3',
   'Giữ giọng nhân vật nhất quán qua nhiều chương',
   'Mình ghi lại vài câu thoại tiêu biểu của từng nhân vật trước khi viết chương mới. Các bạn có cách nào khác để kiểm tra giọng thoại không?',
   false, false, 315),
  ('lap-lich-dang-chuong', 'goc-tac-gia', 'admin_seed_2',
   'Chọn lịch đăng chương phù hợp',
   'Mình đang thử đăng vào tối thứ Tư và Chủ nhật để có đủ thời gian sửa bản thảo. Bạn lên lịch theo ngày cố định hay theo tiến độ viết?',
   false, false, 580),
  ('tim-lai-chuong-da-doc', 'hoi-dap', 'admin_seed_15',
   'Làm sao tìm lại chương đang đọc dở?',
   'Mình đổi thiết bị và quên tên chương đang đọc. Có chỗ nào xem lại tiến độ gần nhất không?',
   false, false, 110),
  ('the-va-the-loai', 'hoi-dap', 'admin_seed_16',
   'Thẻ và thể loại khác nhau thế nào?',
   'Khi tìm truyện cần chọn cả thể loại lẫn thẻ hay chỉ chọn một nhóm là đủ? Mình muốn tìm truyện đời thường có yếu tố học đường.',
   false, false, 310),
  ('chia-se-doan-doc', 'hoi-dap', 'admin_seed_19',
   'Cách chia sẻ đúng chương đang đọc',
   'Mình muốn gửi bạn bè link tới một chương cụ thể để hai đứa cùng bàn. Có thể lấy link ngay từ màn đọc không?',
   false, false, 490);

insert into discussion_topics (
  topic_id, category_id, author_id, novel_id, slug, title, body, search_document,
  is_pinned, is_locked, created_at, last_activity_at, last_activity_user_id
)
select md5('reader-preview:topic:' || t.key)::uuid, c.category_id, u.user_id,
       case when t.key = 'ru-nhau-doc-ben-song' then (
         select n.novel_id from novels n where n.title = 'Bến Sông Mùa Lá Rụng'
           and n.status = 'PUBLISHED' and n.deleted_at is null order by n.novel_id limit 1
       ) end,
       t.key || '-' || left(md5('reader-preview:topic:' || t.key), 8),
       t.title, t.body, replace(url_segment(concat_ws(' ', t.title, t.body)), '-', ' '),
       t.pinned, t.locked, now() - make_interval(mins => t.age_minutes),
       now() - make_interval(mins => t.age_minutes), u.user_id
from preview_topics t
join discussion_categories c on c.slug = t.category and c.is_active
join users u on u.username = t.username and u.status = 'ACTIVE' and u.deleted_at is null
where not c.post_admin_only or u.role = 'ADMIN'
on conflict (topic_id) do nothing;

with replies(topic, entry, username, body, age_minutes) as (
  values
    ('chao-mung-goc-doc', '1', 'admin_seed_15', 'Chào mọi người! Mình đang đọc lại một bộ cũ và muốn tìm thêm truyện đời thường để đọc xen kẽ.', 74),
    ('ru-nhau-doc-ben-song', '1', 'admin_seed_14', 'Mình thích đoạn tả bến sông lúc chiều xuống. Cách tác giả dùng âm thanh làm cảnh đọc rất rõ.', 155),
    ('ru-nhau-doc-ben-song', '2', 'admin_seed_17', 'Mình mới qua chương hai. Thích nhất là tác giả để nhân vật tự bộc lộ qua những chi tiết rất nhỏ.', 115),
    ('truyen-doc-mua-mua', '1', 'admin_seed_13', 'Thử Người Giữ Thư Viện nhé. Mình đọc vài chương một lần và thấy nhịp truyện rất dễ chịu.', 85),
    ('truyen-doc-mua-mua', '2', 'admin_seed_19', 'Nếu muốn đọc ngắn, mình hay lọc truyện đã hoàn thành rồi chọn truyện ít chương.', 65),
    ('nhip-mo-dau', '1', 'admin_seed_2', 'Mình thường viết hai phiên bản mở đầu rồi giữ bản giúp người đọc hiểu nhân vật đang muốn gì sớm hơn.', 52),
    ('nhip-mo-dau', '2', 'admin_seed_3', 'Mở bằng một chi tiết nhỏ hiệu quả nếu chi tiết ấy có ý nghĩa quay lại sau vài chương.', 33),
    ('tim-lai-chuong-da-doc', '1', 'admin_seed_16', 'Bạn mở **Lịch sử đọc** trong menu tài khoản. Trang chủ cũng có mục Đọc tiếp nếu đã đăng nhập.', 49),
    ('the-va-the-loai', '1', 'admin_seed_13', 'Thử chọn thể loại Đời thường rồi thêm thẻ Học đường, như vậy danh sách thu hẹp đúng chủ đề hơn.', 200),
    ('ghi-chu-nhan-vat', '1', 'admin_seed_1', 'Mình thường đọc thành tiếng đoạn đối thoại để tìm chỗ hai nhân vật nói giống nhau.', 137)
)
insert into discussion_comments(comment_id, topic_id, author_id, body, created_at, updated_at)
select md5('reader-preview:reply:' || r.topic || ':' || r.entry)::uuid,
       t.topic_id, u.user_id, r.body, now() - make_interval(mins => r.age_minutes), now() - make_interval(mins => r.age_minutes)
from replies r join discussion_topics t on t.topic_id = md5('reader-preview:topic:' || r.topic)::uuid
join users u on u.username = r.username and u.status = 'ACTIVE' and u.deleted_at is null
on conflict (comment_id) do nothing;

insert into discussion_comments(comment_id, topic_id, author_id, root_id, reply_to_id, body)
select md5('reader-preview:reply:ru-nhau-doc-ben-song:nested')::uuid,
       c.topic_id, u.user_id, c.comment_id, c.comment_id,
       'Đúng đoạn mình thích nhất. Sang chương tiếp theo, bối cảnh này còn giúp hiểu thêm về nhân vật.'
from discussion_comments c
join users u on u.username = 'admin_seed_13' and u.status = 'ACTIVE' and u.deleted_at is null
where c.comment_id = md5('reader-preview:reply:ru-nhau-doc-ben-song:1')::uuid
on conflict (comment_id) do nothing;

insert into discussion_topic_likes(topic_id, user_id)
select t.topic_id, u.user_id
from discussion_topics t
join preview_topics p on t.topic_id = md5('reader-preview:topic:' || p.key)::uuid
cross join users u
where p.key in ('ru-nhau-doc-ben-song', 'truyen-doc-mua-mua', 'nhip-mo-dau')
  and u.username in ('admin_seed_15', 'admin_seed_16') and u.status = 'ACTIVE' and u.deleted_at is null
  and u.user_id <> t.author_id
on conflict do nothing;

with totals as (
  select t.topic_id, count(c.comment_id)::integer as replies
  from preview_topics p join discussion_topics t on t.topic_id = md5('reader-preview:topic:' || p.key)::uuid
  left join discussion_comments c on c.topic_id = t.topic_id and c.status = 'VISIBLE'
  left join discussion_comments root on root.comment_id = c.root_id
  where c.root_id is null or root.status = 'VISIBLE'
  group by t.topic_id
), latest as (
  select distinct on (c.topic_id) c.topic_id, c.created_at, c.author_id
  from discussion_comments c join totals t using (topic_id)
  left join discussion_comments root on root.comment_id = c.root_id
  where c.status = 'VISIBLE' and (c.root_id is null or root.status = 'VISIBLE')
  order by c.topic_id, c.created_at desc, c.comment_id desc
)
update discussion_topics t
set reply_count = totals.replies,
    last_activity_at = coalesce(latest.created_at, t.created_at),
    last_activity_user_id = coalesce(latest.author_id, t.author_id)
from totals left join latest using (topic_id)
where t.topic_id = totals.topic_id and t.status = 'VISIBLE';

with schedule as (
  select s.case_id, s.novel_id, actor.user_id, now() - interval '1 minute' as starts_at,
         now() + interval '7 days' as ends_at, case when n.cover_image_url is null then 20 else 30 end as priority
  from novel_selection_cases s join novels n using (novel_id)
  join lateral (
    select u.user_id from users u
    where u.username = 'admin_seed' and u.role = 'ADMIN' and u.status = 'ACTIVE'
      and u.deleted_at is null and u.user_id <> n.author_id
      and not exists (select 1 from novel_nominations x where x.case_id = s.case_id and x.nominator_id = u.user_id)
  ) actor on true
  where s.status = 'SELECTED' and s.reviewed_branch = any(novel_selection_branches(s.novel_id))
    and n.title in ('Bến Sông Mùa Lá Rụng', 'Thanh Van Sword Path - Sample Story')
)
insert into novel_featured_placements(case_id, novel_id, starts_at, ends_at, priority, created_by, idempotency_key, create_payload)
select case_id, novel_id, starts_at, ends_at, priority, user_id,
       'reader-ui-preview:' || case_id || ':' || current_date::text,
       jsonb_build_object('caseId', case_id, 'startsAt', starts_at, 'endsAt', ends_at,
                          'priority', priority, 'reason', 'Xem trước giao diện Trang chủ')
from schedule s
where not exists (
  select 1 from novel_featured_placements p where p.novel_id = s.novel_id and p.cancelled_at is null
    and p.starts_at < s.ends_at and p.ends_at > s.starts_at
)
on conflict (created_by, idempotency_key) do nothing;

commit;
