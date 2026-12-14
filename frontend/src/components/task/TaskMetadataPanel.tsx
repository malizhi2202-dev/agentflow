import { useTranslation } from '../../language';
import { useEffect, useState, type FormEvent } from 'react';
import '../../styles/task-metadata.css';

type Label = { id: number; name: string; color: string; description?: string };
type PropertyOption = { id?: string; name: string; color: string };
type PropertyDefinition = {
  id: number; name: string; type: string; description?: string;
  config?: { options?: PropertyOption[] };
  archived?: boolean;
};
type TaskProperty = { definition: PropertyDefinition; value: unknown };
type TaskMetadata = { id: number; revision?: number; labels?: Label[]; properties?: TaskProperty[] };
type ActorKind = 'member' | 'agent' | 'team';
type ActorChoice = { key: string; id: string; kind: ActorKind; name: string };
type ActorGroup = { kind: ActorKind; label: string; choices: ActorChoice[] };
type PropertyDraft = { id: number; name: string; description: string; options: PropertyOption[] };

const DEFAULT_COLOR = '#64748b';
const MAX_PROPERTY_ACTORS = 20;
const OPTION_PROPERTY_TYPES = new Set(['select', 'multi_select']);

async function readResponse(response: Response) {
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || '保存任务元数据失败');
  return data;
}

function initialPropertyValue(row: TaskProperty): unknown {
  if (row.value !== null && row.value !== undefined) return row.value;
  return row.definition.type === 'checkbox' ? false
    : row.definition.type === 'multi_select' || row.definition.type === 'multi_actor' ? [] : '';
}

function optionsFromDefinition(definition: PropertyDefinition): PropertyOption[] {
  return (definition.config?.options || []).map((option) => ({ ...option }));
}

function toActorGroups(users: any[], agents: any[], teams: any[]): ActorGroup[] {
  const makeChoices = (kind: ActorKind, entries: any[]): ActorChoice[] => entries
    .filter((entry) => entry?.id !== undefined && entry?.id !== null)
    .map((entry) => {
      const id = String(entry.id);
      return { id, kind, key: `${kind}:${id}`, name: String(entry.name || id) };
    });
  return [
    { kind: 'member', label: '成员', choices: makeChoices('member', users) },
    { kind: 'agent', label: 'Agent', choices: makeChoices('agent', agents) },
    { kind: 'team', label: '团队', choices: makeChoices('team', teams) },
  ];
}

function actorDisplayName(value: string, groups: ActorGroup[]): string {
  const found = groups.flatMap((group) => group.choices).find((choice) => choice.key === value);
  if (found) return found.name;
  const [kind, ...rest] = value.split(':');
  const prefix = kind === 'member' ? '成员' : kind === 'agent' ? 'Agent' : kind === 'team' ? '团队' : '';
  return prefix ? `${prefix} · ${rest.join(':')}` : value;
}

function archivedValueDisplay(row: TaskProperty, actorGroups: ActorGroup[]) {
  const { definition, value } = row;
  const options = definition.config?.options || [];
  const optionName = (id: unknown) => options.find((option) => option.id === id)?.name || String(id);

  if (value === undefined || value === null || value === '') return <span className="task-property-muted">未设置</span>;
  if (definition.type === 'select') return <span>{optionName(value)}</span>;
  if (definition.type === 'multi_select' && Array.isArray(value)) {
    return <span className="task-metadata-readonly-list">{value.map((id) =>
      <span className="task-metadata-readonly-chip" key={String(id)}>{optionName(id)}</span>)}</span>;
  }
  if (definition.type === 'actor' && typeof value === 'string') {
    return <span>{actorDisplayName(value, actorGroups)}</span>;
  }
  if (definition.type === 'multi_actor' && Array.isArray(value)) {
    return <span className="task-metadata-readonly-list">{value.map((actor) =>
      <span className="task-metadata-readonly-chip" key={String(actor)}>{actorDisplayName(String(actor), actorGroups)}</span>)}</span>;
  }
  if (definition.type === 'checkbox') return <span>{value ? '是' : '否'}</span>;
  return <span>{Array.isArray(value) ? value.join(', ') : String(value)}</span>;
}

