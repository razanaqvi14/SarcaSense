import { Link, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./AuthContext";
import Header from "./components/Header";
import About from "./pages/About";
import Analyze from "./pages/Analyze";
import Account from "./pages/Account";
import AuthForm from "./pages/AuthForm";
import Batch from "./pages/Batch";
import History from "./pages/History";
import { usePageTitle } from "./seo";

function RequireAuth({ children }) {
  const { user, loading } = useAuth();
  if (loading) return <p className="muted">Loading…</p>;
  return user ? children : <Navigate to="/login" replace />;
}

export default function App() {
  const location = useLocation();
  usePageTitle(location.pathname);
  return (
    <>
      <Header />
      <main className="container">
        {/* keyed on the path so every navigation replays the entrance animation;
            the first page is already on screen as pre-rendered HTML, so it stays still */}
        <div className={location.key === "default" ? "page still" : "page"} key={location.pathname}>
          <Routes location={location}>
            <Route path="/" element={<Analyze />} />
            <Route path="/batch" element={<Batch />} />
            <Route path="/about" element={<About />} />
            <Route path="/login" element={<AuthForm mode="login" />} />
            <Route path="/register" element={<AuthForm mode="register" />} />
            <Route path="/history" element={<RequireAuth><History /></RequireAuth>} />
            <Route path="/account" element={<RequireAuth><Account /></RequireAuth>} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </div>
      </main>
      <footer className="container">
        <div className="colophon label">
          trained on 28k news headlines (
          <a
            href="https://www.kaggle.com/datasets/rmisra/news-headlines-dataset-for-sarcasm-detection"
            target="_blank"
            rel="noopener noreferrer"
          >
            Kaggle dataset
          </a>
          ) · v2 is about 88% accurate on headlines it has not seen · it can be wrong ·{" "}
          <Link to="/about">About</Link> ·{" "}
          <a href="https://github.com/razanaqvi14/SarcaSense" target="_blank" rel="noopener noreferrer">Source code</a>
        </div>
      </footer>
    </>
  );
}
