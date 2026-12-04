import { reorderChaptersController } from './chapter-lifecycle.js';
import { requireActiveAccount } from '../../core/security/active-account.js';
import { Router } from 'express';
import { optionalAuth, requireAuth, requireRoles } from '../../core/security/auth.middleware.js';
import { validateRequest } from '../../core/validation/validate.js';
import { createChapterController, listChaptersController } from './chapters.controller.js';
import { manuscriptImportEligibilityController } from './chapter-revisions.controller.js';
import { createChapterSchema, novelIdParamSchema as chapterNovelIdParamSchema } from './chapters.schemas.js';
import {
  createNovelController,
  deleteNovelController,
  getNovelController,
  locateAuthorNovelController,
  getNovelEarningsController,
  listMyNovelsController,
  listNovelsController,
  listGenresController,
  submitNovelPublishController,
  updateNovelController
} from './novels.controller.js';
import {
  createNovelSchema,
  listNovelsSchema,
  managedNovelRefSchema,
  novelIdParamSchema,
  updateNovelSchema
} from './novels.schemas.js';

export const novelsRoutes = Router();

const requireAuthor = [requireAuth, requireActiveAccount, requireRoles(['AUTHOR', 'ADMIN', 'MODERATOR'])];

novelsRoutes.get('/', validateRequest(listNovelsSchema), listNovelsController);
novelsRoutes.get('/genres', listGenresController);
novelsRoutes.get('/me', ...requireAuthor, validateRequest(listNovelsSchema), listMyNovelsController);
novelsRoutes.get('/workspace/:novelRef/locator', ...requireAuthor, validateRequest(managedNovelRefSchema), locateAuthorNovelController);
novelsRoutes.post('/', ...requireAuthor, validateRequest(createNovelSchema), createNovelController);
novelsRoutes.get('/:novelId/chapters', optionalAuth, validateRequest(chapterNovelIdParamSchema), listChaptersController);
novelsRoutes.get('/:novelId/earnings', ...requireAuthor, validateRequest(novelIdParamSchema), getNovelEarningsController);
novelsRoutes.post('/:novelId/chapters', ...requireAuthor, validateRequest(createChapterSchema), createChapterController);
novelsRoutes.get(
  '/:novelId/manuscript-import/eligibility',
  ...requireAuthor,
  validateRequest(novelIdParamSchema),
  manuscriptImportEligibilityController
);
novelsRoutes.get('/:novelId', optionalAuth, validateRequest(novelIdParamSchema), getNovelController);
novelsRoutes.patch('/:novelId', ...requireAuthor, validateRequest(updateNovelSchema), updateNovelController);
novelsRoutes.delete('/:novelId', ...requireAuthor, validateRequest(novelIdParamSchema), deleteNovelController);
novelsRoutes.post(
  '/:novelId/submit-publish',
  ...requireAuthor,
  validateRequest(novelIdParamSchema),
  submitNovelPublishController
);

novelsRoutes.put('/:novelId/chapter-order', ...requireAuthor, reorderChaptersController);
