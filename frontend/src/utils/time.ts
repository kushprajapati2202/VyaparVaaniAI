/** The API stores UTC but serialises naive timestamps (no "Z"). Browsers parse those as local time,
 *  which shifted every time on screen by the UTC offset (5h30m in India). Treat them as UTC. */
export function serverDate(value: string): Date {
  const hasZone = /([zZ]|[+-]\d{2}:?\d{2})$/.test(value);
  return new Date(hasZone ? value : `${value}Z`);
}

export function serverTime(value: string, opts: Intl.DateTimeFormatOptions = { hour: '2-digit', minute: '2-digit' }): string {
  return serverDate(value).toLocaleTimeString([], opts);
}
