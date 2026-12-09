import { shareMetadata } from "@/lib/share-metadata";

export const metadata = shareMetadata("Weather Station Data | CESPAR", "Explore temperature, humidity, rainfall, wind and other weather observations from CESPAR at Anchor University Lagos.", "/weather", "cespar-weather-v1.jpg");

export default function Layout({ children }: { children: React.ReactNode }) { return children; }
