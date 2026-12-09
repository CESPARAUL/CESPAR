import type { Metadata } from "next";

const site = "https://www.cespar.space";

export function shareMetadata(title: string, description: string, path: string, image: string): Metadata {
  const imageUrl = `${site}/images/${image}`;
  return {
    title,
    description,
    alternates: { canonical: `${site}${path}` },
    openGraph: {
      type: "website", siteName: "CESPAR", url: `${site}${path}`, title, description,
      images: [{ url: imageUrl, width: 1200, height: 630, type: "image/jpeg", alt: title }],
    },
    twitter: { card: "summary_large_image", title, description, images: [imageUrl] },
  };
}
