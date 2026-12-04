import { useState } from 'react';
import { AdminTaxonomyActions } from './AdminTaxonomyActions';
import { Alert, Button, TextInput } from '@mantine/core';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { createGenre, createTag, getTaxonomy } from './admin-api';
import { AdminError, AdminHeader, AdminPanel, number } from './AdminShared';
import { EmptyState, ErrorState, LoadingState } from '../../shared/components/PageStates';
import { ApiClientError } from '../../shared/api/api-client';

type TaxonomyKind = 'genre' | 'tag';
const duplicateName = 'Tên này đã tồn tại.';

export function AdminTaxonomyPage() {
  const cache = useQueryClient();
  const [genre, setGenre] = useState('');
  const [tag, setTag] = useState('');
  const [success, setSuccess] = useState('');
  const [validation, setValidation] = useState<{ kind: TaxonomyKind; message: string } | null>(null);
  const query = useQuery({
    queryKey: ['admin-taxonomy'],
    queryFn: getTaxonomy
  });
  const mutation = useMutation({
    mutationFn: async ({ kind, name }: { kind: TaxonomyKind; name: string }) =>
      kind === 'genre' ? createGenre(name) : createTag(name),
    onSuccess: async (_, variables) => {
      if (variables.kind === 'genre') setGenre('');
      else setTag('');
      setSuccess(variables.kind === 'genre' ? 'Đã thêm thể loại.' : 'Đã thêm thẻ.');
      await cache.invalidateQueries({ queryKey: ['admin-taxonomy'] });
    }
  });
  const serverDuplicate = mutation.error instanceof ApiClientError && mutation.error.code === 'TAXONOMY_EXISTS';
  const nameError = serverDuplicate ? { kind: mutation.variables?.kind, message: duplicateName } : validation;

  function submitName(kind: TaxonomyKind, value: string) {
    setSuccess('');
    mutation.reset();
    const name = (kind === 'tag' ? value.trim().replace(/^#+/, '') : value).trim();
    const existing = kind === 'genre' ? query.data?.genres : query.data?.tags;
    const duplicate = existing?.some((item) => item.name.toLocaleLowerCase('vi') === name.toLocaleLowerCase('vi'));
    const message = !name ? 'Vui lòng nhập tên.' : duplicate ? duplicateName : null;
    setValidation(message ? { kind, message } : null);
    if (!message) mutation.mutate({ kind, name });
  }

  function editName(kind: TaxonomyKind, value: string) {
    if (kind === 'genre') setGenre(value);
    else setTag(value);
    if (validation?.kind === kind) setValidation(null);
    if (mutation.isError && mutation.variables?.kind === kind) mutation.reset();
  }
  return (
    <>
      <AdminHeader
        title="Thể loại và thẻ"
        description="Quản lý phân loại nội dung trên StoryCraft."
        refresh={() => void query.refetch()}
      />
      {success && (
        <Alert color="green" mb="md" withCloseButton onClose={() => setSuccess('')} role="status">
          {success}
        </Alert>
      )}
      {!serverDuplicate && <AdminError error={mutation.error} />}
      {query.isLoading && <LoadingState label="Đang tải danh mục..." />}
      {query.isError && <ErrorState error={query.error} onRetry={() => void query.refetch()} />}
      {query.data && (
        <div className="admin-grid-two">
          <AdminPanel>
            <div className="admin-page-header">
              <h2>Thể loại</h2>
              <span className="admin-muted">{number(query.data.genres.length)} thể loại</span>
            </div>
            <form
              className="admin-toolbar"
              onSubmit={(e) => {
                e.preventDefault();
                submitName('genre', genre);
              }}
            >
              <TextInput
                className="admin-search"
                label="Tên thể loại mới"
                placeholder="Nhập thể loại mới..."
                value={genre}
                maxLength={100}
                error={nameError?.kind === 'genre' ? nameError.message : undefined}
                onChange={(e) => editName('genre', e.currentTarget.value)}
              />
              <Button
                type="submit"
                loading={mutation.isPending && mutation.variables?.kind === 'genre'}
                disabled={!genre.trim() || mutation.isPending}
              >
                Thêm thể loại
              </Button>
            </form>
            {!query.data.genres.length ? (
              <EmptyState description="Chưa có thể loại." />
            ) : (
              <AdminTaxonomyActions
                kind="genres"
                items={query.data.genres.map((i) => ({ ...i, id: i.genreId }))}
              />
            )}
          </AdminPanel>
          <AdminPanel>
            <div className="admin-page-header">
              <h2>Thẻ</h2>
              <span className="admin-muted">{number(query.data.tags.length)} thẻ</span>
            </div>
            <form
              className="admin-toolbar"
              onSubmit={(e) => {
                e.preventDefault();
                submitName('tag', tag);
              }}
            >
              <TextInput
                className="admin-search"
                label="Tên thẻ mới"
                placeholder="Nhập thẻ mới..."
                value={tag}
                maxLength={100}
                error={nameError?.kind === 'tag' ? nameError.message : undefined}
                onChange={(e) => editName('tag', e.currentTarget.value)}
              />
              <Button
                type="submit"
                loading={mutation.isPending && mutation.variables?.kind === 'tag'}
                disabled={!tag.trim() || mutation.isPending}
              >
                Thêm thẻ
              </Button>
            </form>
            {!query.data.tags.length ? (
              <EmptyState description="Chưa có thẻ." />
            ) : (
              <AdminTaxonomyActions
                kind="tags"
                items={query.data.tags.map((i) => ({ ...i, id: i.tagId }))}
              />
            )}
          </AdminPanel>
        </div>
      )}
    </>
  );
}
