import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Flame } from "lucide-react";
import { getHomeRouteForRole, useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
import { extractErrorMessage } from "../services/api";
import { UserRole } from "../types";

export const RegisterPage: React.FC = () => {
  const { register } = useAuth();
  const { showToast } = useToast();
  const navigate = useNavigate();
  const [role, setRole] = useState<UserRole>("CUSTOMER");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [restaurantName, setRestaurantName] = useState("");
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    try {
      const user = await register({
        email,
        password,
        full_name: fullName,
        role,
        restaurant_name: role === "RESTAURANT" ? restaurantName : undefined,
      });
      showToast("Account created!", "success");
      navigate(getHomeRouteForRole(user.role));
    } catch (err) {
      showToast(extractErrorMessage(err), "error");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-gradient-to-br from-tomato-50 via-white to-orange-50 dark:from-charcoal-950 dark:via-charcoal-900 dark:to-charcoal-950">
      <div className="w-full max-w-md bg-white dark:bg-charcoal-900 rounded-3xl shadow-xl border border-slate-200 dark:border-slate-800 p-7">
        <div className="flex items-center gap-2 font-bold text-xl mb-1">
          <span className="w-9 h-9 rounded-xl bg-tomato-500 text-white flex items-center justify-center">
            <Flame className="w-5 h-5" />
          </span>
          Create Tomato Live Account
        </div>
        <p className="text-sm text-slate-500 mb-6">Choose your role and get started.</p>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="grid grid-cols-3 gap-2">
            {(["CUSTOMER", "RESTAURANT", "RIDER"] as UserRole[]).map((r) => (
              <button
                key={r}
                type="button"
                onClick={() => setRole(r)}
                className={`py-2 rounded-xl text-xs font-bold border transition-colors ${
                  role === r
                    ? "bg-tomato-500 text-white border-tomato-500"
                    : "border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300"
                }`}
              >
                {r}
              </button>
            ))}
          </div>
          <input
            required
            placeholder="Full Name"
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-charcoal-800 px-3.5 py-2.5 text-sm"
          />
          {role === "RESTAURANT" && (
            <input
              required
              placeholder="Restaurant Name"
              value={restaurantName}
              onChange={(e) => setRestaurantName(e.target.value)}
              className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-charcoal-800 px-3.5 py-2.5 text-sm"
            />
          )}
          <input
            type="email"
            required
            placeholder="Email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-charcoal-800 px-3.5 py-2.5 text-sm"
          />
          <input
            type="password"
            required
            minLength={6}
            placeholder="Password (min 6 chars)"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-charcoal-800 px-3.5 py-2.5 text-sm"
          />
          <button
            type="submit"
            disabled={loading}
            className="w-full bg-tomato-500 hover:bg-tomato-600 text-white font-semibold py-2.5 rounded-xl"
          >
            {loading ? "Creating..." : "Create Account"}
          </button>
        </form>
        <p className="mt-4 text-sm text-center text-slate-500">
          Already have an account?{" "}
          <Link to="/login" className="text-tomato-500 font-semibold hover:underline">
            Sign in
          </Link>
        </p>
      </div>
    </div>
  );
};
