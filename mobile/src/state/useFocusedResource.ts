import { useCallback, useEffect, useRef, useState } from 'react';
import { AppState } from 'react-native';
import { useIsFocused } from '@react-navigation/native';
import { useNetInfo } from '@react-native-community/netinfo';
import { getApiErrorMessage } from '../api/api-client';

// No persistence or offline fallback for private data. Hidden screens discard it.
export function useFocusedResource<T>(
  key: string,
  load: () => Promise<T>,
  feedback?: { operation: string; fallback: string }
) {
  const operation = feedback?.operation;
  const fallback = feedback?.fallback;
  const focused = useIsFocused();
  const network = useNetInfo();
  const online = network.isConnected !== false && network.isInternetReachable !== false;
  const [active, setActive] = useState(AppState.currentState === 'active');
  const [revision, setRevision] = useState(0);
  const loader = useRef(load); loader.current = load;
  const [state, setState] = useState<{ key: string; data?: T; error?: string; settled?: boolean }>({ key });
  useEffect(() => { const subscription = AppState.addEventListener('change', next => setActive(next === 'active')); return () => subscription.remove(); }, []);
  useEffect(() => {
    let current = true;
    setState({ key });
    if (focused && active && online) {
      void loader.current().then(
        data => { if (current) setState({ key, data, settled: true }); },
        error => {
          if (!current) return;
          const message = getApiErrorMessage(error, { operation, fallback });
          setState({ key, error: message ?? undefined, settled: true });
        }
      );
    }
    return () => { current = false; };
  }, [key, focused, active, online, revision, operation, fallback]);
  const reload = useCallback(() => setRevision(value => value + 1), []);
  const visible = focused && active && online && state.key === key;
  return { data: visible ? state.data : undefined, error: !online ? 'Ngoại tuyến. Kết nối lại để kiểm tra quyền xem.' : visible ? state.error : undefined, loading: online && (!visible || !state.settled), reload };
}
