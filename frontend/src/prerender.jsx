// Server entry used only at build time by scripts/prerender.mjs.
import { renderToString } from "react-dom/server";
import { StaticRouter } from "react-router-dom/server";
import App from "./App";
import { AuthProvider } from "./AuthContext";

export { PAGES, SITE } from "./seo";

export function render(path) {
  return renderToString(
    <StaticRouter location={path}>
      <AuthProvider>
        <App />
      </AuthProvider>
    </StaticRouter>
  );
}
