import { useEffect, useMemo, useRef, useState } from 'react';
import { IconButton, Select, toast } from '../../components/ui';
import { colorName, normalizeHex } from '../../model/project';
import type { Thread, ThreadChart, ThreadFinish } from '../../model/types';
import { THREAD_CHARTS } from '../../presets';
import { searchSwatches, swatchesFor } from '../../presets/threadPalettes';
import { hasMyThread, importMyThreads, loadMyThreads, toggleMyThread, type MyThread } from '../../model/myThreads';
import { useEditor } from '../../store/editor';

/** Threads in sewing order (first use), then unused ones. */
export function orderedThreads(threads: Thread[], objectThreads: string[]): Thread[] {
  const order: string[] = [];
  for (const t of objectThreads) if (!order.includes(t)) order.push(t);
  for (const t of threads) if (!order.includes(t.id)) order.push(t.id);
  return order.map((id) => threads.find((t) => t.id === id)).filter((t): t is Thread => !!t);
}

export function ThreadStrip() {
  const project = useEditor((s) => s.project)!;
  const active = useEditor((s) => s.activeThread);
  const selection = useEditor((s) => s.selection);
  const simActive = useEditor((s) => s.sim.active);
  const [editing, setEditing] = useState<{ id: string; removing: boolean } | null>(null);
  const threads = useMemo(() => orderedThreads(project.threads, project.objects.map((o) => o.thread)), [project.threads, project.objects]);
  const s = useEditor.getState();

  const pick = (t: Thread) => {
    s.setActiveThread(t.id);
    if (selection.length && !simActive) s.setObjectThread(selection, t.id);
  };

  const addThread = () => {
    const palette = ['#C8282E', '#2C6B3A', '#F2D23C', '#FFFFFF', '#111111', '#2E55C4', '#EE7D2B', '#6A3A9A'];
    const hex = palette.find((h) => !project.threads.some((t) => t.hex.toUpperCase() === h)) ?? '#7C7D82';
    const id = s.addThread(hex, colorName(hex));
    s.setActiveThread(id);
    setEditing({ id, removing: false });
  };

  return (
    <div className="thread-strip">
      <span className="strip-label">Threads</span>
      <div className="thread-chips">
        {threads.map((t, i) => (
          <div key={t.id} className={`thread-chip-wrap${active === t.id ? ' active' : ''}`}>
            <button
              className="thread-chip"
              aria-pressed={active === t.id}
              title={selection.length ? `Use ${t.name} for the selection` : `Draw with ${t.name}`}
              onClick={() => pick(t)}
              onDoubleClick={() => setEditing({ id: t.id, removing: false })}
              onContextMenu={(e) => {
                e.preventDefault();
                setEditing({ id: t.id, removing: false });
              }}
            >
              <span className="swatch-dot" style={{ background: t.hex }} />
              {i + 1} · {t.name}
            </button>
            {!simActive && (
              <>
                <IconButton icon="edit" label={`Edit ${t.name}`} size="xs" tipSide="top" className="chip-act" onClick={() => setEditing({ id: t.id, removing: false })} />
                <IconButton
                  icon="close"
                  label={`Remove ${t.name}`}
                  size="xs"
                  tipSide="top"
                  className="chip-act"
                  onClick={() => {
                    const used = project.objects.some((o) => o.thread === t.id);
                    if (used) setEditing({ id: t.id, removing: true });
                    else {
                      s.removeThread(t.id);
                      toast(`Removed ${t.name}. Press ⌘Z to undo.`);
                    }
                  }}
                />
              </>
            )}
            {editing?.id === t.id && (
              <ThreadEditor
                thread={t}
                startRemoving={editing.removing}
                onClose={() => setEditing(null)}
                usedBy={project.objects.filter((o) => o.thread === t.id).length}
                others={project.threads.filter((x) => x.id !== t.id)}
              />
            )}
          </div>
        ))}
        {!simActive && <IconButton icon="plus" label="Add thread color" size="xs" onClick={addThread} tipSide="top" />}
      </div>
      <div className="spacer" />
      <label htmlFor="chart" className="strip-label">
        Chart
      </label>
      <div className="chart-select">
        <Select<ThreadChart>
          id="chart"
          value={project.threadChart}
          options={THREAD_CHARTS.map((c) => ({ value: c.id, label: c.name }))}
          onChange={(v) => {
            const n = s.setThreadChart(v);
            const name = THREAD_CHARTS.find((c) => c.id === v)?.name ?? v;
            toast(n ? `Matched ${n} ${n === 1 ? 'thread' : 'threads'} to the closest ${name} colors. Press ⌘Z to undo.` : `Thread chart: ${name}.`);
          }}
        />
      </div>
    </div>
  );
}

