import { NavLink, useNavigate } from "react-router-dom";
import { useAuth } from "../AuthContext";

// Blank in the pre-rendered HTML, which would otherwise carry the build date.
const today =
  typeof window === "undefined"
    ? "\u00a0"
    : new Date().toLocaleDateString(undefined, { weekday: "long", year: "numeric", month: "long", day: "numeric" });

export default function Header() {
  const { user, loading, logout } = useAuth();
  const navigate = useNavigate();

  return (
    <header className="masthead container">
      <div className="masthead-top">
        <span className="label date">{today}</span>
        <span className="label">{user ? user.email : "Reader's edition"}</span>
      </div>
      <NavLink to="/" className="masthead-title">
        Sarca<em>Sense</em>
      </NavLink>
      <nav>
        <NavLink to="/" end>Analyze</NavLink>
        <NavLink to="/batch">Batch</NavLink>
        {!loading && user && (
          <>
            <NavLink to="/history">History</NavLink>
            <NavLink to="/account">Account</NavLink>
            <button
              onClick={async () => {
                await logout();
                navigate("/");
              }}
            >
              Sign out
            </button>
          </>
        )}
        {!loading && !user && (
          <>
            <NavLink to="/login">Sign in</NavLink>
            <NavLink to="/register">Subscribe</NavLink>
          </>
        )}
      </nav>
    </header>
  );
}
