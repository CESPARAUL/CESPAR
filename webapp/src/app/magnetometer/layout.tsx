import { shareMetadata } from "@/lib/share-metadata";

export const metadata = shareMetadata("Magnetometer Data | CESPAR", "Explore magnetometer observations and space weather research data from CESPAR at Anchor University Lagos.", "/magnetometer", "cespar-magnetometer-v1.jpg");

export default function Layout({ children }: { children: React.ReactNode }) { return children; }
