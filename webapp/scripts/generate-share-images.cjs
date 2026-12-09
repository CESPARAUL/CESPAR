// Generate compact, static JPEGs so social crawlers can fetch them directly.
const sharp = require("sharp");
const path = require("path");

const root = path.resolve(__dirname, "..");
const designs = [
  { file: "cespar-home-v1.jpg", label: "CENTRE FOR SPACE RESEARCH", title: "Explore Space.\nAdvance Science.", subtitle: "CESPAR · ANCHOR UNIVERSITY LAGOS" },
  { file: "cespar-magnetometer-v1.jpg", label: "RESEARCH DATA", title: "Magnetometer\nData", subtitle: "SPACE WEATHER RESEARCH · CESPAR" },
  { file: "cespar-weather-v1.jpg", label: "RESEARCH DATA", title: "Weather Station\nData", subtitle: "WEATHER OBSERVATIONS · CESPAR" },
];

async function main() {
  const background = await sharp(path.join(root, "public/images/hero-aurora.jpg"))
    .resize(1200, 630, { fit: "cover" }).jpeg().toBuffer();
  for (const design of designs) {
    const lines = design.title.split("\n");
    const svg = `<svg width="1200" height="630" xmlns="http://www.w3.org/2000/svg">
      <defs><linearGradient id="shade"><stop stop-color="#040a1c" stop-opacity="0.96"/><stop offset=".65" stop-color="#071023" stop-opacity="0.82"/><stop offset="1" stop-color="#071023" stop-opacity="0.35"/></linearGradient></defs>
      <rect width="1200" height="630" fill="url(#shade)"/>
      <rect x="68" y="70" width="6" height="490" rx="3" fill="#e83b40"/>
      <text x="103" y="133" fill="#ff7473" font-family="Arial, sans-serif" font-weight="bold" font-size="22" letter-spacing="3">${design.label}</text>
      <text x="99" y="263" fill="white" font-family="Arial, sans-serif" font-weight="bold" font-size="72">${lines[0]}</text>
      <text x="99" y="349" fill="white" font-family="Arial, sans-serif" font-weight="bold" font-size="72">${lines[1]}</text>
      <text x="103" y="479" fill="#c5cde0" font-family="Arial, sans-serif" font-weight="bold" font-size="21" letter-spacing="2">${design.subtitle}</text>
      <text x="103" y="535" fill="#fff" font-family="Arial, sans-serif" font-size="21">cespar.space</text>
    </svg>`;
    await sharp(background).composite([{ input: Buffer.from(svg) }]).jpeg({ quality: 82, mozjpeg: true }).toFile(path.join(root, "public/images", design.file));
  }
}
main().catch((error) => { console.error(error); process.exitCode = 1; });
