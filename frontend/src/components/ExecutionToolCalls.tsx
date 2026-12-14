import { useTranslation } from '../language';
import ReadableContent from './ui/ReadableContent';
import { CheckCircle2, ChevronRight, CircleHelp, Clock3, XCircle } from 'lucide-react';
import '../styles/execution-tools.css';

export type ExecutionToolCall = {
  id?: string; name: string; arguments?: unknown; result?: unknown; status?: string;
};

const names: Record<string, string> = {
  list_projects: '查找项目', get_project: '读取项目', create_project: '创建项目',
  list_tasks: '查找任务', get_task: '读取任务', create_task: '创建任务', assign_task: '指派任务',
  set_task_status: '更新任务状态', comment_task: '追加评论',
  list_agents: '查找 Agent', create_agent: '创建 Agent', list_teams: '查找团队',
  list_tools: '查找工具', list_mcp_tools: '发现 MCP 工具', call_mcp_tool: '调用 MCP 工具',
  read_skill_file: '读取技能文件', list_knowledge: '查找资料', list_scenes: '查找场景', invoke_scene: '调用场景',
};
const states = {
  succeeded: { label: '成功', Icon: CheckCircle2 },
  error: { label: '失败', Icon: XCircle },
  pending_approval: { label: '待审批', Icon: Clock3 },
  unknown: { label: '状态未知', Icon: CircleHelp },
};
const format = (value: unknown) => typeof value === 'string' ? value : JSON.stringify(value ?? null, null, 2);

function ToolValue({ value, errorShown = false }: { value: unknown; errorShown?: boolean }) {
  const text = format(value);
  if (errorShown && value && typeof value === 'object' && Object.keys(value).length === 1) {
    return <div className="af-fields"><details><summary>查看原始数据</summary><pre>{text}</pre></details></div>;
  }
  return <ReadableContent content={text}><pre>{text}</pre></ReadableContent>;
}

export default function ExecutionToolCalls({ calls }: { calls?: ExecutionToolCall[] }) {
  const uiText = useTranslation();
  if (!calls?.length) return null;
  return <ol className="execution-tool-list" aria-label="工具调用">
    {calls.map((call, index) => {
      const state = call.status && call.status in states ? call.status as keyof typeof states : 'unknown';
      const { label, Icon } = states[state];
      const error = call.result && typeof call.result === 'object' && 'error' in call.result ? call.result.error : null;
      return <li className={`execution-tool-call is-${state}`} key={call.id || `${call.name}-${index}`}>
        <details>
          <summary>
            <span className="execution-tool-number">{index + 1}</span>
            <span className="execution-tool-name"><strong>{names[call.name] || call.name}</strong><small>{call.name}</small></span>
            <span className="execution-tool-state"><Icon size={12} aria-hidden="true" />{label}</span>
            <ChevronRight size={13} className="execution-tool-chevron" aria-hidden="true" />
          </summary>
          <div className="execution-tool-data">
            {call.id && <span className="execution-tool-id">调用标识 · {call.id}</span>}
            <div><h4>{uiText('输入参数', 'Input parameters')}</h4><ToolValue value={call.arguments} /></div>
            <div><h4>{uiText('返回结果', 'Return value')}</h4><ToolValue value={call.result} errorShown={typeof error === 'string'} /></div>
          </div>
        </details>
        {typeof error === 'string' && <p className="execution-tool-error">{error}</p>}
      </li>;
    })}
  </ol>;
}
