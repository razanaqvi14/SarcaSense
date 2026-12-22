import { useEffect } from "react";

export const SITE = "https://sarcasense.onrender.com";

// Public pages: pre-rendered to HTML at build time (scripts/prerender.mjs) and listed in public/sitemap.xml.
export const PAGES = {
  "/": {
    title: "SarcaSense: sarcasm detector for news headlines",
    description:
      "SarcaSense is a free sarcasm detector. Paste a headline or sentence to see whether it reads as sarcastic, how sure the model is, and which words swayed it.",
  },
  "/batch": {
    title: "Check headlines for sarcasm in bulk | SarcaSense",
    description:
      "Paste a list of headlines or upload a CSV, and SarcaSense checks up to 1,000 rows for sarcasm. Download the results as a CSV.",
  },
  "/about": {
    title: "About SarcaSense: how the sarcasm detector works",
    description:
      "How SarcaSense detects sarcasm in news headlines: the neural network, the data it learned from, how accurate it is, and where it gets things wrong.",
  },
};

const OTHER_TITLES = {
  "/login": "Sign in | SarcaSense",
  "/register": "Create an account | SarcaSense",
  "/history": "Your history | SarcaSense",
  "/account": "Your account | SarcaSense",
};

/** Keeps the tab title right when navigating inside the app. */
export function usePageTitle(pathname) {
  useEffect(() => {
    document.title = PAGES[pathname]?.title ?? OTHER_TITLES[pathname] ?? "SarcaSense";
  }, [pathname]);
}
