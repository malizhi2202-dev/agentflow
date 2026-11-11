/**
 * §1 公共知识：全局只读 · 平台管理员维护 · 四分类（公司规范 / API 契约 / 安全基线 / 入职引导）。
 *
 * 表里列的是**分类口径**而不是文档行：后端没有公共知识表/端点，摆几行示例文档
 * （规范.pdf / api-schema.json…）就变成了伪造数据。所以「文档 / 版本 / Chunks / 挂载 Agent」
 * 这些原型列在这里不出现，改为写清「分类 + 读范围 + 维护者 + 写入路径」。
 */
import { Section } from '../agent-config/Section';
import { PUBLIC_CATEGORIES } from './policy';

export default function PublicKnowledgeSection() {
  return (
    <Section
      id="sec1"
      no={0}
      title="公共知识分类"
      extra={<span className="chip">全局只读</span>}
    >
      <div style={{ overflowX: 'auto' }}>
        <table className="tbl compact" aria-label="公共知识四分类">
          <thead>
            <tr>
              <th scope="col">分类</th>
              <th scope="col">适用范围</th>
              <th scope="col">维护者</th>
              <th scope="col">标签</th>
              <th scope="col">说明</th>
            </tr>
          </thead>
          <tbody>
            {PUBLIC_CATEGORIES.map((c) => (
              <tr key={c.name}>
                <td style={{ fontWeight: 600 }}>{c.name}</td>
                <td>{c.readScope}</td>
                <td>{c.maintainer}</td>
                <td><span className="chip">{c.tags}</span></td>
                <td style={{ color: 'var(--text-secondary)' }}>{c.note}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

    </Section>
  );
}
