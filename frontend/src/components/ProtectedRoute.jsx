import { Link, Navigate, useLocation } from "react-router-dom";
import { useAuth } from "../context/useAuth";
import { landingPath } from "../context/authRoles";

function ProtectedRoute({ children, allowedRoles }) {
  const { user, isLoading, sessionExpired } = useAuth();
  const location = useLocation();

  if (isLoading) {
    return <main className="auth-loading" role="status" aria-live="polite">Restoring your secure session…</main>;
  }

  if (!user) {
    return <Navigate to="/login" replace state={{
      from: location,
      sessionExpired,
    }} />;
  }

  if (allowedRoles && !user.is_superuser && !allowedRoles.some((role) => user.roles?.includes(role))) {
    return (
      <section className="auth-denied" role="alert" aria-labelledby="auth-denied-title">
        <h1 id="auth-denied-title">You don’t have access to this page</h1>
        <p>Your account does not have a role authorized for this section.</p>
        <Link to={landingPath(user)}>Go to your workspace</Link>
      </section>
    );
  }

  return children;
}

export default ProtectedRoute;
