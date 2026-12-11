export function modelSourceLabel(source?: string | null) {
  return ({ requested: '请求配置（非运行时确认）', runtime: '运行时上报', response: '模型响应上报' } as Record<string, string>)[source || ''] || '来源未上报';
}
