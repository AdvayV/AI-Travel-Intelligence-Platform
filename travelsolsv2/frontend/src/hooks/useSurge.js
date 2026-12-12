import { useEffect, useState } from 'react';

/** Loads the surge view for a route; retries while the backend is still computing forecasts. */
export default function useSurge(origin, destination, departure) {
  const [state, setState] = useState({ data: null, loading: true, error: null, warming: false });

  useEffect(() => {
    const abort = new AbortController();
    let retry;
    const load = async () => {
      setState((previous) => ({ ...previous, loading: true, error: null }));
      try {
        const query = departure ? `?departure=${departure}` : '';
        const response = await fetch(`/api/surge/${origin}/${destination}${query}`, { signal: abort.signal });
        if (response.status === 503) {
          setState((previous) => ({ ...previous, loading: false, warming: true }));
          retry = setTimeout(load, 5000);
          return;
        }
        if (!response.ok) throw new Error((await response.json()).detail || `Request failed (${response.status})`);
        setState({ data: await response.json(), loading: false, error: null, warming: false });
      } catch (error) {
        if (error.name !== 'AbortError') setState((previous) => ({ ...previous, loading: false, error: error.message }));
      }
    };
    load();
    return () => { abort.abort(); clearTimeout(retry); };
  }, [origin, destination, departure]);

  return state;
}
