import { useEffect, useState } from "react";
import { Eye, EyeOff, LoaderCircle, LockKeyhole } from "lucide-react";
import { useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../context/useAuth";
import { landingPath } from "../context/authRoles";
import omnitecknoLogo from "../assets/branding/omniteckno-logo.webp";
import "./Login.css";

function Login() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const { login, user, isLoading, sessionExpired, clearSessionMessage } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const expiredMessage = Boolean(location.state?.sessionExpired || sessionExpired);

  useEffect(() => {
    if (!isLoading && user) navigate(landingPath(user), { replace: true });
  }, [isLoading, navigate, user]);

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");
    setLoading(true);
    clearSessionMessage();
    try {
      const profile = await login(username, password);
      navigate(landingPath(profile), { replace: true });
    } catch (requestError) {
      const responseStatus = requestError.response?.status;
      setError(responseStatus === 429
        ? "Too many sign-in attempts. Wait a moment and try again."
        : responseStatus === 401
          ? "Unable to sign in with those credentials. Check them and try again."
          : "Unable to sign in. Please try again.");
    } finally {
      setLoading(false);
    }
  };

  return <main className="login-page">
    <section className="login-brand-panel" aria-label="OmniTeckno brand">
      <div className="login-brand-mark"><img src={omnitecknoLogo} alt="OmniTeckno company logo" /></div>
      <span className="login-brand-kicker">OmniTeckno · Property operations</span>
      <h1>Property operations,<br /><em>with clarity.</em></h1>
      <p>Secure portfolio management, accountable workflows and trusted operational visibility.</p>
      <div className="login-brand-rule" />
      <small>OMNIPROPERTIES / SECURE WORKSPACE</small>
    </section>
    <section className="login-card" aria-labelledby="login-title">
      <div className="login-heading"><span className="login-kicker">Welcome back</span><h1 id="login-title">Sign in to OmniProperties</h1><p>Access your property management workspace.</p></div>
      <form onSubmit={handleSubmit} aria-busy={loading}>
        {expiredMessage && <div className="login-error" role="status">Your session expired. Sign in again to continue.</div>}
        {error && <div className="login-error" role="alert">{error}</div>}
        <div className="login-field"><label htmlFor="username">Username</label><input id="username" name="username" type="text" value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="username" autoFocus required disabled={loading} /></div>
        <div className="login-field"><label htmlFor="password">Password</label><div className="login-password-wrap"><input id="password" name="password" type={showPassword ? "text" : "password"} value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="current-password" required disabled={loading} /><button className="login-password-toggle" type="button" aria-label={showPassword ? "Hide password" : "Show password"} aria-pressed={showPassword} onClick={() => setShowPassword((value) => !value)} disabled={loading}>{showPassword ? <EyeOff size={18} /> : <Eye size={18} />}</button></div></div>
        <button className="login-submit" type="submit" disabled={loading}>{loading ? <><LoaderCircle className="login-spinner" size={18} /> Signing in…</> : <><LockKeyhole size={17} /> Sign in</>}</button>
      </form>
      <footer><LockKeyhole size={13} /> Secure access for your property management workspace.</footer>
    </section>
  </main>;
}

export default Login;