export default function TaskMetadataPanel({ task, canManageTask, canManageCatalog, onUpdated }: {
  task: TaskMetadata;
  canManageTask: boolean;
  canManageCatalog: boolean;
  onUpdated: () => void;
}) {
  const uiText = useTranslation();
  const [revision, setRevision] = useState<number | undefined>(task.revision);
  const [labels, setLabels] = useState<Label[]>(task.labels || []);
  const [catalog, setCatalog] = useState<Label[]>([]);
  const [selectedLabelIds, setSelectedLabelIds] = useState<number[]>((task.labels || []).map((label) => label.id));
  const [labelName, setLabelName] = useState('');
  const [labelColor, setLabelColor] = useState(DEFAULT_COLOR);
  const [propertyName, setPropertyName] = useState('');
  const [propertyDescription, setPropertyDescription] = useState('');
  const [propertyType, setPropertyType] = useState('text');
  const [newOptions, setNewOptions] = useState<PropertyOption[]>([]);
  const [editingProperty, setEditingProperty] = useState<PropertyDraft | null>(null);
  const [actorGroups, setActorGroups] = useState<ActorGroup[]>(() => toActorGroups([], [], []));
  const [drafts, setDrafts] = useState<Record<number, any>>(() => Object.fromEntries(
    (task.properties || []).map((row) => [row.definition.id, initialPropertyValue(row)]),
  ));
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const properties = task.properties || [];

  useEffect(() => {
    let active = true;
    fetch(`/api/tasks/labels?task_id=${task.id}`).then(readResponse)
      .then((data) => { if (active) setCatalog(data.labels || []); })
      .catch((failure) => { if (active) setError(failure?.message || '读取任务标签失败'); });

    Promise.all([
      fetch('/api/auth/list').then(readResponse).catch(() => ({ users: [] })),
      fetch('/api/agents').then(readResponse).catch(() => ({ agents: [] })),
      fetch('/api/teams').then(readResponse).catch(() => ({ teams: [] })),
    ]).then(([userData, agentData, teamData]) => {
      if (active) setActorGroups(toActorGroups(userData.users || [], agentData.agents || [], teamData.teams || []));
    });
    return () => { active = false; };
  }, [task.id]);

  useEffect(() => {
    setRevision(task.revision);
    setLabels(task.labels || []);
    setSelectedLabelIds((task.labels || []).map((label) => label.id));
    setDrafts(Object.fromEntries((task.properties || []).map((row) => [row.definition.id, initialPropertyValue(row)])));
    setEditingProperty(null);
  }, [task.id, task.revision, task.labels, task.properties]);

  const withExpectedRevision = (body: Record<string, unknown>) =>
    Number.isInteger(revision) ? { ...body, expected_revision: revision } : body;
  const adoptRevision = (data: any) => {
    if (Number.isInteger(data?.revision)) setRevision(data.revision);
  };

  const saveLabels = async (ids = selectedLabelIds) => {
    setBusy('labels'); setError('');
    try {
      const data = await readResponse(await fetch(`/api/tasks/${task.id}/labels`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(withExpectedRevision({ label_ids: ids })),
      }));
      adoptRevision(data);
      setLabels(data.labels || []);
      setSelectedLabelIds((data.labels || []).map((label: Label) => label.id));
      onUpdated();
    } catch (failure: any) { setError(failure?.message || '保存标签失败'); }
    finally { setBusy(''); }
  };

  const createLabel = async (event: FormEvent) => {
    event.preventDefault();
    if (!labelName.trim() || busy) return;
    setBusy('create-label'); setError('');
    try {
      const data = await readResponse(await fetch('/api/tasks/labels', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ task_id: task.id, name: labelName.trim(), color: labelColor }),
      }));
      const label = data.label as Label;
      setCatalog((current) => [...current, label].sort((a, b) => a.name.localeCompare(b.name, 'zh-CN')));
      setLabelName('');
      await saveLabels([...new Set([...selectedLabelIds, label.id])]);
    } catch (failure: any) { setError(failure?.message || '创建标签失败'); }
    finally { setBusy(''); }
  };

  const createProperty = async (event: FormEvent) => {
    event.preventDefault();
    if (!propertyName.trim() || busy) return;
    const options = OPTION_PROPERTY_TYPES.has(propertyType)
      ? newOptions.filter((option) => option.name.trim()).map((option) => ({ name: option.name.trim(), color: option.color }))
      : [];
    if (OPTION_PROPERTY_TYPES.has(propertyType) && !options.length) {
      setError('单选和多选属性至少需要一个选项');
      return;
    }
    setBusy('create-property'); setError('');
    try {
      await readResponse(await fetch('/api/tasks/properties', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          task_id: task.id, name: propertyName.trim(), type: propertyType,
          description: propertyDescription.trim(),
          config: options.length ? { options } : {},
        }),
      }));
      setPropertyName(''); setPropertyDescription(''); setNewOptions([]); setPropertyType('text');
      onUpdated();
    } catch (failure: any) { setError(failure?.message || '创建属性失败'); }
    finally { setBusy(''); }
  };

  const saveProperty = async (row: TaskProperty) => {
    const id = row.definition.id;
    let value = drafts[id];
    if (row.definition.type === 'number' && value !== '') value = Number(value);
    if (row.definition.type === 'actor' && typeof value === 'string') value = value.trim();
    if (row.definition.type === 'multi_select' && !Array.isArray(value)) value = [];
    if (row.definition.type === 'multi_actor' && !Array.isArray(value)) value = [];
    const noValue = value === '' || value === undefined ||
      ((row.definition.type === 'multi_select' || row.definition.type === 'multi_actor') && Array.isArray(value) && value.length === 0);
    setBusy(`property-${id}`); setError('');
    try {
      if (noValue && row.definition.type !== 'checkbox') {
        const data = await readResponse(await fetch(`/api/tasks/${task.id}/properties/${id}`, {
          method: 'DELETE', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(withExpectedRevision({})),
        }));
        adoptRevision(data);
      } else {
        const data = await readResponse(await fetch(`/api/tasks/${task.id}/properties/${id}`, {
          method: 'PUT', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(withExpectedRevision({ value })),
        }));
        adoptRevision(data);
      }
      onUpdated();
    } catch (failure: any) { setError(failure?.message || `保存属性 ${row.definition.name} 失败`); }
    finally { setBusy(''); }
  };

  const savePropertyDefinition = async (event: FormEvent, definition: PropertyDefinition) => {
    event.preventDefault();
    if (!editingProperty || editingProperty.id !== definition.id || busy) return;
    const options = OPTION_PROPERTY_TYPES.has(definition.type)
      ? editingProperty.options.filter((option) => option.name.trim()).map((option) => ({
        ...(option.id ? { id: option.id } : {}), name: option.name.trim(), color: option.color,
      }))
      : undefined;
    if (options && !options.length) {
      setError('单选和多选属性至少需要一个选项');
      return;
    }
    setBusy(`definition-${definition.id}`); setError('');
    try {
      await readResponse(await fetch(`/api/tasks/properties/${definition.id}`, {
        method: 'PATCH', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: editingProperty.name.trim(), description: editingProperty.description.trim(),
          ...(options ? { config: { options } } : {}),
        }),
      }));
      setEditingProperty(null);
      onUpdated();
    } catch (failure: any) { setError(failure?.message || `更新属性 ${definition.name} 失败`); }
    finally { setBusy(''); }
  };

  const archiveProperty = async (definition: PropertyDefinition) => {
    setBusy(`archive-${definition.id}`); setError('');
    try {
      await readResponse(await fetch(`/api/tasks/properties/${definition.id}`, {
        method: 'PATCH', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ archived: !definition.archived }),
      }));
      onUpdated();
    } catch (failure: any) { setError(failure?.message || '更新属性状态失败'); }
    finally { setBusy(''); }
  };

  const updateDraft = (id: number, value: any) => setDrafts((current) => ({ ...current, [id]: value }));
  const updateNewOption = (index: number, patch: Partial<PropertyOption>) => setNewOptions((current) => current.map((option, i) => i === index ? { ...option, ...patch } : option));
  const updateEditOption = (index: number, patch: Partial<PropertyOption>) => setEditingProperty((current) => current && ({
    ...current, options: current.options.map((option, i) => i === index ? { ...option, ...patch } : option),
  }));

  const renderOptionDrafts = (options: PropertyOption[], updateOption: (index: number, patch: Partial<PropertyOption>) => void,
    removeOption: (index: number) => void, propertyLabel?: string) => options.map((option, index) => {
      const nameLabel = propertyLabel ? `属性选项名称 ${propertyLabel} ${index + 1}` : `新属性选项名称 ${index + 1}`;
      const colorLabel = propertyLabel ? `属性选项颜色 ${propertyLabel} ${index + 1}` : `新属性选项颜色 ${index + 1}`;
      return <div className="task-metadata-option-editor" key={option.id || `new-${index}`}>
        <input className="input" aria-label={nameLabel} maxLength={32}
          value={option.name} onChange={(event) => updateOption(index, { name: event.target.value })} placeholder={uiText('选项名称', 'Option name')} />
        <input aria-label={colorLabel} type="color" value={option.color || DEFAULT_COLOR}
          onChange={(event) => updateOption(index, { color: event.target.value })} />
        <button type="button" className="btn btn-sm btn-ghost" aria-label={`${propertyLabel ? `删除属性选项 ${propertyLabel}` : '删除新属性选项'} ${index + 1}`}
          disabled={options.length <= 1} onClick={() => removeOption(index)}>{uiText('删除', 'Delete')}</button>
      </div>;
    });

  const renderActorPicker = (row: TaskProperty, value: unknown, disabled: boolean) => {
    const definition = row.definition;
    const groups = actorGroups;
    const selected = Array.isArray(value) ? value.map(String) : typeof value === 'string' && value ? [value] : [];
    const atCapacity = definition.type === 'multi_actor' && selected.length >= MAX_PROPERTY_ACTORS;
    const knownKeys = new Set(groups.flatMap((group) => group.choices.map((choice) => choice.key)));
    const unknown = selected.filter((key) => !knownKeys.has(key));

    if (definition.type === 'actor') {
      const current = typeof value === 'string' ? value : '';
      return <select className="input" aria-label={`自定义属性 ${definition.name}`} value={current} disabled={disabled}
        onChange={(event) => updateDraft(definition.id, event.target.value)}>
        <option value="">{uiText('未设置', 'Not set')}</option>
        {unknown.map((key) => <option key={key} value={key}>{uiText('当前值 ·', 'Current value ·')} {actorDisplayName(key, groups)}</option>)}
        {groups.map((group) => group.choices.length > 0 && <optgroup key={group.kind} label={group.label}>
          {group.choices.map((choice) => <option key={choice.key} value={choice.key}>{choice.name}</option>)}
        </optgroup>)}
      </select>;
    }

    return <fieldset className="task-metadata-actor-options" disabled={disabled} aria-label={`自定义属性 ${definition.name}`}>
      {unknown.length > 0 && <div className="task-metadata-actor-group"><strong>{uiText('当前值（目录中不可用）', 'Current value (unavailable)')}</strong>
        {unknown.map((key) => <label key={key}><input type="checkbox" aria-label={`选择属性其他 ${actorDisplayName(key, groups)}`}
          checked={selected.includes(key)} onChange={(event) => updateDraft(definition.id, event.target.checked
            ? [...selected, key] : selected.filter((item) => item !== key))} />{actorDisplayName(key, groups)}</label>)}
      </div>}
      {groups.map((group) => group.choices.length > 0 && <div className="task-metadata-actor-group" key={group.kind}>
        <strong>{group.label}</strong>
        {group.choices.map((choice) => <label key={choice.key}>
          <input type="checkbox" aria-label={`选择属性 ${group.label} ${choice.name}`} checked={selected.includes(choice.key)}
            disabled={disabled || (atCapacity && !selected.includes(choice.key))}
            onChange={(event) => updateDraft(definition.id, event.target.checked
              ? [...selected, choice.key] : selected.filter((item) => item !== choice.key))} />
          {choice.name}
        </label>)}
      </div>)}
      {groups.every((group) => group.choices.length === 0) && unknown.length === 0 && <span className="task-property-muted">没有可选成员、Agent 或团队</span>}
    </fieldset>;
  };

  const renderEditor = (row: TaskProperty) => {
    const definition = row.definition;
    const value = drafts[definition.id] ?? initialPropertyValue(row);
    if (definition.archived) return <span className="task-metadata-readonly">{archivedValueDisplay(row, actorGroups)}</span>;
    const common = { disabled: !canManageTask || busy === `property-${definition.id}` };
    const options = definition.config?.options || [];
    if (definition.type === 'checkbox') {
      return <label className="task-metadata-check"><input aria-label={`自定义属性 ${definition.name}`} type="checkbox" checked={Boolean(value)} {...common}
        onChange={(event) => updateDraft(definition.id, event.target.checked)} /> {uiText('是', 'Yes')}</label>;
    }
    if (definition.type === 'select') {
      const hasCurrent = options.some((option) => option.id === value);
      return <select className="input" aria-label={`自定义属性 ${definition.name}`} value={String(value || '')} {...common}
        onChange={(event) => updateDraft(definition.id, event.target.value)}>
        <option value="">{uiText('未设置', 'Not set')}</option>
        {!hasCurrent && value && <option value={String(value)}>{uiText('当前值 ·', 'Current value ·')} {String(value)}</option>}
        {options.map((option) => <option key={option.id} value={option.id}>{option.name}</option>)}
      </select>;
    }
    if (definition.type === 'multi_select') {
      const selected = Array.isArray(value) ? value : [];
      const currentIds = new Set(options.map((option) => option.id));
      const missing = selected.filter((id: string) => !currentIds.has(id));
      return <select className="input" multiple aria-label={`自定义属性 ${definition.name}`} value={selected} {...common}
        onChange={(event) => updateDraft(definition.id, Array.from(event.target.selectedOptions, (option) => option.value))}>
        {missing.map((id: string) => <option key={id} value={id}>{uiText('当前值 ·', 'Current value ·')} {id}</option>)}
        {options.map((option) => <option key={option.id} value={option.id}>{option.name}</option>)}
      </select>;
    }
    if (definition.type === 'actor' || definition.type === 'multi_actor') return renderActorPicker(row, value, common.disabled);

    const inputType = definition.type === 'number' ? 'number'
      : definition.type === 'date' ? 'date'
        : definition.type === 'url' ? 'url' : 'text';
    return <input className="input" aria-label={`自定义属性 ${definition.name}`} type={inputType}
      value={Array.isArray(value) ? value.join(', ') : String(value ?? '')} {...common}
      onChange={(event) => updateDraft(definition.id, event.target.value)} />;
  };

  return (
    <section className="task-properties-card task-metadata-panel" aria-label={uiText('任务标签与自定义属性', 'Task labels and custom properties')}>
      <header className="task-metadata-heading">
        <div><h2>{uiText('标签与自定义属性', 'Labels and custom properties')}</h2><p>标签和字段按项目、团队或个人任务范围共享</p></div>
        <span className="chip mono">{labels.length} {uiText('标签 ·', 'Labels ·')} {properties.length} {uiText('字段', 'Field')}</span>
      </header>
      {error && <p className="task-metadata-error" role="alert">{error}</p>}

      <div className="task-metadata-section">
        <div className="task-metadata-section-title"><strong>{uiText('标签', 'Labels')}</strong><span>{labels.length} {uiText('个已关联', 'linked')}</span></div>
        <div className="task-metadata-chip-list" aria-label={uiText('已关联标签', 'Linked labels')}>
          {labels.length ? labels.map((label) => <span key={label.id} className="task-metadata-chip"
            style={{ '--task-label-color': label.color } as React.CSSProperties}>{label.name}</span>)
            : <span className="task-property-muted">{uiText('尚未添加标签', 'No labels yet')}</span>}
        </div>
        {canManageTask && <fieldset className="task-metadata-picker" disabled={busy === 'labels'}>
          <legend>{uiText('选择任务标签', 'Select task labels')}</legend>
          {catalog.length ? <div className="task-metadata-options">{catalog.map((label) => <label key={label.id}>
            <input type="checkbox" aria-label={`选择标签 ${label.name}`} checked={selectedLabelIds.includes(label.id)}
              onChange={(event) => setSelectedLabelIds((current) => event.target.checked
                ? [...current, label.id] : current.filter((id) => id !== label.id))} />
            <span className="task-metadata-swatch" style={{ backgroundColor: label.color }} />{label.name}
          </label>)}</div> : <p className="task-property-muted">{uiText('当前范围还没有标签目录', 'No labels in this scope')}</p>}
          {catalog.length > 0 && <button type="button" className="btn btn-sm btn-ghost"
            disabled={busy === 'labels'} onClick={() => void saveLabels()}>{busy === 'labels' ? uiText('保存中…', 'Saving…') : uiText('保存标签', 'Save label')}</button>}
        </fieldset>}
        {canManageCatalog && <form className="task-metadata-create" aria-label={uiText('创建标签', 'Create label')} onSubmit={(event) => void createLabel(event)}>
          <input className="input" aria-label={uiText('新标签名称', 'New label name')} maxLength={32} placeholder={uiText('新标签名称', 'New label name')}
            value={labelName} onChange={(event) => setLabelName(event.target.value)} />
          <input aria-label={uiText('新标签颜色', 'New label color')} type="color" value={labelColor} onChange={(event) => setLabelColor(event.target.value)} />
          <button className="btn btn-sm" type="submit" disabled={!labelName.trim() || busy !== ''}>{uiText('创建标签', 'Create label')}</button>
        </form>}
      </div>

      <div className="task-metadata-section">
        <div className="task-metadata-section-title"><strong>{uiText('自定义属性', 'Custom properties')}</strong><span>{uiText('保留归档字段的历史值', 'Keep archived field values')}</span></div>
        {properties.length ? <dl className="task-metadata-property-list">{properties.map((row) => {
          const definition = row.definition;
          const isEditing = editingProperty?.id === definition.id && !definition.archived;
          return <div key={definition.id}>
            <dt>{definition.name}{definition.archived && <span className="chip">{uiText('已归档', 'Archived')}</span>}
              {definition.description && <small>{definition.description}</small>}</dt>
            <dd>{renderEditor(row)}
              {canManageTask && !definition.archived && <button type="button" className="btn btn-sm btn-ghost"
                disabled={busy === `property-${definition.id}`} onClick={() => void saveProperty(row)}>
                {busy === `property-${definition.id}` ? uiText('保存中…', 'Saving…') : `保存属性 ${definition.name}`}
              </button>}
              {canManageCatalog && !definition.archived && <button type="button" className="btn btn-sm btn-ghost"
                disabled={busy === `definition-${definition.id}`} onClick={() => setEditingProperty({
                  id: definition.id, name: definition.name, description: definition.description || '', options: optionsFromDefinition(definition),
                })}>{uiText('编辑属性', 'Edit property')} {definition.name}</button>}
              {canManageCatalog && <button type="button" className="btn btn-sm btn-ghost"
                disabled={busy === `archive-${definition.id}`} onClick={() => void archiveProperty(definition)}>
                {definition.archived ? uiText('恢复属性', 'Restore property') : uiText('归档属性', 'Archive property')}
              </button>}
            </dd>
            {isEditing && editingProperty && <form className="task-metadata-definition-editor" aria-label={`编辑属性定义 ${definition.name}`}
              onSubmit={(event) => void savePropertyDefinition(event, definition)}>
              <input className="input" aria-label={`属性名称 ${definition.name}`} maxLength={32} value={editingProperty.name}
                onChange={(event) => setEditingProperty((current) => current && ({ ...current, name: event.target.value }))} />
              <textarea className="input" aria-label={`属性描述 ${definition.name}`} maxLength={500} rows={2}
                value={editingProperty.description} onChange={(event) => setEditingProperty((current) => current && ({ ...current, description: event.target.value }))} />
              {OPTION_PROPERTY_TYPES.has(definition.type) && <div className="task-metadata-option-editor-list">
                {renderOptionDrafts(editingProperty.options, updateEditOption,
                  (index) => setEditingProperty((current) => current && ({ ...current, options: current.options.filter((_, optionIndex) => optionIndex !== index) })), definition.name)}
                <button type="button" className="btn btn-sm btn-ghost" aria-label={`添加属性选项 ${definition.name}`}
                  onClick={() => setEditingProperty((current) => current && ({ ...current,
                    options: [...current.options, { name: '', color: DEFAULT_COLOR }],
                  }))}>{uiText('添加选项', 'Add option')}</button>
              </div>}
              <div className="task-metadata-definition-actions">
                <button className="btn btn-sm" type="submit" disabled={!editingProperty.name.trim() || busy !== ''}>{uiText('保存属性定义', 'Save property definition')} {definition.name}</button>
                <button type="button" className="btn btn-sm btn-ghost" disabled={busy !== ''} onClick={() => setEditingProperty(null)}>{uiText('取消编辑', 'Cancel edit')}</button>
              </div>
            </form>}
          </div>;
        })}</dl> : <p className="task-property-muted">{uiText('当前范围还没有自定义属性', 'No custom properties in this scope')}</p>}
        {canManageCatalog && <form className="task-metadata-create task-metadata-property-create" aria-label={uiText('创建自定义属性', 'Create custom property')} onSubmit={(event) => void createProperty(event)}>
          <input className="input" aria-label={uiText('新属性名称', 'New property name')} maxLength={32} placeholder={uiText('新属性名称', 'New property name')}
            value={propertyName} onChange={(event) => setPropertyName(event.target.value)} />
          <select className="input" aria-label={uiText('新属性类型', 'Property type')} value={propertyType} onChange={(event) => {
            const nextType = event.target.value;
            setPropertyType(nextType);
            if (OPTION_PROPERTY_TYPES.has(nextType) && newOptions.length === 0) setNewOptions([{ name: '', color: DEFAULT_COLOR }]);
          }}>
            <option value="text">{uiText('文本', 'Text')}</option><option value="number">{uiText('数字', 'Number')}</option><option value="select">{uiText('单选', 'Single select')}</option>
            <option value="multi_select">{uiText('多选', 'Multi-select')}</option><option value="date">{uiText('日期', 'Date')}</option><option value="checkbox">{uiText('复选框', 'Checkbox')}</option>
            <option value="url">{uiText('网址', 'URL')}</option><option value="actor">{uiText('成员', 'Members')}</option><option value="multi_actor">{uiText('多成员', 'Multiple members')}</option>
          </select>
          <textarea className="input" aria-label={uiText('新属性描述', 'New property description')} maxLength={500} rows={2} placeholder={uiText('属性说明（可选）', 'Property description (optional)')}
            value={propertyDescription} onChange={(event) => setPropertyDescription(event.target.value)} />
          {OPTION_PROPERTY_TYPES.has(propertyType) && <div className="task-metadata-option-editor-list">
            {renderOptionDrafts(newOptions, updateNewOption,
              (index) => setNewOptions((current) => current.filter((_, optionIndex) => optionIndex !== index)))}
            <button type="button" className="btn btn-sm btn-ghost" aria-label={uiText('添加属性选项', 'Add property option')}
              onClick={() => setNewOptions((current) => [...current, { name: '', color: DEFAULT_COLOR }])}>{uiText('添加选项', 'Add option')}</button>
          </div>}
          <button className="btn btn-sm" type="submit" disabled={!propertyName.trim() || busy !== ''}>{uiText('创建属性', 'Create property')}</button>
        </form>}
      </div>
    </section>
  );
}
