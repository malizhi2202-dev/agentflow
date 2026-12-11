/** API DateTime values without an offset use the database's UTC convention. */
export function utcTimestamp(value: string): Date {
  return new Date(/(?:Z|[+-]\d{2}:?\d{2})$/i.test(value) ? value : `${value}Z`);
}
