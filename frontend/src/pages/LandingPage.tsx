import React, { useState } from "react";
import { Link } from "react-router-dom";
import { MotionConfig, motion } from "framer-motion";
import {
  Activity,
  ArrowDown,
  ArrowRight,
  Bike,
  Bot,
  CheckCircle2,
  ChefHat,
  Clock,
  Code2,
  Cpu,
  Database,
  ExternalLink,
  Flame,
  Gauge,
  Github,
  KeyRound,
  Layers,
  Lock,
  MapPin,
  Menu,
  Moon,
  Navigation,
  PackageCheck,
  Radio,
  ShieldCheck,
  ShoppingBag,
  Store,
  Sun,
  Timer,
  UtensilsCrossed,
  X,
  Zap,
} from "lucide-react";
import { useTheme } from "../context/ThemeContext";
import { useAuth, getHomeRouteForRole } from "../context/AuthContext";

const SWAGGER_URL = "https://tomato-live-4ba6.onrender.com/docs";
const GITHUB_URL = "https://github.com/Vinyaaggarwal/Tomato-Live";

const NAV_LINKS = [
  { label: "Home", href: "#home" },
  { label: "Features", href: "#features" },
  { label: "How It Works", href: "#how-it-works" },
  { label: "Technology", href: "#technology" },
];

const ROLES = [
  {
    name: "Customer",
    icon: ShoppingBag,
    accent: "bg-tomato-50 text-tomato-600 dark:bg-tomato-500/15 dark:text-tomato-100",
    border: "hover:border-tomato-500/60",
    description: "End-to-end ordering with real-time map tracking and grounded assistance.",
    points: [
      "Browse restaurants",
      "Place orders",
      "Track riders in real time",
      "AI-powered order support",
    ],
  },
  {
    name: "Restaurant",
    icon: Store,
    accent: "bg-orange-50 text-warm-600 dark:bg-warm-500/15 dark:text-orange-200",
    border: "hover:border-warm-500/60",
    description: "Manage kitchen flow from paid order confirmation to automated dispatch.",
    points: [
      "Manage orders",
      "Manage menus",
      "Accept paid orders",
      "Trigger asynchronous dispatch",
    ],
  },
  {
    name: "Rider",
    icon: Bike,
    accent: "bg-emerald-50 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-200",
    border: "hover:border-emerald-500/60",
    description: "Time-bounded offers, live GPS heartbeats, and capacity-safe deliveries.",
    points: [
      "Receive delivery offers",
      "Accept offers within 30 seconds",
      "Share live location",
      "Complete deliveries",
    ],
  },
  {
    name: "Admin / Operations",
    icon: ShieldCheck,
    accent: "bg-slate-100 text-charcoal-900 dark:bg-slate-800 dark:text-slate-100",
    border: "hover:border-slate-400",
    description: "Full operational visibility across fleet state, queues, and simulations.",
    points: [
      "Monitor dispatch",
      "View rider availability",
      "Inspect analytics",
      "Execute simulations",
    ],
  },
];

const WORKFLOW_STEPS = [
  {
    title: "Order Placed",
    desc: "Idempotent creation with SHA-256 payload check.",
    icon: ShoppingBag,
  },
  {
    title: "Payment Verified",
    desc: "HMAC-SHA256 webhook validated over raw body.",
    icon: ShieldCheck,
  },
  {
    title: "Restaurant Prepares",
    desc: "Kitchen accepts paid order and marks READY.",
    icon: ChefHat,
  },
  {
    title: "Intelligent Dispatch",
    desc: "Outbox event queued to Redis Streams & GEO search.",
    icon: Zap,
  },
  {
    title: "Rider Pickup",
    desc: "Locked atomic acceptance within 30s offer window.",
    icon: PackageCheck,
  },
  {
    title: "Live Tracking",
    desc: "SSE streams coordinates & dynamic Haversine ETA.",
    icon: Navigation,
  },
  {
    title: "Delivery Complete",
    desc: "Status finalized and rider capacity released.",
    icon: CheckCircle2,
  },
];

