import { create } from 'zustand';
import type { AuthUser } from './auth-types';

export type SessionStatus = 'unknown' | 'restoring' | 'authenticated' | 'guest';

type AuthState = {
  accessToken: string | null;
  user: AuthUser | null;
  sessionStatus: SessionStatus;
  sessionRevision: number;
  sessionNotice: string | null;
  beginRestore: () => void;
  setUser: (user: AuthUser) => void;
  setSession: (input: { accessToken: string; user: AuthUser }, persist?: boolean) => void;
  clearSession: () => void;
  rejectSession: (accessToken: string, message: string) => void;
  dismissSessionNotice: () => void;
};

function readStoredToken() {
  try {
    return localStorage.getItem('ephurin_access_token') ?? sessionStorage.getItem('ephurin_access_token');
  } catch {
    return null;
  }
}

export const useAuthStore = create<AuthState>((set, get) => ({
  accessToken: readStoredToken(),
  user: null,
  sessionStatus: readStoredToken() ? 'unknown' : 'guest',
  sessionRevision: 0,
  sessionNotice: null,
  beginRestore: () => set({ sessionStatus: 'restoring' }),
  setUser: (user) => set({ user, sessionStatus: 'authenticated' }),
  setSession: ({ accessToken, user }, persist = true) => {
    try {
      if (persist) {
        sessionStorage.removeItem('ephurin_access_token');
        localStorage.setItem('ephurin_access_token', accessToken);
      } else {
        localStorage.removeItem('ephurin_access_token');
        sessionStorage.setItem('ephurin_access_token', accessToken);
      }
    } catch { /* Storage may be disabled. */ }
    set((state) => ({
      accessToken, user, sessionStatus: 'authenticated', sessionNotice: null, sessionRevision: state.sessionRevision + 1
    }));
  },
  clearSession: () => {
    try { localStorage.removeItem('ephurin_access_token'); sessionStorage.removeItem('ephurin_access_token'); } catch { /* Storage may be disabled. */ }
    set((state) => ({
      accessToken: null, user: null, sessionStatus: 'guest', sessionNotice: null, sessionRevision: state.sessionRevision + 1
    }));
  },
  rejectSession: (accessToken, message) => {
    if (get().accessToken !== accessToken) return;
    get().clearSession();
    set({ sessionNotice: message });
  },
  dismissSessionNotice: () => set({ sessionNotice: null })
}));
