import React, { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import {
  Flame,
  LogOut,
  Menu,
  Moon,
  Sun,
  X,
  ShoppingBag,
  Store,
  Bike,
  ShieldCheck,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";
import { useCart } from "../context/CartContext";

export interface NavItem {
  label: string;
  to: string;
  icon: React.FC<{ className?: string }>;
}

interface DashboardLayoutProps {
  title: string;
  navItems: NavItem[];
  children: React.ReactNode;
}

export const DashboardLayout: React.FC<DashboardLayoutProps> = ({
  title,
  navItems,
  children,
}) => {
  const { user, logout } = useAuth();
  const { dark, toggle } = useTheme();
  const { totalCount } = useCart();
  const location = useLocation();
  const navigate = useNavigate();
  const [mobileOpen, setMobileOpen] = useState(false);

  const RoleIcon =
    user?.role === "CUSTOMER"
      ? ShoppingBag
      : user?.role === "RESTAURANT"
      ? Store
      : user?.role === "RIDER"
      ? Bike
      : ShieldCheck;

  return (
    <div className="min-h-screen flex bg-slate-50 dark:bg-charcoal-950">
      {/* Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-30 w-64 bg-white dark:bg-charcoal-900 border-r border-slate-200 dark:border-slate-800 transform transition-transform lg:translate-x-0 lg:static ${
          mobileOpen ? "translate-x-0" : "-translate-x-full"
        } flex flex-col`}
      >
        <div className="h-16 px-5 flex items-center justify-between border-b border-slate-100 dark:border-slate-800">
          <Link to="/" className="flex items-center gap-2.5 font-bold text-lg">
            <span className="w-8 h-8 rounded-xl bg-tomato-500 text-white flex items-center justify-center shadow-sm">
              <Flame className="w-5 h-5" />
            </span>
            <span>
              Tomato <span className="text-tomato-500">Live</span>
            </span>
          </Link>
          <button className="lg:hidden" onClick={() => setMobileOpen(false)}>
            <X className="w-5 h-5" />
          </button>
        </div>

        <nav className="flex-1 p-3 space-y-1 overflow-y-auto">
          {navItems.map((item) => {
            const active = location.pathname === item.to;
            const Icon = item.icon;
            return (
              <Link
                key={item.to}
                to={item.to}
                onClick={() => setMobileOpen(false)}
                className={`flex items-center justify-between px-3.5 py-2.5 rounded-xl text-sm font-medium transition-colors ${
                  active
                    ? "bg-tomato-500 text-white shadow-sm"
                    : "text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-charcoal-800"
                }`}
              >
                <span className="flex items-center gap-3">
                  <Icon className="w-4 h-4" />
                  {item.label}
                </span>
                {item.to === "/customer/cart" && totalCount > 0 && (
                  <span className="px-2 py-0.5 text-xs rounded-full bg-warm-500 text-white">
                    {totalCount}
                  </span>
                )}
              </Link>
            );
          })}
        </nav>

        <div className="p-4 border-t border-slate-100 dark:border-slate-800 space-y-3">
          <div className="flex items-center gap-3 px-2">
            <div className="w-9 h-9 rounded-full bg-tomato-50 dark:bg-tomato-500/15 text-tomato-500 flex items-center justify-center">
              <RoleIcon className="w-4 h-4" />
            </div>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold truncate">{user?.full_name}</p>
              <p className="text-xs text-slate-500 dark:text-slate-400">{user?.role}</p>
            </div>
          </div>
          <div className="flex gap-2">
            <button
              onClick={toggle}
              className="flex-1 flex items-center justify-center gap-1.5 py-2 rounded-xl border border-slate-200 dark:border-slate-700 text-xs font-medium hover:bg-slate-50 dark:hover:bg-charcoal-800"
            >
              {dark ? <Sun className="w-3.5 h-3.5" /> : <Moon className="w-3.5 h-3.5" />}
              {dark ? "Light" : "Dark"}
            </button>
            <button
              onClick={() => {
                logout();
                navigate("/login");
              }}
              className="flex-1 flex items-center justify-center gap-1.5 py-2 rounded-xl bg-slate-100 dark:bg-charcoal-800 hover:bg-red-50 hover:text-red-600 text-xs font-medium"
            >
              <LogOut className="w-3.5 h-3.5" />
              Logout
            </button>
          </div>
        </div>
      </aside>

      {/* Main content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-16 bg-white/80 dark:bg-charcoal-900/80 backdrop-blur border-b border-slate-200 dark:border-slate-800 px-6 flex items-center justify-between sticky top-0 z-20">
          <div className="flex items-center gap-3">
            <button className="lg:hidden" onClick={() => setMobileOpen(true)}>
              <Menu className="w-5 h-5" />
            </button>
            <h1 className="text-lg font-bold tracking-tight">{title}</h1>
          </div>
          <div className="text-xs text-slate-500 dark:text-slate-400 hidden sm:block">
            Real-Time Dispatch & Tracking Platform
          </div>
        </header>
        <main className="flex-1 p-6 max-w-7xl w-full mx-auto">{children}</main>
      </div>
    </div>
  );
};
