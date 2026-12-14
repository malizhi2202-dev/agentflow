import { useTranslation } from '../../language';
import ReadableContent from './ReadableContent';
import { useState } from 'react';

export default function ExpandableText({ content }: { content: string }) {
  const uiText = useTranslation();
  const [expanded, setExpanded] = useState(false);
  const preview = content.trim().replace(/\s+/g, ' ');
  const long = preview.length > 110 || content.split('\n').length > 5;
  return (
    <ReadableContent content={content}><div className="flow-brief">
      {expanded || !long ? content : preview.slice(0, 110) + '…'}
      {long && <button className="btn btn-soft btn-sm" aria-expanded={expanded}
        onClick={() => setExpanded(value => !value)}>{expanded ? uiText('收起', 'Collapse') : uiText('展开全文', 'Read more')}</button>}
    </div></ReadableContent>
  );
}
