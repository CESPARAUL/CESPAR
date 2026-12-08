"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { CalendarDays, Check, Clock, CloudRain, Download, Droplets, Gauge, Hourglass, Loader2, Moon, Sun, Thermometer, Wind, XCircle } from "lucide-react";
import { Container } from "@/components/ui/Container";
import { Button } from "@/components/ui/Button";
import { inputClasses, FormField } from "@/components/ui/FormField";
import { StarField } from "@/components/ui/StarField";
import { WeatherChart, compass } from "@/components/weather/WeatherChart";
import { useAuth } from "@/lib/auth-context";
import { api, ApiError, API_BASE_URL } from "@/lib/api";
import type { Dataset, DataRequest, WeatherLatest, WeatherPoint, WeatherStatus } from "@/types";

const SLUG = "weather-station";
type Theme = "dark" | "light";
type Resolution = "reading" | "hour" | "day";
const THEME_STORAGE_KEY = "cespar_mag_theme"; // shared with the magnetometer page
const RESOLUTION_LABEL: Record<Resolution, string> = { reading: "5-min", hour: "Hour", day: "Day" };
const DAY_CHIPS = 14;

const isoDate = (d: Date) => d.toISOString().slice(0, 10);
const dayLabel = (date: string) =>
  new Date(`${date}T12:00:00Z`).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
const utcTime = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "UTC" }) + " UTC";