const ENGINEERING_FEATURES = [
  {
    title: "Concurrency-Safe Rider Assignment",
    desc: "Deterministic Order → Rider → Offer row locks, conditional SQL updates, and a unique order assignment constraint prevent duplicates.",
    icon: Lock,
  },
  {
    title: "Redis GEO Nearest-Rider Discovery",
    desc: "High-frequency 5-second rider GPS pings go straight to Redis GEO, sorting eligible online riders nearest-first with stale cleanup.",
    icon: MapPin,
  },
  {
    title: "Asynchronous Dispatch via Redis Streams",
    desc: "Consumer-group processing decouples matching from HTTP requests and supports pending-message recovery with XAUTOCLAIM.",
    icon: Zap,
  },
  {
    title: "Transactional Outbox Pattern",
    desc: "Marking an order READY writes an outbox event in the same database transaction so dispatch jobs are never lost between commit and queue.",
    icon: Layers,
  },
  {
    title: "Rider Capacity Enforcement",
    desc: "Database check constraints and atomic increments enforce active_assignments_count <= capacity across competing orders.",
    icon: Gauge,
  },
  {
    title: "30-Second Offer Expiry & Reassignment",
    desc: "Expired or rejected offers are automatically transitioned to EXPIRED and re-dispatched to the next nearest eligible rider.",
    icon: Timer,
  },
  {
    title: "SSE-Based Real-Time Tracking",
    desc: "Server-Sent Events push an initial snapshot followed by live Redis Pub/Sub updates without polling overhead.",
    icon: Radio,
  },
  {
    title: "Dynamic Haversine ETA Estimation",
    desc: "Approximate ETAs recalculate on every rider location update using Haversine distance, average speed, and prep buffers.",
    icon: Clock,
  },
  {
    title: "Signed & Idempotent Payment Webhooks",
    desc: "Verifies HMAC-SHA256 signatures, timestamp freshness, exact amounts, and deduplicates replayed event IDs safely.",
    icon: ShieldCheck,
  },
  {
    title: "JWT Role-Based Authentication",
    desc: "Bcrypt-hashed passwords and HS256 JWT tokens enforce strict ownership across Customer, Restaurant, Rider, and Admin roles.",
    icon: KeyRound,
  },
  {
    title: "Grounded AI Support (LLM Tool Calling)",
    desc: "Groq-powered tool calls query live order, tracking, payment, and delay records with ownership enforcement and deterministic fallback.",
    icon: Bot,
  },
  {
    title: "Distributed Redis Rate Limiting",
    desc: "Atomic Lua-script fixed-window limits protect auth, orders, and AI support with 429 Retry-After while exempting webhooks and eval hooks.",
    icon: ShieldCheck,
  },
  {
    title: "Surge-Aware & Route-Batched Dispatch",
    desc: "Regional demand scoring prevents order starvation, expands search radius under supply crunch, and batches route-compatible two-order trips.",
    icon: Zap,
  },
];

const TECH_STACK = [
  "Python",
  "FastAPI",
  "React",
  "TypeScript",
  "PostgreSQL",
  "Redis",
  "SQLAlchemy",
  "Alembic",
  "Docker",
  "Groq",
  "Leaflet",
  "Server-Sent Events",
];

const fadeUp = {
  initial: { opacity: 0, y: 18 },
  whileInView: { opacity: 1, y: 0 },
  viewport: { once: true, amount: 0.2 },
  transition: { duration: 0.45, ease: "easeOut" as const },
};

