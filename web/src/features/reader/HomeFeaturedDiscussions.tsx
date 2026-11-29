import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { formatNumber } from '../../shared/lib/format-vi';
import { navigationHref, topicHref } from '../../shared/routes';
import { listTopics, type TopicListParams } from '../discussions/discussion-api';

const HOME_DISCUSSION_LIMIT = 5;
const HOME_DISCUSSION_FILTERS: TopicListParams = { sort: 'newest', pinnedFirst: false, limit: HOME_DISCUSSION_LIMIT };

export function HomeFeaturedDiscussions() {
  const discussions = useQuery({
    queryKey: ['home-discussions', HOME_DISCUSSION_FILTERS],
    queryFn: () => listTopics(HOME_DISCUSSION_FILTERS),
    staleTime: 60_000
  });
  const topics = (discussions.data?.items ?? []).slice(0, HOME_DISCUSSION_LIMIT);

  return (
    <section className="sc-home-panel sc-home-section sc-home-discussions" aria-labelledby="home-discussions-title">
      <div className="sc-home-sec-head">
        <div className="sc-home-sec-left">
          <span className="material-symbols-outlined sc-home-sec-icon" aria-hidden="true">forum</span>
          <h2 id="home-discussions-title">Thảo luận nổi bật</h2>
        </div>
        <Link className="sc-home-sec-link" to={navigationHref('/discussions')}>Xem diễn đàn →</Link>
      </div>
      {topics.length > 0 ? (
        <ul className="sc-home-discussions-list">
          {topics.map((topic) => (
            <li key={topic.topicId}>
              <Link to={topicHref(topic)}>
                <strong>{topic.title}</strong>
                <span>{topic.category.name} · {formatNumber(topic.replyCount)} phản hồi</span>
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <div className="sc-home-discussions-empty">
          {discussions.isError ? (
            <div className="sc-home-inline-notice" role="alert">
              <span>Chưa tải được thảo luận.</span>
              <button type="button" onClick={() => void discussions.refetch()}>Thử lại</button>
            </div>
          ) : (
            <p role={discussions.isPending ? 'status' : undefined}>
              {discussions.isPending ? 'Đang tải thảo luận…' : 'Chưa có chủ đề thảo luận.'}
            </p>
          )}
        </div>
      )}
    </section>
  );
}
