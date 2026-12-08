export type Role = "RESEARCHER" | "ADMIN";

export type AuthUser = {
  id: string;
  name: string;
  email: string;
  institution?: string | null;
  avatar?: string | null;
  role: Role;
  emailVerified: boolean;
};

export type Dataset = {
  id: string;
  slug: string;
  title: string;
  category: string;
  description: string;
  coverage: string;
  format: string;
};

export type RequestStatus = "PENDING" | "APPROVED" | "REJECTED" | "FULFILLED";

export type DataRequest = {
  id: string;
  purpose: string;
  dateRangeFrom?: string | null;
  dateRangeTo?: string | null;
  termsAcceptedAt?: string | null;
  requesterCategory?: string;
  status: RequestStatus;
  adminNote?: string | null;
  archived: boolean;
  createdAt: string;
  dataset: Pick<Dataset, "id" | "title" | "slug">;
};

export type MagnetometerDay = {
  date: string; // station day (YYYY-MM-DD), 24h from 05:00 UTC
  start: string;
  end: string;
  readings: number;
};

export type MagnetometerStatus = {
  latestReading: string | null;
  earliestReading: string | null;
  totalReadings: number;
  days: MagnetometerDay[];
};

export type MagnetometerPoint = {
  timestamp: string;
  x: number;
  y: number;
  z: number;
  f: number;
};

export type MagnetometerLatest = {
  day: string | null;
  start: string | null;
  end: string | null;
  hours: number | null;
  all?: boolean;
  resolution?: "minute" | "hour" | "day";
  count: number;
  points: MagnetometerPoint[];
};

// Weather station (Davis WeatherLink) - metric, UTC.
export type WeatherDay = {
  date: string; // UTC day
  readings: number;
  rainMm: number;
  tempMaxC: number | null;
  tempMinC: number | null;
};

export type WeatherStatus = {
  latestReading: string | null;
  earliestReading: string | null;
  totalReadings: number;
  days: WeatherDay[];
};

export type WeatherPoint = {
  timestamp: string;
  tempC: number | null;
  tempMaxC: number | null;
  tempMinC: number | null;
  humidity: number | null;
  pressureHpa: number | null;
  rainMm: number | null;
  rainRateMaxMmH: number | null;
  windMs: number | null;
  gustMs: number | null;
  windDirDeg: number | null;
  solarWm2: number | null;
  uvIndex: number | null;
};

export type WeatherLatest = {
  day: string | null;
  all?: boolean;
  resolution?: "reading" | "hour" | "day";
  start: string | null;
  end: string | null;
  count: number;
  points: WeatherPoint[];
};
