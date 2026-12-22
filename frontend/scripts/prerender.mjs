// Writes real HTML for each public page, so search engines and link previews see content
// without running JavaScript. Also writes app.html, the empty shell for the private pages and 404s.
import { readFileSync, rmSync, writeFileSync } from "node:fs";
import { PAGES, SITE, render } from "../dist-ssr/prerender.js";

const template = readFileSync("dist/index.html", "utf8");
const ROOT = '<div id="root"></div>';
const HEAD = "<!--seo-->";
if (!template.includes(ROOT) || !template.includes(HEAD)) throw new Error("index.html lost its #root or <!--seo--> marker");

const esc = (s) => s.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;");

function head(path, { title, description }) {
  const url = SITE + path;
  const tags = [
    `<title>${esc(title)}</title>`,
    `<meta name="description" content="${esc(description)}" />`,
    `<link rel="canonical" href="${url}" />`,
    `<meta property="og:type" content="website" />`,
    `<meta property="og:site_name" content="SarcaSense" />`,
    `<meta property="og:title" content="${esc(title)}" />`,
    `<meta property="og:description" content="${esc(description)}" />`,
    `<meta property="og:url" content="${url}" />`,
    `<meta property="og:image" content="${SITE}/og-image.png" />`,
    `<meta property="og:image:width" content="1200" />`,
    `<meta property="og:image:height" content="630" />`,
    `<meta property="og:image:alt" content="SarcaSense, a sarcasm detector for news headlines" />`,
    `<meta name="twitter:card" content="summary_large_image" />`,
  ];
  if (path === "/") {
    const data = {
      "@context": "https://schema.org",
      "@graph": [
        { "@type": "WebSite", "@id": `${SITE}/#website`, name: "SarcaSense", alternateName: "Sarca Sense", url: `${SITE}/` },
        {
          "@type": "WebApplication",
          name: "SarcaSense",
          url: `${SITE}/`,
          description,
          image: `${SITE}/og-image.png`,
          applicationCategory: "UtilitiesApplication",
          operatingSystem: "Any",
          offers: { "@type": "Offer", price: "0", priceCurrency: "USD" },
          sameAs: ["https://github.com/razanaqvi14/SarcaSense"],
        },
      ],
    };
    tags.push(`<script type="application/ld+json">${JSON.stringify(data).replace(/</g, "\\u003c")}</script>`);
  }
  return tags.join("\n    ");
}

for (const [path, meta] of Object.entries(PAGES)) {
  // Function replacements: "$" in the content must not be read as a replacement pattern.
  const html = template
    .replace(HEAD, () => head(path, meta))
    .replace(ROOT, () => `<div id="root">${render(path)}</div>`);
  writeFileSync(path === "/" ? "dist/index.html" : `dist${path}.html`, html);
  if (/<[^>]+ style="/.test(html)) throw new Error(`${path}: inline style attribute, blocked by the CSP; use a class`);
  console.log(`prerendered ${path} (${html.length} bytes)`);
}
writeFileSync(
  "dist/app.html",
  template.replace(HEAD, () => '<title>SarcaSense</title>\n    <meta name="robots" content="noindex" />')
);
rmSync("dist-ssr", { recursive: true });
