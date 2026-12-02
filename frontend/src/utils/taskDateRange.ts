export type TaskDateField = 'created_at' | 'updated_at';

export interface TaskDateFilter {
  field: TaskDateField;
  from: string;
  to: string;
}

function parseLocalDate(value: string): Date | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (!match) return null;
  const date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
  if (date.getFullYear() !== Number(match[1]) || date.getMonth() !== Number(match[2]) - 1
    || date.getDate() !== Number(match[3])) return null;
  return date;
}

export function localDateInputValue(date: Date): string {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}

/** Calendar dates are inclusive in the UI; the API receives a half-open UTC interval. */
export function taskDateFilterToApi(filter: TaskDateFilter | null | undefined): {
  dateField: TaskDateField; dateStart: string; dateEnd: string;
} | null {
  if (!filter?.from || !filter.to) return null;
  const start = parseLocalDate(filter.from);
  const lastDay = parseLocalDate(filter.to);
  if (!start || !lastDay || start > lastDay) return null;
  const end = new Date(lastDay.getFullYear(), lastDay.getMonth(), lastDay.getDate() + 1);
  return { dateField: filter.field, dateStart: start.toISOString(), dateEnd: end.toISOString() };
}

export function taskDatePreset(days: number, now = new Date()): Pick<TaskDateFilter, 'from' | 'to'> {
  const end = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const start = new Date(end.getFullYear(), end.getMonth(), end.getDate() - Math.max(1, days) + 1);
  return { from: localDateInputValue(start), to: localDateInputValue(end) };
}
