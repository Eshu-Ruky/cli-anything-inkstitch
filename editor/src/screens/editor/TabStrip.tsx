import { useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { Icon } from '../../components/Icon';
import { listProjects } from '../../storage/db';
import { useEditor } from '../../store/editor';
import { saveNow, useTabs } from '../../store/tabs';

/** One tab per open design. Click to switch, × or middle-click to close, + to start another. */
export function TabStrip() {
  const navigate = useNavigate();
  const tabs = useTabs((s) => s.tabs);
  const activeId = useEditor((s) => s.project?.id);

  // Tabs of designs deleted elsewhere (for example from Your designs) disappear.
  useEffect(() => {
    listProjects()
      .then((all) => useTabs.getState().keepOnly(new Set(all.map((p) => p.id))))
      .catch(() => undefined);
  }, []);

  const close = async (id: string) => {
    if (id === activeId) await saveNow(useEditor.getState().project);
    const next = useTabs.getState().close(id, activeId);
    if (next !== activeId) navigate(next ? `/design/${next}` : '/');
  };

  return (
    <div className="tabstrip" role="tablist" aria-label="Open designs">
      {tabs.map((t) => {
        const on = t.id === activeId;
        return (
          <div key={t.id} className={`tab${on ? ' on' : ''}`} onAuxClick={(e) => e.button === 1 && close(t.id)}>
            <button
              type="button"
              role="tab"
              aria-selected={on}
              className="tab-name"
              title={t.name}
              onClick={() => !on && navigate(`/design/${t.id}`)}
            >
              {t.name || 'Untitled design'}
            </button>
            <button type="button" className="tab-close" aria-label={`Close ${t.name || 'Untitled design'}`} onClick={() => close(t.id)}>
              <Icon name="close" small />
            </button>
          </div>
        );
      })}
      <button type="button" className="tab-new" aria-label="Open another design" title="Open another design" onClick={() => navigate('/')}>
        <Icon name="plus" small />
      </button>
    </div>
  );
}
