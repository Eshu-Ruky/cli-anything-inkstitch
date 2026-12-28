import { lazy, Suspense, useEffect, useRef } from 'react';
import { HashRouter, Route, Routes, useNavigate } from 'react-router-dom';
import { Toasts, TooltipLayer } from './components/ui';
import { FirstRunTour } from './components/tour/Tour';
import { Home } from './screens/Home';
import { Wizard } from './screens/Wizard';
import { HelpPage, AboutPage } from './screens/InfoPages';
import { NotFound } from './screens/NotFound';
import { persistOpened } from './screens/actions';
import { loadProject } from './storage/db';

const Editor = lazy(() => import('./screens/editor/Editor').then((m) => ({ default: m.Editor })));

/** Opens the designs a page around the editor sends (host.ts). */
function HostLink() {
  // It changes with every screen; listening again each time would miss what the page sends then.
  const go = useNavigate();
  const navigate = useRef(go);
  navigate.current = go;
  useEffect(
    () => {
      if (window.parent === window) return;
      let stop = () => {};
      let gone = false;
      void import('./host').then(({ listenToHost }) => {
        if (gone) return;
        stop = listenToHost(async (d) => {
          const saved = d.project.id ? await loadProject(d.project.id) : null;
          // A picture that was never traced left an empty design: ask to trace it again.
          const keep = saved && !(d.traceSource && !saved.objects.length);
          const id = (keep ? saved.id : null) ?? (await persistOpened(d));
          navigate.current(`/design/${id}`);
          return id;
        });
      });
      return () => {
        gone = true;
        stop();
      };
    },
    [],
  );
  return null;
}

/** Hash routing keeps deep links working on GitHub Pages (no server rewrites). */
export function App() {
  return (
    <HashRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <Suspense fallback={<div className="page-loading">Loading…</div>}>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/new" element={<Wizard />} />
          <Route path="/design/:id" element={<Editor />} />
          <Route path="/help" element={<HelpPage />} />
          <Route path="/about" element={<AboutPage />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </Suspense>
      <HostLink />
      <FirstRunTour />
      <TooltipLayer />
      <Toasts />
    </HashRouter>
  );
}
