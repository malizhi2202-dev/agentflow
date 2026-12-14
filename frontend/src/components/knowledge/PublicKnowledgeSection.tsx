import { useTranslation } from '../../language';
import { PUBLIC_CATEGORIES } from './policy';

export default function PublicKnowledgeSection() {
  const uiText = useTranslation();
  return (
    <div className="card card-pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div className="section-header" style={{ margin: 0 }}>
        <span className="section-title">{uiText('公共知识分类', 'Public knowledge categories')}</span>
        <span className="pill pill-neutral">全局只读 · 平台管理员维护</span>
      </div>
      <div className="table-wrap">
        <table className="clean-table" aria-label="公共知识四分类">
          <thead>
            <tr>
              <th scope="col">{uiText('分类', 'Category')}</th>
              <th scope="col">{uiText('适用范围', 'Scope')}</th>
              <th scope="col">{uiText('维护者', 'Maintainer')}</th>
              <th scope="col">{uiText('标签', 'Labels')}</th>
              <th scope="col">{uiText('说明', 'Description')}</th>
            </tr>
          </thead>
          <tbody>
            {PUBLIC_CATEGORIES.map((c) => (
              <tr key={c.name}>
                <td style={{ fontWeight: 600, whiteSpace: 'nowrap' }}>{c.name}</td>
                <td style={{ whiteSpace: 'nowrap' }}>{c.readScope}</td>
                <td style={{ whiteSpace: 'nowrap' }}>{c.maintainer}</td>
                <td><span className="pill pill-neutral">{c.tags}</span></td>
                <td><span className="cell-clamp secondary" style={{ fontSize: 12 }} title={c.note}>{c.note}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