export const LandingPage: React.FC = () => {
  const { dark, toggle } = useTheme();
  const { user } = useAuth();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const primaryDestination = user ? getHomeRouteForRole(user.role) : "/login";

  return (
    <MotionConfig reducedMotion="user">
      <div
        id="home"
        className="min-h-screen bg-[#FFF9F4] text-charcoal-900 dark:bg-charcoal-950 dark:text-slate-100"
      >
        {/* Navigation */}
        <header className="sticky top-0 z-40 bg-[#FFF9F4]/90 dark:bg-charcoal-950/90 backdrop-blur border-b border-orange-100 dark:border-slate-800">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4">
            <a href="#home" className="flex items-center gap-2.5 font-bold text-lg shrink-0">
              <span className="w-9 h-9 rounded-xl bg-tomato-500 text-white flex items-center justify-center shadow-sm">
                <Flame className="w-5 h-5" />
              </span>
              <span className="tracking-tight">
                Tomato <span className="text-tomato-500">Live</span>
              </span>
            </a>

            <nav aria-label="Primary navigation" className="hidden lg:flex items-center gap-6 text-sm font-medium text-slate-700 dark:text-slate-300">
              {NAV_LINKS.map((link) => (
                <a
                  key={link.href}
                  href={link.href}
                  className="hover:text-tomato-500 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-tomato-500 rounded"
                >
                  {link.label}
                </a>
              ))}
              <a
                href={SWAGGER_URL}
                target="_blank"
                rel="noreferrer"
                className="hover:text-tomato-500 transition-colors inline-flex items-center gap-1"
              >
                API Documentation
                <ExternalLink className="w-3.5 h-3.5" />
              </a>
              <a
                href={GITHUB_URL}
                target="_blank"
                rel="noreferrer"
                className="hover:text-tomato-500 transition-colors inline-flex items-center gap-1"
              >
                <Github className="w-4 h-4" />
                GitHub
              </a>
            </nav>

            <div className="hidden lg:flex items-center gap-2.5 shrink-0">
              <button
                type="button"
                onClick={toggle}
                aria-label={dark ? "Switch to light mode" : "Switch to dark mode"}
                className="p-2 rounded-xl border border-orange-200 dark:border-slate-700 hover:bg-orange-50 dark:hover:bg-charcoal-800 transition-colors"
              >
                {dark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
              </button>
              <Link
                to="/login"
                className="px-4 py-2 rounded-xl text-sm font-semibold text-charcoal-900 dark:text-slate-100 hover:bg-orange-100/70 dark:hover:bg-charcoal-800 transition-colors"
              >
                Sign In
              </Link>
              <Link
                to={primaryDestination}
                className="px-4 py-2 rounded-xl text-sm font-semibold bg-tomato-500 hover:bg-tomato-600 text-white shadow-sm transition-colors"
              >
                Get Started
              </Link>
            </div>

            <div className="flex lg:hidden items-center gap-2">
              <button
                type="button"
                onClick={toggle}
                aria-label={dark ? "Switch to light mode" : "Switch to dark mode"}
                className="p-2 rounded-xl border border-orange-200 dark:border-slate-700"
              >
                {dark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
              </button>
              <button
                type="button"
                onClick={() => setMobileMenuOpen((v) => !v)}
                aria-label="Toggle navigation menu"
                aria-expanded={mobileMenuOpen}
                className="p-2 rounded-xl border border-orange-200 dark:border-slate-700"
              >
                {mobileMenuOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
              </button>
            </div>
          </div>

          {mobileMenuOpen && (
            <div className="lg:hidden border-t border-orange-100 dark:border-slate-800 bg-[#FFF9F4] dark:bg-charcoal-950 px-4 py-4 space-y-2">
              {NAV_LINKS.map((link) => (
                <a
                  key={link.href}
                  href={link.href}
                  onClick={() => setMobileMenuOpen(false)}
                  className="block py-2 px-3 rounded-lg text-sm font-medium hover:bg-orange-100/70 dark:hover:bg-charcoal-800"
                >
                  {link.label}
                </a>
              ))}
              <a
                href={SWAGGER_URL}
                target="_blank"
                rel="noreferrer"
                className="flex items-center gap-1.5 py-2 px-3 rounded-lg text-sm font-medium hover:bg-orange-100/70 dark:hover:bg-charcoal-800"
              >
                API Documentation <ExternalLink className="w-3.5 h-3.5" />
              </a>
              <a
                href={GITHUB_URL}
                target="_blank"
                rel="noreferrer"
                className="flex items-center gap-1.5 py-2 px-3 rounded-lg text-sm font-medium hover:bg-orange-100/70 dark:hover:bg-charcoal-800"
              >
                <Github className="w-4 h-4" /> GitHub
              </a>
              <div className="pt-2 flex gap-2">
                <Link
                  to="/login"
                  className="flex-1 text-center py-2.5 rounded-xl border border-orange-200 dark:border-slate-700 text-sm font-semibold"
                >
                  Sign In
                </Link>
                <Link
                  to={primaryDestination}
                  className="flex-1 text-center py-2.5 rounded-xl bg-tomato-500 text-white text-sm font-semibold"
                >
                  Get Started
                </Link>
              </div>
            </div>
          )}
        </header>

        <main>
          {/* Hero Section */}
          <section className="relative overflow-hidden py-16 sm:py-24">
            <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 grid lg:grid-cols-12 gap-12 items-center">
              <motion.div
                initial={{ opacity: 0, y: 20 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.5 }}
                className="lg:col-span-6 space-y-6"
              >
                <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-tomato-50 dark:bg-tomato-500/15 border border-tomato-100 dark:border-tomato-500/30 text-tomato-600 dark:text-tomato-100 text-xs font-semibold">
                  <Activity className="w-3.5 h-3.5" />
                  Backend-First Real-Time Logistics Platform
                </div>

                <h1 className="text-4xl sm:text-5xl lg:text-6xl font-extrabold tracking-tight leading-[1.08] text-charcoal-900 dark:text-white">
                  Smart Dispatch.{" "}
                  <span className="text-tomato-500">Seamless Delivery.</span>
                </h1>

                <p className="text-base sm:text-lg text-slate-600 dark:text-slate-300 leading-relaxed max-w-xl">
                  A real-time food delivery platform powered by intelligent rider allocation, concurrency-safe order processing, live GPS tracking and grounded AI support.
                </p>

                <div className="flex flex-wrap gap-3 pt-2">
                  <Link
                    to="/login"
                    className="inline-flex items-center gap-2 px-6 py-3.5 rounded-2xl bg-tomato-500 hover:bg-tomato-600 text-white font-semibold text-sm shadow-md shadow-tomato-500/20 transition-all"
                  >
                    Explore Tomato Live
                    <ArrowRight className="w-4 h-4" />
                  </Link>
                  <a
                    href={SWAGGER_URL}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-2 px-6 py-3.5 rounded-2xl bg-white dark:bg-charcoal-900 border border-orange-200 dark:border-slate-700 hover:border-tomato-500 font-semibold text-sm transition-colors"
                  >
                    View API Documentation
                    <ExternalLink className="w-4 h-4" />
                  </a>
                </div>
              </motion.div>

              {/* Illustrative Hero Visual */}
              <motion.div
                initial={{ opacity: 0, scale: 0.97 }}
                animate={{ opacity: 1, scale: 1 }}
                transition={{ duration: 0.55, delay: 0.1 }}
                className="lg:col-span-6"
              >
                <div className="relative bg-white dark:bg-charcoal-900 rounded-3xl border border-orange-100 dark:border-slate-800 shadow-xl p-5 sm:p-6">
                  <div className="flex items-center justify-between mb-3">
                    <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                      Live Dispatch Flow Preview
                    </span>
                    <span className="text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-orange-50 dark:bg-charcoal-800 text-slate-600 dark:text-slate-300 border border-orange-100 dark:border-slate-700">
                      Illustrative preview — not live data
                    </span>
                  </div>

                  {/* Lightweight SVG Map Illustration */}
                  <div className="relative rounded-2xl overflow-hidden bg-gradient-to-br from-orange-50 via-[#FFF6EE] to-rose-50 dark:from-charcoal-800 dark:via-charcoal-800 dark:to-charcoal-900 border border-orange-100 dark:border-slate-700 aspect-[16/10]">
                    <svg
                      viewBox="0 0 600 375"
                      className="w-full h-full"
                      role="img"
                      aria-label="Illustrative delivery map showing a route from restaurant to rider to customer destination"
                    >
                      {/* Subtle road grid */}
                      <g stroke="currentColor" className="text-orange-200/70 dark:text-slate-700" strokeWidth="10" fill="none">
                        <path d="M 0 90 L 600 90" />
                        <path d="M 0 210 L 600 210" />
                        <path d="M 0 315 L 600 315" />
                        <path d="M 110 0 L 110 375" />
                        <path d="M 290 0 L 290 375" />
                        <path d="M 470 0 L 470 375" />
                      </g>
                      {/* Route path */}
                      <path
                        d="M 110 260 L 110 210 L 290 210 L 290 120 L 470 120"
                        fill="none"
                        stroke="#E23744"
                        strokeWidth="6"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        strokeDasharray="10 10"
                      />
                      {/* Restaurant node */}
                      <circle cx="110" cy="260" r="18" fill="#FF6B35" stroke="#fff" strokeWidth="4" />
                      {/* Rider node */}
                      <circle cx="290" cy="175" r="22" fill="#E23744" stroke="#fff" strokeWidth="4" />
                      <circle cx="290" cy="175" r="34" fill="#E23744" opacity="0.18" />
                      {/* Destination node */}
                      <circle cx="470" cy="120" r="18" fill="#10B981" stroke="#fff" strokeWidth="4" />
                    </svg>

                    {/* Floating Labels */}
                    <div className="absolute left-3 bottom-3 bg-white/95 dark:bg-charcoal-900/95 backdrop-blur rounded-xl px-3 py-2 shadow-md border border-orange-100 dark:border-slate-700 flex items-center gap-2 text-xs font-semibold">
                      <UtensilsCrossed className="w-4 h-4 text-warm-500" />
                      Kitchen Ready
                    </div>

                    <div className="absolute right-3 top-3 bg-white/95 dark:bg-charcoal-900/95 backdrop-blur rounded-xl px-3.5 py-2.5 shadow-md border border-orange-100 dark:border-slate-700">
                      <div className="flex items-center gap-1.5 text-[11px] text-slate-500">
                        <Clock className="w-3.5 h-3.5 text-tomato-500" />
                        Sample ETA (Haversine)
                      </div>
                      <div className="text-lg font-extrabold text-charcoal-900 dark:text-white leading-tight">
                        ~14 mins
                      </div>
                    </div>
                  </div>

                  {/* Sample Order Strip */}
                  <div className="mt-4 grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div className="flex items-center gap-3 p-3 rounded-xl bg-[#FFF9F4] dark:bg-charcoal-800 border border-orange-100 dark:border-slate-700">
                      <div className="w-9 h-9 rounded-lg bg-tomato-500 text-white flex items-center justify-center shrink-0">
                        <Bike className="w-4 h-4" />
                      </div>
                      <div>
                        <p className="text-xs font-bold">Order #DEMO-4821</p>
                        <p className="text-[11px] text-slate-500 dark:text-slate-400">
                          Status: PICKED_UP (Illustration)
                        </p>
                      </div>
                    </div>
                    <div className="flex items-center gap-3 p-3 rounded-xl bg-[#FFF9F4] dark:bg-charcoal-800 border border-orange-100 dark:border-slate-700">
                      <div className="w-9 h-9 rounded-lg bg-emerald-500 text-white flex items-center justify-center shrink-0">
                        <ShieldCheck className="w-4 h-4" />
                      </div>
                      <div>
                        <p className="text-xs font-bold">Concurrency Safe</p>
                        <p className="text-[11px] text-slate-500 dark:text-slate-400">
                          Unique assignment lock
                        </p>
                      </div>
                    </div>
                  </div>
                </div>
              </motion.div>
            </div>
          </section>

          {/* Engineering Performance Section */}
          <section className="py-16 bg-white dark:bg-charcoal-900 border-y border-orange-100 dark:border-slate-800">
            <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
              <motion.div {...fadeUp} className="max-w-2xl mb-10">
                <p className="text-xs font-bold uppercase tracking-widest text-tomato-500 mb-2">
                  Verified Benchmarks
                </p>
                <h2 className="text-3xl font-extrabold tracking-tight">
                  Measured Engineering Performance
                </h2>
                <p className="text-sm text-slate-600 dark:text-slate-400 mt-2">
                  Actual test and simulation results recorded separately across local Docker Compose and the live Render/Neon/Upstash deployment.
                </p>
              </motion.div>

              <div className="grid lg:grid-cols-2 gap-6">
                {/* Local Docker Benchmark */}
                <motion.div
                  {...fadeUp}
                  className="rounded-3xl p-6 sm:p-8 bg-[#FFF9F4] dark:bg-charcoal-800/70 border border-orange-100 dark:border-slate-700"
                >
                  <div className="flex items-center justify-between mb-6">
                    <div>
                      <h3 className="text-lg font-bold">Local Docker Benchmark</h3>
                      <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                        PostgreSQL 16 + Redis 7 + Independent Dispatch Worker
                      </p>
                    </div>
                    <span className="px-2.5 py-1 rounded-full text-xs font-semibold bg-charcoal-900 text-white dark:bg-slate-700">
                      Local Docker
                    </span>
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-4">
                    {[
                      { value: "100", label: "Riders" },
                      { value: "300", label: "Orders Delivered" },
                      { value: "0", label: "Duplicate Assignments" },
                      { value: "0", label: "Capacity Violations" },
                      { value: "25/25", label: "Automated Tests Passed" },
                      { value: "7.01s", label: "Avg READY→Accept Latency" },
                    ].map((m) => (
                      <div
                        key={m.label}
                        className="p-4 rounded-2xl bg-white dark:bg-charcoal-900 border border-orange-100/80 dark:border-slate-700"
                      >
                        <div className="text-2xl font-extrabold text-tomato-500">{m.value}</div>
                        <div className="text-xs text-slate-600 dark:text-slate-400 mt-1">{m.label}</div>
                      </div>
                    ))}
                  </div>
                </motion.div>

                {/* Live Cloud Verification */}
                <motion.div
                  {...fadeUp}
                  className="rounded-3xl p-6 sm:p-8 bg-[#FFF9F4] dark:bg-charcoal-800/70 border border-emerald-200/70 dark:border-emerald-900/60"
                >
                  <div className="flex items-center justify-between mb-6">
                    <div>
                      <h3 className="text-lg font-bold">Live Cloud Verification</h3>
                      <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                        Render Free + Neon PostgreSQL + Upstash Redis (Embedded Worker)
                      </p>
                    </div>
                    <span className="px-2.5 py-1 rounded-full text-xs font-semibold bg-emerald-600 text-white">
                      Live Cloud
                    </span>
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-4">
                    {[
                      { value: "5", label: "Riders" },
                      { value: "10/10", label: "Orders Delivered" },
                      { value: "0", label: "Duplicate Assignments" },
                      { value: "0", label: "Capacity Violations" },
                      { value: "0", label: "HTTP 5xx Errors" },
                      { value: "15s", label: "Worker Poll Interval" },
                    ].map((m) => (
                      <div
                        key={m.label}
                        className="p-4 rounded-2xl bg-white dark:bg-charcoal-900 border border-emerald-100 dark:border-slate-700"
                      >
                        <div className="text-2xl font-extrabold text-emerald-600 dark:text-emerald-400">
                          {m.value}
                        </div>
                        <div className="text-xs text-slate-600 dark:text-slate-400 mt-1">{m.label}</div>
                      </div>
                    ))}
                  </div>
                </motion.div>
              </div>
            </div>
          </section>

          {/* Four Role-Based Experiences */}
          <section className="py-16 sm:py-20">
            <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
              <motion.div {...fadeUp} className="max-w-2xl mb-10">
                <p className="text-xs font-bold uppercase tracking-widest text-tomato-500 mb-2">
                  Role-Based Portals
                </p>
                <h2 className="text-3xl font-extrabold tracking-tight">
                  Four Dedicated Experiences
                </h2>
                <p className="text-sm text-slate-600 dark:text-slate-400 mt-2">
                  Every portal connects directly to JWT-protected FastAPI endpoints with strict role and ownership enforcement.
                </p>
              </motion.div>

              <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-5">
                {ROLES.map((role) => {
                  const Icon = role.icon;
                  return (
                    <motion.div key={role.name} {...fadeUp}>
                      <Link
                        to="/login"
                        className={`h-full flex flex-col justify-between p-6 rounded-3xl bg-white dark:bg-charcoal-900 border border-orange-100 dark:border-slate-800 shadow-sm hover:shadow-md transition-all ${role.border}`}
                      >
                        <div>
                          <div className={`w-11 h-11 rounded-2xl flex items-center justify-center mb-4 ${role.accent}`}>
                            <Icon className="w-5 h-5" />
                          </div>
                          <h3 className="text-lg font-bold mb-1.5">{role.name}</h3>
                          <p className="text-xs text-slate-600 dark:text-slate-400 mb-4 leading-relaxed">
                            {role.description}
                          </p>
                          <ul className="space-y-2 text-xs text-slate-700 dark:text-slate-300">
                            {role.points.map((pt) => (
                              <li key={pt} className="flex items-center gap-2">
                                <CheckCircle2 className="w-3.5 h-3.5 text-tomato-500 shrink-0" />
                                {pt}
                              </li>
                            ))}
                          </ul>
                        </div>
                        <div className="mt-6 pt-4 border-t border-slate-100 dark:border-slate-800 inline-flex items-center gap-1.5 text-xs font-bold text-tomato-500">
                          Open Sign In <ArrowRight className="w-3.5 h-3.5" />
                        </div>
                      </Link>
                    </motion.div>
                  );
                })}
              </div>
            </div>
          </section>

          {/* How It Works */}
          <section
            id="how-it-works"
            className="py-16 sm:py-20 bg-white dark:bg-charcoal-900 border-y border-orange-100 dark:border-slate-800"
          >
            <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
              <motion.div {...fadeUp} className="max-w-2xl mb-10">
                <p className="text-xs font-bold uppercase tracking-widest text-tomato-500 mb-2">
                  End-to-End Lifecycle
                </p>
                <h2 className="text-3xl font-extrabold tracking-tight">How It Works</h2>
              </motion.div>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-7 gap-4">
                {WORKFLOW_STEPS.map((step, idx) => {
                  const Icon = step.icon;
                  return (
                    <motion.div
                      key={step.title}
                      initial={{ opacity: 0, y: 14 }}
                      whileInView={{ opacity: 1, y: 0 }}
                      viewport={{ once: true, amount: 0.2 }}
                      transition={{ duration: 0.35, delay: idx * 0.05 }}
                      className="relative p-4 rounded-2xl bg-[#FFF9F4] dark:bg-charcoal-800/70 border border-orange-100 dark:border-slate-700 flex flex-col"
                    >
                      <div className="flex items-center justify-between mb-3">
                        <span className="w-8 h-8 rounded-xl bg-tomato-500 text-white flex items-center justify-center">
                          <Icon className="w-4 h-4" />
                        </span>
                        <span className="text-xs font-bold text-slate-400">0{idx + 1}</span>
                      </div>
                      <h3 className="text-sm font-bold leading-snug">{step.title}</h3>
                      <p className="text-xs text-slate-600 dark:text-slate-400 mt-1.5 leading-relaxed">
                        {step.desc}
                      </p>
                    </motion.div>
                  );
                })}
              </div>
            </div>
          </section>

          {/* Core Engineering Features */}
          <section id="features" className="py-16 sm:py-20">
            <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
              <motion.div {...fadeUp} className="max-w-2xl mb-10">
                <p className="text-xs font-bold uppercase tracking-widest text-tomato-500 mb-2">
                  Core Engineering
                </p>
                <h2 className="text-3xl font-extrabold tracking-tight">
                  Built for Reliability Under Concurrency
                </h2>
              </motion.div>

              <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-5">
                {ENGINEERING_FEATURES.map((feat) => {
                  const Icon = feat.icon;
                  return (
                    <motion.div
                      key={feat.title}
                      {...fadeUp}
                      className="p-6 rounded-2xl bg-white dark:bg-charcoal-900 border border-orange-100 dark:border-slate-800 shadow-sm"
                    >
                      <div className="w-10 h-10 rounded-xl bg-tomato-50 dark:bg-tomato-500/15 text-tomato-500 flex items-center justify-center mb-4">
                        <Icon className="w-5 h-5" />
                      </div>
                      <h3 className="text-base font-bold mb-1.5">{feat.title}</h3>
                      <p className="text-sm text-slate-600 dark:text-slate-400 leading-relaxed">
                        {feat.desc}
                      </p>
                    </motion.div>
                  );
                })}
              </div>
            </div>
          </section>

          {/* System Architecture */}
          <section className="py-16 sm:py-20 bg-white dark:bg-charcoal-900 border-y border-orange-100 dark:border-slate-800">
            <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8">
              <motion.div {...fadeUp} className="text-center max-w-2xl mx-auto mb-10">
                <p className="text-xs font-bold uppercase tracking-widest text-tomato-500 mb-2">
                  Deployed Infrastructure
                </p>
                <h2 className="text-3xl font-extrabold tracking-tight">
                  System Architecture
                </h2>
                <p className="text-sm text-slate-600 dark:text-slate-400 mt-2">
                  Dispatch is executed asynchronously via a queue-driven embedded worker inside the Render service—never blocking an HTTP request.
                </p>
              </motion.div>

              <motion.div {...fadeUp} className="space-y-3">
                {[
                  {
                    title: "Vercel React Frontend",
                    subtitle: "React + TypeScript + Vite SPA • REST (JWT) + EventSource (SSE)",
                    icon: Code2,
                    tone: "border-orange-200 dark:border-slate-700 bg-[#FFF9F4] dark:bg-charcoal-800",
                  },
                  {
                    title: "Render FastAPI Backend + Embedded Async Dispatch Worker",
                    subtitle: "Alembic migrations on startup • Outbox publisher • Redis Stream consumer • 30s offer timeout loop",
                    icon: Cpu,
                    tone: "border-tomato-500/40 bg-tomato-50/70 dark:bg-tomato-500/10",
                  },
                  {
                    title: "Neon PostgreSQL + Upstash Redis",
                    subtitle: "PostgreSQL (orders, payments, offers, assignments, outbox) • Redis TLS (GEO, Streams, Pub/Sub)",
                    icon: Database,
                    tone: "border-emerald-200 dark:border-emerald-900/60 bg-emerald-50/60 dark:bg-emerald-950/30",
                  },
                  {
                    title: "Groq LLM Tool Calling",
                    subtitle: "Grounded support tools (order details, tracking, payment status, delay reason) + deterministic fallback",
                    icon: Bot,
                    tone: "border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-charcoal-800",
                  },
                ].map((layer, i, arr) => {
                  const Icon = layer.icon;
                  return (
                    <React.Fragment key={layer.title}>
                      <div className={`p-5 rounded-2xl border flex items-center gap-4 ${layer.tone}`}>
                        <div className="w-11 h-11 rounded-xl bg-white dark:bg-charcoal-900 shadow-sm flex items-center justify-center shrink-0 text-tomato-500">
                          <Icon className="w-5 h-5" />
                        </div>
                        <div>
                          <h3 className="font-bold text-base">{layer.title}</h3>
                          <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-400 mt-0.5">
                            {layer.subtitle}
                          </p>
                        </div>
                      </div>
                      {i < arr.length - 1 && (
                        <div className="flex justify-center text-tomato-500">
                          <ArrowDown className="w-5 h-5" />
                        </div>
                      )}
                    </React.Fragment>
                  );
                })}
              </motion.div>
            </div>
          </section>

          {/* Technology Stack */}
          <section id="technology" className="py-16">
            <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 text-center">
              <motion.div {...fadeUp}>
                <p className="text-xs font-bold uppercase tracking-widest text-tomato-500 mb-2">
                  Technology Stack
                </p>
                <h2 className="text-3xl font-extrabold tracking-tight mb-8">
                  Proven Tools Across Backend & Frontend
                </h2>
                <div className="flex flex-wrap justify-center gap-3 max-w-4xl mx-auto">
                  {TECH_STACK.map((tech) => (
                    <span
                      key={tech}
                      className="px-4 py-2 rounded-full bg-white dark:bg-charcoal-900 border border-orange-100 dark:border-slate-800 text-sm font-semibold shadow-sm"
                    >
                      {tech}
                    </span>
                  ))}
                </div>
              </motion.div>
            </div>
          </section>

          {/* API & Developer Section */}
          <section className="py-16 pb-24">
            <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8">
              <motion.div
                {...fadeUp}
                className="rounded-3xl bg-charcoal-900 dark:bg-charcoal-800 text-white p-8 sm:p-12 flex flex-col md:flex-row items-start md:items-center justify-between gap-6"
              >
                <div className="max-w-xl space-y-2">
                  <p className="text-xs font-bold uppercase tracking-widest text-warm-500">
                    API-First Engineering
                  </p>
                  <h2 className="text-2xl sm:text-3xl font-extrabold tracking-tight">
                    Built for Evaluation & Inspection
                  </h2>
                  <p className="text-sm text-slate-300 leading-relaxed">
                    Every workflow in Tomato Live—from idempotent order creation and HMAC webhooks to concurrent offer acceptance and SSE tracking—is backed by strict OpenAPI contracts and verified programmatically.
                  </p>
                </div>
                <div className="flex flex-wrap gap-3 shrink-0">
                  <a
                    href={SWAGGER_URL}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-2 px-5 py-3 rounded-xl bg-tomato-500 hover:bg-tomato-600 text-white font-semibold text-sm transition-colors"
                  >
                    Swagger Docs <ExternalLink className="w-4 h-4" />
                  </a>
                  <a
                    href={GITHUB_URL}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-2 px-5 py-3 rounded-xl bg-white/10 hover:bg-white/20 text-white font-semibold text-sm transition-colors"
                  >
                    <Github className="w-4 h-4" /> GitHub Repo
                  </a>
                </div>
              </motion.div>
            </div>
          </section>
        </main>

        {/* Footer */}
        <footer className="border-t border-orange-100 dark:border-slate-800 bg-white dark:bg-charcoal-900 py-10">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col md:flex-row items-start md:items-center justify-between gap-6 text-sm">
            <div className="space-y-1.5">
              <div className="flex items-center gap-2 font-bold text-base">
                <span className="w-7 h-7 rounded-lg bg-tomato-500 text-white flex items-center justify-center">
                  <Flame className="w-4 h-4" />
                </span>
                Tomato Live
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Built by Vinya Aggarwal • Engineering demonstration project.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-5 text-slate-600 dark:text-slate-400 font-medium">
              <a href="#features" className="hover:text-tomato-500">Features</a>
              <a href="#how-it-works" className="hover:text-tomato-500">How It Works</a>
              <a href="#technology" className="hover:text-tomato-500">Technology</a>
              <Link to="/login" className="hover:text-tomato-500">Sign In</Link>
              <a href={SWAGGER_URL} target="_blank" rel="noreferrer" className="hover:text-tomato-500">
                API Docs
              </a>
              <a href={GITHUB_URL} target="_blank" rel="noreferrer" className="hover:text-tomato-500">
                GitHub
              </a>
            </div>
          </div>
        </footer>
      </div>
    </MotionConfig>
  );
};
