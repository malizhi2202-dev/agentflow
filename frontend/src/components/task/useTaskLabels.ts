import { useTranslation } from '../../language';
import { TASK_PRIORITY_LABEL, TRIAGE_LABEL } from './axis';

export function useTaskLabels() {
  const t = useTranslation();
  return {
    priorityLabels: {
      urgent: t(TASK_PRIORITY_LABEL.urgent, 'Urgent'),
      high: t(TASK_PRIORITY_LABEL.high, 'High'),
      medium: t(TASK_PRIORITY_LABEL.medium, 'Medium'),
      low: t(TASK_PRIORITY_LABEL.low, 'Low'),
      none: t(TASK_PRIORITY_LABEL.none, 'No priority'),
    },
    triageLabels: {
      needs_triage: t(TRIAGE_LABEL.needs_triage, 'Pending'),
      triaged: t(TRIAGE_LABEL.triaged, 'Accepted'),
    },
  };
}