function ThreadEditor({
  thread,
  onClose,
  usedBy,
  others,
  startRemoving,
}: {
  thread: Thread;
  onClose(): void;
  usedBy: number;
  others: Thread[];
  startRemoving: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const s = useEditor.getState();
  const chart = useEditor((st) => st.project?.threadChart);
  const chartName = THREAD_CHARTS.find((c) => c.id === chart)?.name ?? 'Chart';
  const [removing, setRemoving] = useState(startRemoving);
  const [replaceWith, setReplaceWith] = useState(others[0]?.id ?? '');
  useEffect(() => {
    const close = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) onClose();
    };
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', esc);
    return () => {
      document.removeEventListener('mousedown', close);
      document.removeEventListener('keydown', esc);
    };
  }, [onClose]);
  const remove = () => {
    s.removeThread(thread.id, usedBy ? replaceWith : undefined);
    toast(usedBy ? `Removed ${thread.name}; its objects now use ${others.find((o) => o.id === replaceWith)?.name}.` : `Removed ${thread.name}.`);
    onClose();
  };
  const [query, setQuery] = useState('');
  const [mineOnly, setMineOnly] = useState(false);
  const [mine, setMine] = useState<MyThread[]>(() => loadMyThreads());
  const fileRef = useRef<HTMLInputElement>(null);
  const card = swatchesFor(chart ?? 'madeira');
  const swatches = searchSwatches(mineOnly ? mine : card, query);
  const current: MyThread = { chart: chart ?? 'madeira', code: thread.chartCode, hex: thread.hex.toUpperCase(), name: thread.name };
  const inStash = mine.length >= 0 && hasMyThread(current);
  const importList = async (f: File) => {
    const r = importMyThreads(await f.text(), chart ?? 'madeira');
    setMine(loadMyThreads());
    setMineOnly(true);
    toast(`Added ${r.added} ${chartName} ${r.added === 1 ? 'thread' : 'threads'} to My threads.${r.unknown.length ? ` Not on the chart: ${r.unknown.slice(0, 5).join(', ')}${r.unknown.length > 5 ? '…' : ''}.` : ''}`);
  };
  return (
    <div className="popover thread-editor" ref={ref} role="dialog" aria-label={`Edit thread ${thread.name}`}>
      <div className="te-find">
        <input className="input" type="search" placeholder={`Find a ${chartName} number or name`} aria-label="Find a thread" value={query} onChange={(e) => setQuery(e.target.value)} onKeyDown={(e) => e.stopPropagation()} />
        <button type="button" className="toggle-chip" aria-pressed={mineOnly} title="Show only the threads you own" onClick={() => setMineOnly(!mineOnly)}>
          My threads{mine.length ? ` (${mine.length})` : ''}
        </button>
      </div>
      <div className="te-swatches" role="group" aria-label={`Thread colors (${swatches.length})`}>
        {swatches.map((sw) => {
          const on = sw.hex === thread.hex.toUpperCase() && (!thread.chartCode || !sw.code || sw.code === thread.chartCode);
          const brand = 'chart' in sw ? (THREAD_CHARTS.find((c) => c.id === (sw as MyThread).chart)?.name ?? chartName) : chartName;
          const label = sw.code ? `${sw.name} (${brand} ${sw.code})` : sw.name;
          return (
            <button
              key={`${sw.code ?? ''}${sw.hex}`}
              type="button"
              className={`te-swatch${on ? ' on' : ''}`}
              style={{ background: sw.hex }}
              title={label}
              aria-label={label}
              aria-pressed={on}
              onClick={() => s.updateThread(thread.id, { hex: sw.hex, name: sw.name, chartCode: sw.code })}
            />
          );
        })}
        {!swatches.length && <p className="meta te-empty">{mineOnly && !mine.length ? 'No threads saved yet. Use “Add to my threads” or import a list.' : 'No match.'}</p>}
      </div>
      <div className="te-stash">
        <button type="button" className="link-btn small-link" aria-pressed={inStash} onClick={() => setMine(toggleMyThread(current))}>
          {inStash ? '★ In my threads (remove)' : '☆ Add to my threads'}
        </button>
        <button type="button" className="link-btn small-link" title="A text or CSV file of thread numbers from this chart" onClick={() => fileRef.current?.click()}>
          Import a list…
        </button>
        <input ref={fileRef} type="file" accept=".csv,.txt,text/csv,text/plain" hidden aria-label="Import a list of thread numbers" onChange={(e) => e.target.files?.[0] && void importList(e.target.files[0])} />
      </div>
      <label className="te-row">
        <span>Color</span>
        <input type="color" value={thread.hex.toLowerCase()} onChange={(e) => s.updateThread(thread.id, { hex: normalizeHex(e.target.value) })} />
        <span className="mono meta">{thread.hex}</span>
      </label>
      <label className="te-row">
        <span>Name</span>
        <input className="input" value={thread.name} onChange={(e) => s.updateThread(thread.id, { name: e.target.value })} onKeyDown={(e) => e.stopPropagation()} />
      </label>
      <label className="te-row">
        <span>{chartName} #</span>
        <input
          className="input mono"
          placeholder="Thread number"
          value={thread.chartCode ?? ''}
          onChange={(e) => s.updateThread(thread.id, { chartCode: e.target.value.trim() || null })}
          onKeyDown={(e) => e.stopPropagation()}
        />
      </label>
      <label className="te-row">
        <span>Finish</span>
        <Select<ThreadFinish>
          label="Thread finish"
          value={thread.finish ?? 'rayon'}
          options={[
            { value: 'rayon', label: 'Rayon (shiny)' },
            { value: 'matte', label: 'Matte' },
            { value: 'metallic', label: 'Metallic' },
          ]}
          onChange={(v) => s.updateThread(thread.id, { finish: v === 'rayon' ? undefined : v })}
        />
      </label>
      {removing ? (
        <div className="te-remove">
          {usedBy > 0 ? (
            others.length ? (
              <>
                <p className="meta">
                  {usedBy} {usedBy === 1 ? 'object uses' : 'objects use'} {thread.name}. Switch {usedBy === 1 ? 'it' : 'them'} to:
                </p>
                <Select
                  label="Replacement thread"
                  value={replaceWith}
                  options={others.map((o) => ({ value: o.id, label: o.name }))}
                  onChange={setReplaceWith}
                />
              </>
            ) : (
              <p className="meta">This is the only thread and objects use it. Add another thread first.</p>
            )
          ) : (
            <p className="meta">Remove {thread.name} from this design?</p>
          )}
          <div className="te-actions">
            <button className="btn small" onClick={() => setRemoving(false)}>
              Cancel
            </button>
            <button className="btn small danger" disabled={usedBy > 0 && !others.length} onClick={remove}>
              Remove thread
            </button>
          </div>
        </div>
      ) : (
        <div className="te-actions">
          <button className="btn small" onClick={() => setRemoving(true)}>
            Remove…
          </button>
          <button className="btn small pri" onClick={onClose}>
            Done
          </button>
        </div>
      )}
    </div>
  );
}