function timeAgo(iso: string) {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 3600) return `${Math.max(1, Math.floor(s / 60))}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return null;
}

function summary(points: WeatherPoint[]) {
  const vals = (k: keyof WeatherPoint) => points.map((p) => p[k]).filter((v): v is number => typeof v === "number");
  const hi = vals("tempMaxC"), lo = vals("tempMinC"), hum = vals("humidity"), gust = vals("gustMs"), rain = vals("rainMm");
  return {
    hi: hi.length ? Math.max(...hi) : null,
    lo: lo.length ? Math.min(...lo) : null,
    rain: rain.reduce((a, b) => a + b, 0),
    gust: gust.length ? Math.max(...gust) : null,
    humidity: hum.length ? hum.reduce((a, b) => a + b, 0) / hum.length : null,
  };
}

export default function WeatherPage() {
  const { user, token, loading } = useAuth();
  const [theme, setTheme] = useState<Theme>("dark");
  useEffect(() => {
    const stored = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (stored === "light" || stored === "dark") setTheme(stored);
  }, []);
  useEffect(() => window.localStorage.setItem(THEME_STORAGE_KEY, theme), [theme]);

  const [dataset, setDataset] = useState<Dataset | null>(null);
  const [myRequest, setMyRequest] = useState<DataRequest | null>(null);
  const [checkingAccess, setCheckingAccess] = useState(true);
  const [status, setStatus] = useState<WeatherStatus | null>(null);
  const [day, setDay] = useState<string | null>(null);
  const [allData, setAllData] = useState(false);
  const [resolution, setResolution] = useState<Resolution>("reading");
  const [latest, setLatest] = useState<WeatherLatest | null>(null);
  const [loadingChart, setLoadingChart] = useState(false);
  const [chartError, setChartError] = useState<string | null>(null);
  const [retry, setRetry] = useState(0);
  const [rangePreview, setRangePreview] = useState<WeatherLatest | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [rangeError, setRangeError] = useState<string | null>(null);
  const [fromDate, setFromDate] = useState(() => isoDate(new Date(Date.now() - 7 * 86400_000)));
  const [toDate, setToDate] = useState(() => isoDate(new Date()));
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState<string | null>(null);

  useEffect(() => {
    api.get<{ dataset: Dataset }>(`/datasets/${SLUG}`).then((r) => setDataset(r.dataset)).catch(() => {});
  }, []);
  useEffect(() => {
    if (!token) { setCheckingAccess(false); return; }
    api.get<{ requests: DataRequest[] }>("/requests/me", token)
      .then((r) => setMyRequest(r.requests.find((x) => x.dataset.slug === SLUG) ?? null))
      .finally(() => setCheckingAccess(false));
  }, [token]);
  useEffect(() => {
    if (!token) return;
    api.get<WeatherStatus>("/weather/status", token).then((r) => {
      setStatus(r);
      const newest = r.days?.[0];
      if (newest) {
        setDay((d) => d ?? newest.date);
        setFromDate(newest.date);
        setToDate(newest.date);
      }
    }).catch(() => {});
  }, [token]);

  const isAdmin = user?.role === "ADMIN";
  const hasAccess = isAdmin || myRequest?.status === "APPROVED" || myRequest?.status === "FULFILLED";

  useEffect(() => {
    if (!token || !hasAccess || (!day && !allData)) return;
    setLoadingChart(true);
    setChartError(null);
    api.get<WeatherLatest>(`/weather/latest?${allData ? "all=1" : `day=${day}`}&resolution=${resolution}`, token)
      .then(setLatest)
      .catch((e) => setChartError(e instanceof ApiError ? e.message : "Could not load chart data."))
      .finally(() => setLoadingChart(false));
  }, [token, hasAccess, day, allData, resolution, retry]);

  const previewRange = useCallback(async () => {
    if (!token) return;
    setPreviewing(true);
    setRangeError(null);
    try {
      setRangePreview(await api.get<WeatherLatest>(`/weather/latest?from=${fromDate}&to=${toDate}&resolution=${resolution}`, token));
    } catch (e) {
      setRangePreview(null);
      setRangeError(e instanceof ApiError ? e.message : "Could not preview this range.");
    } finally {
      setPreviewing(false);
    }
  }, [token, fromDate, toDate, resolution]);

  const download = useCallback(async () => {
    if (!token) return;
    setDownloading(true);
    setDownloadError(null);
    try {
      const res = await fetch(`${API_BASE_URL}/weather/download?from=${fromDate}&to=${toDate}`, { headers: { Authorization: `Bearer ${token}` } });
      if (!res.ok) throw new Error((await res.json().catch(() => null))?.message ?? "Download failed.");
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement("a");
      a.href = url;
      a.download = `cespar_weather_${fromDate}_${toDate}.csv`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (e) {
      setDownloadError(e instanceof Error ? e.message : "Download failed.");
    } finally {
      setDownloading(false);
    }
  }, [token, fromDate, toDate]);

  const chart = rangePreview ?? latest;
  const points = useMemo(() => chart?.points ?? [], [chart]);
  const stats = useMemo(() => summary(points), [points]);
  const dark = theme === "dark";
  const colors = {
    temp: "var(--color-cespar-red)",
    band: dark ? "#f87171" : "#dc2626",
    humidity: dark ? "#6ee7b7" : "#0d9488",
    pressure: dark ? "#93a4ff" : "#3647b8",
    rain: dark ? "#60a5fa" : "#2563eb",
    wind: dark ? "#facc15" : "#b45309",
    gust: dark ? "rgba(250,204,21,0.45)" : "rgba(180,83,9,0.45)",
  };

  return (
    <section className="mag-scope relative overflow-hidden bg-[var(--mag-bg)] py-16 sm:py-20" data-theme={theme}>
      {dark && <StarField className="pointer-events-none absolute inset-0 h-full w-full opacity-60" />}
      <Container className="relative">
        <div className="flex items-start justify-between gap-4">
          <div className="max-w-2xl">
            <span className="label-mono inline-flex items-center gap-2 text-[11px] text-cespar-red-light">
              <span className="h-1.5 w-1.5 rounded-full bg-cespar-red" />
              Live Data
            </span>
            <h2 className="mt-3 font-display text-3xl font-bold tracking-tight text-[var(--mag-text-primary)] sm:text-4xl">Weather Station</h2>
            <p className="mt-4 text-base leading-relaxed text-[var(--mag-text-secondary)]">
              Temperature, humidity, pressure, rainfall and wind from the CESPAR Davis weather station at Anchor University Lagos, recorded every 5 minutes.
            </p>
          </div>
          <ThemeToggle theme={theme} onChange={setTheme} />
        </div>

        {loading || checkingAccess ? (
          <LoadingSteps steps={[{ label: "Verifying your session", done: !loading }, { label: "Checking data access", done: !loading && !checkingAccess }]} />
        ) : !user ? (
          <SignInPrompt />
        ) : !hasAccess ? (
          <AccessGate dataset={dataset} request={myRequest} status={status} token={token} theme={theme} />
        ) : (
          <div className="mt-10 flex flex-col gap-8">
            <StatusBar status={status} />

            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <h3 className="font-display text-lg font-bold text-[var(--mag-text-primary)]">
                  {rangePreview ? "Custom range" : allData ? "All data" : day ? dayLabel(day) : "Station day"}
                </h3>
                {chart?.start && chart?.end && (
                  <p className="mt-0.5 text-xs text-[var(--mag-text-faint)]">{utcTime(chart.start)} – {utcTime(chart.end)}</p>
                )}
              </div>
              <div className="inline-flex max-w-full flex-wrap gap-1 rounded-2xl border border-[var(--mag-panel-border)] bg-[var(--mag-card-bg)] p-1">
                {isAdmin && (status?.days?.length ?? 0) > 0 && (
                  <Chip on={allData && !rangePreview} onClick={() => {
                    setAllData(true);
                    setRangePreview(null);
                    setResolution((r) => (r === "reading" ? "day" : r));
                    if (status?.days.length) {
                      setFromDate(status.days[status.days.length - 1].date);
                      setToDate(status.days[0].date);
                    }
                  }}>All</Chip>
                )}
                {(status?.days ?? []).slice(0, DAY_CHIPS).map((d) => (
                  <Chip key={d.date} on={day === d.date && !allData && !rangePreview} onClick={() => {
                    setAllData(false);
                    setDay(d.date);
                    setRangePreview(null);
                    setFromDate(d.date);
                    setToDate(d.date);
                    setResolution((r) => (r === "day" ? "reading" : r));
                  }}>{dayLabel(d.date)}</Chip>
                ))}
              </div>
            </div>

            {chartError ? (
              <div className="rounded-lg border border-cespar-red/30 bg-cespar-red/10 px-3.5 py-2.5 text-sm text-cespar-red-light">
                <p>{chartError}</p>
                <button onClick={() => setRetry((c) => c + 1)} className="mt-2 font-medium underline underline-offset-2">Retry</button>
              </div>
            ) : loadingChart ? (
              <ChartSkeleton />
            ) : (
              <>
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
                  <Stat icon={Thermometer} label="High" value={stats.hi == null ? "—" : `${stats.hi.toFixed(1)} °C`} />
                  <Stat icon={Thermometer} label="Low" value={stats.lo == null ? "—" : `${stats.lo.toFixed(1)} °C`} />
                  <Stat icon={CloudRain} label="Rain" value={`${stats.rain.toFixed(1)} mm`} />
                  <Stat icon={Wind} label="Top gust" value={stats.gust == null ? "—" : `${stats.gust.toFixed(1)} m/s`} />
                  <Stat icon={Droplets} label="Avg humidity" value={stats.humidity == null ? "—" : `${stats.humidity.toFixed(0)} %`} />
                </div>
                <div className="-mb-3 flex justify-end">
                  <div className="inline-flex rounded-full border border-[var(--mag-panel-border)] bg-[var(--mag-card-bg)] p-1" role="tablist" aria-label="Time resolution">
                    {(["reading", "hour", "day"] as const).map((value) => {
                      const disabled = value === "reading" && allData && !rangePreview;
                      return (
                        <button key={value} role="tab" aria-selected={resolution === value} disabled={disabled}
                          title={disabled ? "Pick a shorter range for 5-minute detail" : undefined}
                          onClick={() => { setResolution(value); setRangePreview(null); }}
                          className={`rounded-full px-3 py-1.5 text-xs font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${resolution === value ? "bg-cespar-red text-white" : "text-[var(--mag-text-secondary)] hover:text-[var(--mag-text-primary)]"}`}>
                          {RESOLUTION_LABEL[value]}
                        </button>
                      );
                    })}
                  </div>
                </div>
                <div className="grid gap-5 lg:grid-cols-2">
                  <WeatherChart points={points} theme={theme} label="Temperature" unit="°C"
                    series={[{ key: "tempC", label: "Mean", color: colors.temp }]} band={{ lo: "tempMinC", hi: "tempMaxC", color: colors.band }} />
                  <WeatherChart points={points} theme={theme} label="Rainfall" unit="mm" series={[{ key: "rainMm", label: "Rain", color: colors.rain, kind: "bars" }]} />
                  <WeatherChart points={points} theme={theme} label="Relative humidity" unit="%" series={[{ key: "humidity", label: "Humidity", color: colors.humidity }]} />
                  <WeatherChart points={points} theme={theme} label="Barometric pressure (uncalibrated)" unit="hPa" series={[{ key: "pressureHpa", label: "Pressure", color: colors.pressure }]} />
                  <WeatherChart points={points} theme={theme} label="Wind speed" unit="m/s"
                    series={[{ key: "gustMs", label: "Gust", color: colors.gust }, { key: "windMs", label: "Average", color: colors.wind }]} />
                  <WeatherChart points={points} theme={theme} label="Wind direction" unit="" fixedRange={[0, 360]}
                    note="N · E · S · W" series={[{ key: "windDirDeg", label: "Direction", color: colors.wind, kind: "dots" }]} />
                </div>
              </>
            )}
            <p className="text-xs text-[var(--mag-text-faint)]">
              Times and days are UTC (Lagos is UTC+1). Hour and day points summarise the 5-minute records: temperature,
              humidity and wind are averages, highs/lows and gusts are extremes, and rain is the total. The barometer
              hasn&apos;t been calibrated to the station&apos;s elevation yet, so pressure reads about 30 hPa high.
            </p>

            <div className="rounded-2xl border border-[var(--mag-panel-border)] bg-[var(--mag-panel-bg)] p-6">
              <div className="flex items-center gap-2.5">
                <Download className="h-5 w-5 text-cespar-red-light" />
                <h3 className="font-display text-lg font-bold text-[var(--mag-text-primary)]">Download data</h3>
              </div>
              <p className="mt-1 text-sm text-[var(--mag-text-secondary)]">
                Every 5-minute record as CSV (metric units, UTC), {isAdmin ? "any length (admin)" : "up to 90 days per request"}.
              </p>
              {downloadError && <p className="mt-4 rounded-lg border border-cespar-red/30 bg-cespar-red/10 px-3.5 py-2.5 text-sm text-cespar-red-light">{downloadError}</p>}
              <div className="mt-5 flex flex-wrap items-end gap-4">
                <FormField label="From" htmlFor="from"><input id="from" type="date" value={fromDate} onChange={(e) => setFromDate(e.target.value)} className={inputClasses} /></FormField>
                <FormField label="To" htmlFor="to"><input id="to" type="date" value={toDate} onChange={(e) => setToDate(e.target.value)} className={inputClasses} /></FormField>
                <Button onClick={previewRange} variant="outline" disabled={previewing}>
                  <CalendarDays className="h-4 w-4" />
                  {previewing ? "Loading preview…" : "Preview range"}
                </Button>
                <Button onClick={download} disabled={downloading}>
                  <Download className="h-4 w-4" />
                  {downloading ? "Preparing…" : "Download CSV"}
                </Button>
              </div>
              {rangeError && <p className="mt-4 text-sm text-cespar-red-light">{rangeError}</p>}
              {rangePreview && (
                <div className="mt-4 flex items-center justify-between gap-3 rounded-lg border border-[var(--mag-card-border)] bg-[var(--mag-card-bg)] px-3.5 py-2.5 text-sm text-[var(--mag-text-secondary)]">
                  <span>{rangePreview.count.toLocaleString()} {RESOLUTION_LABEL[resolution].toLowerCase()} points are now shown above.</span>
                  <button onClick={() => setRangePreview(null)} className="shrink-0 font-medium text-cespar-red-light hover:underline">Clear preview</button>
                </div>
              )}
            </div>

            {points.length > 0 && (
              <div className="rounded-2xl border border-[var(--mag-panel-border)] bg-[var(--mag-panel-bg)] p-6">
                <h3 className="font-display text-lg font-bold text-[var(--mag-text-primary)]">Latest values</h3>
                <p className="mt-1 text-sm text-[var(--mag-text-secondary)]">Most recent points in the chart on screen (UTC).</p>
                <div className="mt-4 overflow-x-auto">
                  <table className="w-full min-w-[640px] text-left text-sm">
                    <thead className="border-b border-[var(--mag-card-border)] text-xs text-[var(--mag-text-faint)]">
                      <tr>{["Time", "Temp °C", "Humidity %", "Pressure hPa", "Rain mm", "Wind m/s", "Gust m/s", "Direction"].map((h) => <th key={h} className="pb-2 font-medium">{h}</th>)}</tr>
                    </thead>
                    <tbody className="text-[var(--mag-text-secondary)]">
                      {points.slice(-12).reverse().map((p) => (
                        <tr key={p.timestamp} className="border-b border-[var(--mag-card-border)] last:border-0">
                          <td className="whitespace-nowrap py-2.5">{utcTime(p.timestamp)}</td>
                          <td className="py-2.5">{p.tempC?.toFixed(1) ?? "—"}</td>
                          <td className="py-2.5">{p.humidity?.toFixed(0) ?? "—"}</td>
                          <td className="py-2.5">{p.pressureHpa?.toFixed(1) ?? "—"}</td>
                          <td className="py-2.5">{p.rainMm?.toFixed(1) ?? "—"}</td>
                          <td className="py-2.5">{p.windMs?.toFixed(1) ?? "—"}</td>
                          <td className="py-2.5">{p.gustMs?.toFixed(1) ?? "—"}</td>
                          <td className="py-2.5">{compass(p.windDirDeg)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        )}
      </Container>
    </section>
  );
}

function Chip({ on, onClick, children }: { on: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button onClick={onClick}
      className={`rounded-full px-4 py-1.5 text-sm font-medium transition-colors ${on ? "bg-cespar-red text-white" : "text-[var(--mag-text-secondary)] hover:text-[var(--mag-text-primary)]"}`}>
      {children}
    </button>
  );
}

function Stat({ icon: Icon, label, value }: { icon: typeof Wind; label: string; value: string }) {
  return (
    <div className="rounded-xl border border-[var(--mag-card-border)] bg-[var(--mag-card-bg)] px-4 py-3">
      <div className="flex items-center gap-1.5 text-[11px] text-[var(--mag-text-faint)]"><Icon className="h-3.5 w-3.5" />{label}</div>
      <div className="mt-1 font-display text-lg font-bold text-[var(--mag-text-primary)]">{value}</div>
    </div>
  );
}

function ThemeToggle({ theme, onChange }: { theme: Theme; onChange: (t: Theme) => void }) {
  return (
    <div className="flex shrink-0 items-center gap-1 rounded-full border border-[var(--mag-panel-border)] bg-[var(--mag-card-bg)] p-1">
      {([["dark", "Dark", Moon], ["light", "Light", Sun]] as const).map(([key, label, Icon]) => (
        <button key={key} onClick={() => onChange(key)} aria-label={`${label} mode`}
          className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-medium transition-colors ${theme === key ? "bg-cespar-red text-white" : "text-[var(--mag-text-secondary)] hover:text-[var(--mag-text-primary)]"}`}>
          <Icon className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">{label}</span>
        </button>
      ))}
    </div>
  );
}

