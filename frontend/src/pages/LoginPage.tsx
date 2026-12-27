import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowLeft, Flame, ShoppingBag, Store, Bike, ShieldCheck } from "lucide-react";
import { getHomeRouteForRole, useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
import { extractErrorMessage } from "../services/api";

const DEMO_ACCOUNTS = [
  { role: "CUSTOMER", email: "customer@tomato.live", pass: "demo1234", icon: ShoppingBag, desc: "Browse, order & track live" },
  { role: "RESTAURANT", email: "restaurant@tomato.live", pass: "demo1234", icon: Store, desc: "Accept & prepare orders" },
  { role: "RIDER", email: "rider@tomato.live", pass: "demo1234", icon: Bike, desc: "Accept offers & deliver" },
  { role: "ADMIN", email: "admin@tomato.live", pass: "demo1234", icon: ShieldCheck, desc: "Live ops, analytics & sim" },
];

export const LoginPage: React.FC = () => {
  const { login } = useAuth();
  const { showToast } = useToast();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    try {
      const user = await login(email, password);
      showToast(`Welcome back, ${user.full_name}`, "success");
      navigate(getHomeRouteForRole(user.role));
    } catch (err) {
      showToast(extractErrorMessage(err), "error");
    } finally {
      setLoading(false);
    }
  };

  const quickLogin = async (demoEmail: string, demoPass: string) => {
    setEmail(demoEmail);
    setPassword(demoPass);
    setLoading(true);
    try {
      const user = await login(demoEmail, demoPass);
      showToast(`Signed in as ${user.role}`, "success");
      navigate(getHomeRouteForRole(user.role));
    } catch (err) {
      showToast(extractErrorMessage(err), "error");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-gradient-to-br from-tomato-50 via-white to-orange-50 dark:from-charcoal-950 dark:via-charcoal-900 dark:to-charcoal-950">
      <div className="w-full max-w-4xl grid md:grid-cols-2 gap-6 bg-white dark:bg-charcoal-900 rounded-3xl shadow-xl border border-slate-200 dark:border-slate-800 p-6 sm:p-8">
        <div>
          <Link
            to="/"
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-500 hover:text-tomato-500 transition-colors mb-4"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            Back to Home
          </Link>
          <div className="flex items-center gap-2.5 font-bold text-2xl mb-2">
            <span className="w-10 h-10 rounded-xl bg-tomato-500 text-white flex items-center justify-center">
              <Flame className="w-6 h-6" />
            </span>
            <span>
              Tomato <span className="text-tomato-500">Live</span>
            </span>
          </div>
          <p className="text-sm text-slate-500 dark:text-slate-400 mb-6">
            Sign in to access your role-based delivery and dispatch portal.
          </p>

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-500 mb-1">
                Email
              </label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@tomato.live"
                className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-charcoal-800 px-3.5 py-2.5 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-500 mb-1">
                Password
              </label>
              <input
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-charcoal-800 px-3.5 py-2.5 text-sm"
              />
            </div>
            <button
              type="submit"
              disabled={loading}
              className="w-full bg-tomato-500 hover:bg-tomato-600 disabled:opacity-50 text-white font-semibold py-2.5 rounded-xl transition-colors"
            >
              {loading ? "Signing in..." : "Sign In"}
            </button>
          </form>

          <p className="mt-5 text-sm text-center text-slate-500">
            New to Tomato Live?{" "}
            <Link to="/register" className="text-tomato-500 font-semibold hover:underline">
              Create an account
            </Link>
          </p>
        </div>

        <div className="bg-slate-50 dark:bg-charcoal-800/60 rounded-2xl p-5 border border-slate-200/70 dark:border-slate-700/60">
          <h2 className="text-sm font-bold uppercase tracking-wider text-slate-500 mb-3">
            Explore Demo Portals
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400 mb-4">
            Explore Tomato Live instantly. Select a demo role below to experience the platform without creating an account.
          </p>
          <div className="space-y-2.5">
            {DEMO_ACCOUNTS.map((acc) => {
              const Icon = acc.icon;
              return (
                <button
                  key={acc.role}
                  type="button"
                  onClick={() => quickLogin(acc.email, acc.pass)}
                  className="w-full flex items-center gap-3 p-3 rounded-xl bg-white dark:bg-charcoal-900 border border-slate-200 dark:border-slate-700 hover:border-tomato-500 text-left transition-all"
                >
                  <div className="w-9 h-9 rounded-lg bg-tomato-50 dark:bg-tomato-500/15 text-tomato-500 flex items-center justify-center shrink-0">
                    <Icon className="w-4 h-4" />
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="text-sm font-bold">{acc.role}</div>
                    <div className="text-xs text-slate-500 truncate">{acc.desc}</div>
                  </div>
                  <span className="text-xs font-semibold text-tomato-500">Try Demo →</span>
                </button>
              );
            })}
          </div>
          <p className="mt-4 text-[11px] text-center text-slate-400 dark:text-slate-500">
            Demonstration environment with synthetic data.
          </p>
        </div>
      </div>
    </div>
  );
};
