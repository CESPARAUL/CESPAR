// Time-axis ticks for the magnetometer charts. Points are drawn evenly by
// index, so each tick is placed at the first point at or after a round
// UTC time (every hour for a day; wider steps for longer ranges).

const HOUR = 3600_000;
const STEPS_HOURS = [1, 2, 3, 6, 12, 24, 48, 24 * 7, 24 * 14, 24 * 30, 24 * 91];

export type TimeTick = { index: number; label: string; major: boolean };

export function timeTicks(timestamps: string[], maxTicks: number): TimeTick[] {
  if (timestamps.length < 2) return [];
  const times = timestamps.map((t) => Date.parse(t));
  const first = times[0];
  const last = times[times.length - 1];
  const spanHours = (last - first) / HOUR;
  const step = STEPS_HOURS.find((h) => spanHours / h <= maxTicks) ?? STEPS_HOURS[STEPS_HOURS.length - 1];
  const stepMs = step * HOUR;
  const daily = step >= 24;

  const ticks: TimeTick[] = [];
  let index = 0;
  for (let t = Math.ceil(first / stepMs) * stepMs; t <= last; t += stepMs) {
    while (index < times.length - 1 && times[index] < t) index++;
    // Skip a round time that falls in a gap in the data.
    if (times[index] - t >= stepMs) continue;
    if (ticks.length && ticks[ticks.length - 1].index === index) continue;
    const d = new Date(t);
    const midnight = d.getUTCHours() === 0;
    ticks.push({
      index,
      major: midnight,
      label: daily || midnight
        ? d.toLocaleDateString(undefined, { day: "numeric", month: "short", timeZone: "UTC" })
        : `${String(d.getUTCHours()).padStart(2, "0")}:00`,
    });
  }
  return ticks;
}