function LoadingSteps({ steps }: { steps: { label: string; done: boolean }[] }) {
  return (
    <div className="mt-10 max-w-sm rounded-2xl border border-[var(--mag-panel-border)] bg-[var(--mag-panel-bg)] p-6">
      <ul className="flex flex-col gap-3">
        {steps.map((s) => (
          <li key={s.label} className="flex items-center gap-3 text-sm">
            {s.done ? <Check className="h-4 w-4 shrink-0 text-emerald-500" /> : <Loader2 className="h-4 w-4 shrink-0 animate-spin text-[var(--mag-text-tertiary)]" />}
            <span className={s.done ? "text-[var(--mag-text-tertiary)] line-through" : "text-[var(--mag-text-primary)]"}>{s.label}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function ChartSkeleton() {
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      {[0, 1, 2, 3].map((i) => <div key={i} className="h-[250px] animate-pulse rounded-xl border border-[var(--mag-card-border)] bg-[var(--mag-skeleton-bg)]" />)}
    </div>
  );
}

function SignInPrompt() {
  return (
    <div className="mt-10 rounded-2xl border border-[var(--mag-panel-border)] bg-[var(--mag-panel-bg)] p-8 text-center">
      <p className="text-sm text-[var(--mag-text-secondary)]">Sign in to view weather station data and request access.</p>
      <div className="mt-5 flex justify-center gap-3">
        <Button href="/login" variant="outline">Log in</Button>
        <Button href="/register">Create Account</Button>
      </div>
    </div>
  );
}

function StatusBar({ status }: { status: WeatherStatus | null }) {
  if (!status?.latestReading) return null;
  return (
    <div className="flex flex-wrap items-center gap-x-8 gap-y-3 rounded-2xl border border-[var(--mag-panel-border)] bg-[var(--mag-panel-bg)] px-6 py-4">
      <div className="flex items-center gap-2">
        <span className="h-2 w-2 rounded-full bg-[var(--mag-active-color)]" style={{ animation: "pulse-dot 2s ease-in-out infinite" }} />
        <span className="label-mono text-[11px] text-[var(--mag-active-color)]">WEATHER STATION AUL · ACTIVE</span>
      </div>
      <div className="flex items-center gap-1.5 text-sm text-[var(--mag-text-secondary)]">
        <Clock className="h-4 w-4 text-[var(--mag-text-faint)]" />
        Latest reading {timeAgo(status.latestReading) ?? utcTime(status.latestReading)}
      </div>
      <div className="flex items-center gap-1.5 text-sm text-[var(--mag-text-secondary)]">
        <Gauge className="h-4 w-4 text-[var(--mag-text-faint)]" />
        {status.totalReadings.toLocaleString()} readings archived
      </div>
      {status.earliestReading && (
        <div className="flex items-center gap-1.5 text-sm text-[var(--mag-text-secondary)]">
          <Hourglass className="h-4 w-4 text-[var(--mag-text-faint)]" />
          Since {new Date(status.earliestReading).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" })}
        </div>
      )}
    </div>
  );
}

function AccessGate({ dataset, request, status, token, theme }: {
  dataset: Dataset | null; request: DataRequest | null; status: WeatherStatus | null; token: string | null; theme: Theme;
}) {
  const [preview, setPreview] = useState<WeatherLatest | null>(null);
  useEffect(() => {
    if (!token || request?.status !== "PENDING") return;
    api.get<WeatherLatest>("/weather/preview", token).then(setPreview).catch(() => {});
  }, [token, request?.status]);
  const href = dataset ? `/request-data?dataset=${dataset.id}` : "/request-data";

  return (
    <div className="mt-10 flex flex-col gap-6">
      <StatusBar status={status} />
      <div className="rounded-2xl border border-[var(--mag-panel-border)] bg-[var(--mag-panel-bg)] p-8">
        {request?.status === "PENDING" && (
          <>
            <div className="flex items-center gap-2 text-amber-500"><Clock className="h-5 w-5" /><span className="font-display text-lg font-bold">Request pending review</span></div>
            <p className="mt-2 text-sm text-[var(--mag-text-secondary)]">
              Your access request for Weather Station Records is awaiting admin approval. Every day, 5-minute detail and CSV downloads unlock once it&apos;s approved.
            </p>
            {preview && preview.points.length > 0 && (
              <div className="mt-6">
                <p className="label-mono mb-2 text-[11px] text-[var(--mag-text-faint)]">Preview · {preview.day ? dayLabel(preview.day) : ""} · hourly</p>
                <WeatherChart points={preview.points} theme={theme} label="Temperature" unit="°C"
                  series={[{ key: "tempC", label: "Mean", color: "var(--color-cespar-red)" }]} band={{ lo: "tempMinC", hi: "tempMaxC", color: "#f87171" }} />
              </div>
            )}
          </>
        )}
        {request?.status === "REJECTED" && (
          <>
            <div className="flex items-center gap-2 text-cespar-red-light"><XCircle className="h-5 w-5" /><span className="font-display text-lg font-bold">Request declined</span></div>
            {request.adminNote && <p className="mt-2 text-sm italic text-[var(--mag-text-tertiary)]">Note: {request.adminNote}</p>}
            <p className="mt-2 text-sm text-[var(--mag-text-secondary)]">You can submit a new request with more detail.</p>
            <Button href={href} className="mt-5">Submit a new request</Button>
          </>
        )}
        {!request && (
          <>
            <p className="font-display text-lg font-bold text-[var(--mag-text-primary)]">Access required</p>
            <p className="mt-2 text-sm text-[var(--mag-text-secondary)]">
              Weather station data is available to registered researchers once a request is approved.
            </p>
            <Button href={href} className="mt-5">Request access</Button>
          </>
        )}
      </div>
      <Link href="/request-data" className="text-sm text-[var(--mag-text-faint)] hover:text-[var(--mag-text-secondary)]">View full dataset catalogue →</Link>
    </div>
  );
}
