import React, { useEffect, useState } from "react";
import {
  Activity,
  BarChart3,
  Bike,
  LayoutDashboard,
  Map,
  Play,
  ShoppingBag,
  Zap,
} from "lucide-react";
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, PieChart, Pie, Cell } from "recharts";
import { DashboardLayout, NavItem } from "../../layouts/DashboardLayout";
import { api, extractErrorMessage } from "../../services/api";
import { Order } from "../../types";
import { LeafletMap, MapMarker } from "../../components/LeafletMap";
import { StatusBadge } from "../../components/StatusBadge";
import { useToast } from "../../context/ToastContext";

const ADMIN_NAV: NavItem[] = [
  { label: "Overview", to: "/admin/dashboard", icon: LayoutDashboard },
  { label: "Live Map", to: "/admin/live-map", icon: Map },
  { label: "Dispatch Monitor", to: "/admin/dispatch", icon: Zap },
  { label: "Orders", to: "/admin/orders", icon: ShoppingBag },
  { label: "Riders", to: "/admin/riders", icon: Bike },
  { label: "Analytics", to: "/admin/analytics", icon: BarChart3 },
  { label: "Simulator", to: "/admin/simulator", icon: Play },
];

export const AdminDashboard: React.FC = () => {
  const [data, setData] = useState<Record<string, number> | null>(null);

  useEffect(() => {
    const load = () => api.get("/api/admin/overview").then((r) => setData(r.data));
    load();
    const id = setInterval(load, 5000);
    return () => clearInterval(id);
  }, []);

  const cards = [
    { label: "Total Orders", value: data?.total_orders ?? 0 },
    { label: "Active Orders", value: data?.active_orders ?? 0, color: "text-tomato-500" },
    { label: "Delivered Orders", value: data?.delivered_orders ?? 0, color: "text-emerald-500" },
    { label: "Cancelled Orders", value: data?.cancelled_orders ?? 0, color: "text-red-500" },
    { label: "Online Riders", value: data?.online_riders ?? 0, color: "text-emerald-500" },
    { label: "Offline Riders", value: data?.offline_riders ?? 0 },
    { label: "Available Riders", value: data?.available_riders ?? 0, color: "text-blue-500" },
    { label: "Pending Dispatches", value: data?.pending_dispatches ?? 0, color: "text-amber-500" },
    { label: "Avg Delivery (min)", value: data?.avg_delivery_time_minutes ?? 0 },
    { label: "Delayed Orders", value: data?.delayed_orders ?? 0, color: "text-red-500" },
  ];

  return (
    <DashboardLayout title="Admin Operations Overview" navItems={ADMIN_NAV}>
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-4">
        {cards.map((c) => (
          <div
            key={c.label}
            className="bg-white dark:bg-charcoal-900 p-5 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm"
          >
            <p className="text-xs font-semibold uppercase text-slate-500">{c.label}</p>
            <p className={`text-3xl font-bold mt-2 ${c.color || ""}`}>{c.value}</p>
          </div>
        ))}
      </div>
    </DashboardLayout>
  );
};

export const AdminLiveMap: React.FC = () => {
  const [mapData, setMapData] = useState<{
    restaurants: { id: string; name: string; lat: number; lng: number }[];
    riders: { id: string; name: string; state: string; capacity: number; active_assignments_count: number; lat: number | null; lng: number | null }[];
    active_orders: { id: string; status: string; delivery_lat: number; delivery_lng: number }[];
  } | null>(null);

  useEffect(() => {
    const load = () => api.get("/api/admin/live-map").then((r) => setMapData(r.data));
    load();
    const id = setInterval(load, 4000);
    return () => clearInterval(id);
  }, []);

  const markers: MapMarker[] = [];
  mapData?.restaurants.forEach((r) =>
    markers.push({ id: `rest-${r.id}`, lat: r.lat, lng: r.lng, label: `Restaurant: ${r.name}`, color: "#FF6B35" })
  );
  mapData?.active_orders.forEach((o) =>
    markers.push({
      id: `ord-${o.id}`,
      lat: o.delivery_lat,
      lng: o.delivery_lng,
      label: `Order #${o.id.slice(0, 6)} (${o.status})`,
      color: "#3B82F6",
    })
  );
  mapData?.riders.forEach((r) => {
    if (r.lat != null && r.lng != null) {
      const color = r.state === "available" ? "#10B981" : r.state === "busy" ? "#E23744" : "#94A3B8";
      markers.push({
        id: `rid-${r.id}`,
        lat: r.lat,
        lng: r.lng,
        label: `${r.name} (${r.state}, ${r.active_assignments_count}/${r.capacity})`,
        color,
      });
    }
  });

  return (
    <DashboardLayout title="Live Operations Map" navItems={ADMIN_NAV}>
      <div className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-4 space-y-3">
        <div className="flex flex-wrap gap-4 text-xs font-medium">
          <span className="flex items-center gap-1.5"><span className="w-3 h-3 rounded-full bg-emerald-500" /> Available Rider</span>
          <span className="flex items-center gap-1.5"><span className="w-3 h-3 rounded-full bg-tomato-500" /> Busy Rider</span>
          <span className="flex items-center gap-1.5"><span className="w-3 h-3 rounded-full bg-slate-400" /> Offline Rider</span>
          <span className="flex items-center gap-1.5"><span className="w-3 h-3 rounded-full bg-warm-500" /> Restaurant</span>
          <span className="flex items-center gap-1.5"><span className="w-3 h-3 rounded-full bg-blue-500" /> Active Order Drop</span>
        </div>
        <LeafletMap center={[28.6139, 77.209]} zoom={12} markers={markers} className="h-[520px] w-full" />
      </div>
    </DashboardLayout>
  );
};

export const AdminDispatch: React.FC = () => {
  const [disp, setDisp] = useState<any>(null);

  useEffect(() => {
    const load = () => api.get("/api/admin/dispatch").then((r) => setDisp(r.data));
    load();
    const id = setInterval(load, 4000);
    return () => clearInterval(id);
  }, []);

  return (
    <DashboardLayout title="Dispatch Monitoring" navItems={ADMIN_NAV}>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        <div className="bg-white dark:bg-charcoal-900 p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
          <p className="text-xs text-slate-500 uppercase">Waiting Dispatch</p>
          <p className="text-2xl font-bold mt-1">{disp?.orders_waiting_dispatch ?? 0}</p>
        </div>
        <div className="bg-white dark:bg-charcoal-900 p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
          <p className="text-xs text-slate-500 uppercase">Active / Accepted / Expired Offers</p>
          <p className="text-2xl font-bold mt-1">
            {disp?.active_offers ?? 0} / {disp?.accepted_offers ?? 0} / {disp?.expired_offers ?? 0}
          </p>
        </div>
        <div className="bg-white dark:bg-charcoal-900 p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
          <p className="text-xs text-slate-500 uppercase">Dispatch Attempts</p>
          <p className="text-2xl font-bold mt-1">{disp?.dispatch_attempts ?? 0}</p>
        </div>
        <div className="bg-white dark:bg-charcoal-900 p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
          <p className="text-xs text-slate-500 uppercase">Avg Dispatch Latency</p>
          <p className="text-2xl font-bold mt-1">{disp?.avg_dispatch_latency_seconds ?? 0}s</p>
        </div>
        {disp?.surge && (
          <div className="bg-white dark:bg-charcoal-900 p-4 rounded-2xl border border-orange-200 dark:border-orange-900/50 col-span-2 lg:col-span-4 flex flex-wrap gap-6 text-xs">
            <span><strong>Surge Dispatch:</strong> {disp.surge.surge_enabled ? "Enabled" : "Disabled"}</span>
            <span><strong>Active Surge Regions:</strong> {disp.surge.active_surge_regions}</span>
            <span><strong>Radius Expansions:</strong> {disp.surge.radius_expansions_count}</span>
            <span><strong>Max Demand Ratio:</strong> {disp.surge.max_demand_ratio}x</span>
          </div>
        )}
      </div>

      <div className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5 overflow-x-auto">
        <h2 className="font-bold mb-3">Recent Dispatch Jobs</h2>
        <table className="w-full text-sm text-left">
          <thead className="text-xs uppercase text-slate-500 border-b border-slate-100 dark:border-slate-800">
            <tr>
              <th className="py-2">Order</th>
              <th className="py-2">Job Status</th>
              <th className="py-2">Attempts</th>
              <th className="py-2">Assigned Rider</th>
              <th className="py-2">Last Error</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {(disp?.jobs || []).map((j: any) => (
              <tr key={j.id}>
                <td className="py-2.5 font-mono text-xs">{j.order_id.slice(0, 8)}</td>
                <td className="py-2.5">{j.status}</td>
                <td className="py-2.5">{j.attempts}</td>
                <td className="py-2.5 font-mono text-xs">{j.assigned_rider_id?.slice(0, 8) || "—"}</td>
                <td className="py-2.5 text-xs text-red-500">{j.last_error || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </DashboardLayout>
  );
};

export const AdminOrders: React.FC = () => {
  const [orders, setOrders] = useState<Order[]>([]);
  useEffect(() => {
    api.get<Order[]>("/api/orders").then((r) => setOrders(r.data));
  }, []);

  return (
    <DashboardLayout title="All Platform Orders" navItems={ADMIN_NAV}>
      <div className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 overflow-x-auto">
        <table className="w-full text-sm text-left">
          <thead className="bg-slate-50 dark:bg-charcoal-800 text-xs uppercase text-slate-500">
            <tr>
              <th className="p-4">Order</th>
              <th className="p-4">Status</th>
              <th className="p-4">Payment</th>
              <th className="p-4">Total</th>
              <th className="p-4">Rider</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {orders.map((o) => (
              <tr key={o.id}>
                <td className="p-4 font-mono text-xs">{o.id.slice(0, 8)}</td>
                <td className="p-4"><StatusBadge status={o.status} /></td>
                <td className="p-4">{o.payment_status}</td>
                <td className="p-4">₹{o.total}</td>
                <td className="p-4 font-mono text-xs">{o.assigned_rider_id?.slice(0, 8) || "Unassigned"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </DashboardLayout>
  );
};

export const AdminRiders: React.FC = () => {
  const [riders, setRiders] = useState<any[]>([]);
  useEffect(() => {
    api.get("/api/riders").then((r) => setRiders(r.data));
  }, []);

  return (
    <DashboardLayout title="Fleet Riders" navItems={ADMIN_NAV}>
      <div className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 overflow-x-auto">
        <table className="w-full text-sm text-left">
          <thead className="bg-slate-50 dark:bg-charcoal-800 text-xs uppercase text-slate-500">
            <tr>
              <th className="p-4">Rider ID</th>
              <th className="p-4">Online</th>
              <th className="p-4">Capacity</th>
              <th className="p-4">Coordinates</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {riders.map((r) => (
              <tr key={r.id}>
                <td className="p-4 font-mono text-xs">{r.id.slice(0, 8)}</td>
                <td className="p-4">
                  <span className={`px-2 py-0.5 rounded-full text-xs font-semibold ${r.is_online ? "bg-emerald-100 text-emerald-700" : "bg-slate-200 text-slate-600"}`}>
                    {r.is_online ? "Online" : "Offline"}
                  </span>
                </td>
                <td className="p-4">{r.active_assignments_count} / {r.capacity}</td>
                <td className="p-4 text-xs">{r.last_lat ? `${r.last_lat.toFixed(4)}, ${r.last_lng.toFixed(4)}` : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </DashboardLayout>
  );
};

const COLORS = ["#E23744", "#FF6B35", "#10B981", "#3B82F6", "#F59E0B", "#64748B"];

export const AdminAnalytics: React.FC = () => {
  const [analytics, setAnalytics] = useState<any>(null);
  useEffect(() => {
    api.get("/api/admin/analytics").then((r) => setAnalytics(r.data));
  }, []);

  return (
    <DashboardLayout title="Platform Analytics" navItems={ADMIN_NAV}>
      <div className="grid sm:grid-cols-3 gap-4 mb-6">
        <div className="bg-white dark:bg-charcoal-900 p-5 rounded-2xl border border-slate-200 dark:border-slate-800">
          <p className="text-xs text-slate-500 uppercase">Rider Utilization</p>
          <p className="text-3xl font-bold mt-1">{analytics?.rider_utilization_pct ?? 0}%</p>
        </div>
        <div className="bg-white dark:bg-charcoal-900 p-5 rounded-2xl border border-slate-200 dark:border-slate-800">
          <p className="text-xs text-slate-500 uppercase">Avg Dispatch Time</p>
          <p className="text-3xl font-bold mt-1">{analytics?.avg_dispatch_time_seconds ?? 0}s</p>
        </div>
        <div className="bg-white dark:bg-charcoal-900 p-5 rounded-2xl border border-slate-200 dark:border-slate-800">
          <p className="text-xs text-slate-500 uppercase">Payment Success Rate</p>
          <p className="text-3xl font-bold mt-1 text-emerald-500">{analytics?.payment_success_rate ?? 100}%</p>
        </div>
      </div>

      <div className="grid lg:grid-cols-2 gap-6">
        <div className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5">
          <h2 className="font-bold mb-4">Orders Over Time</h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={analytics?.orders_over_time || []}>
                <XAxis dataKey="time" />
                <YAxis allowDecimals={false} />
                <Tooltip />
                <Bar dataKey="orders" fill="#E23744" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
        <div className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5">
          <h2 className="font-bold mb-4">Order Status Distribution</h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={analytics?.status_distribution || []}
                  dataKey="count"
                  nameKey="status"
                  cx="50%"
                  cy="50%"
                  outerRadius={85}
                  label
                >
                  {(analytics?.status_distribution || []).map((_: any, i: number) => (
                    <Cell key={i} fill={COLORS[i % COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </div>
        <div className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5 lg:col-span-2">
          <h2 className="font-bold mb-4">Delay Reason Distribution</h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={analytics?.delay_reasons || []}>
                <XAxis dataKey="reason" />
                <YAxis allowDecimals={false} />
                <Tooltip />
                <Bar dataKey="count" fill="#FF6B35" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </DashboardLayout>
  );
};

export const AdminSimulator: React.FC = () => {
  const { showToast } = useToast();
  const [riders, setRiders] = useState(20);
  const [restaurants, setRestaurants] = useState(5);
  const [customers, setCustomers] = useState(40);
  const [orders, setOrders] = useState(50);
  const [status, setStatus] = useState<any>(null);

  const loadStatus = () => {
    api.get("/api/admin/simulation/status").then((r) => setStatus(r.data)).catch(() => {});
  };

  useEffect(() => {
    loadStatus();
    const id = setInterval(loadStatus, 2500);
    return () => clearInterval(id);
  }, []);

  const start = async () => {
    try {
      await api.post("/api/admin/simulation/start", { riders, restaurants, customers, orders });
      showToast("Simulation started", "success");
      loadStatus();
    } catch (err) {
      showToast(extractErrorMessage(err), "error");
    }
  };

  const stop = async () => {
    await api.post("/api/admin/simulation/stop");
    showToast("Simulation stop requested", "info");
    loadStatus();
  };

  return (
    <DashboardLayout title="Dispatch & Fleet Simulator" navItems={ADMIN_NAV}>
      <div className="grid lg:grid-cols-2 gap-6">
        <div className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-6 space-y-4">
          <h2 className="font-bold text-lg flex items-center gap-2">
            <Activity className="w-5 h-5 text-tomato-500" />
            Simulation Parameters
          </h2>
          <div className="grid grid-cols-2 gap-4 text-sm">
            <label className="space-y-1">
              <span className="text-xs text-slate-500">Riders</span>
              <input type="number" value={riders} onChange={(e) => setRiders(Number(e.target.value))} className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-charcoal-800 px-3 py-2" />
            </label>
            <label className="space-y-1">
              <span className="text-xs text-slate-500">Restaurants</span>
              <input type="number" value={restaurants} onChange={(e) => setRestaurants(Number(e.target.value))} className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-charcoal-800 px-3 py-2" />
            </label>
            <label className="space-y-1">
              <span className="text-xs text-slate-500">Customers</span>
              <input type="number" value={customers} onChange={(e) => setCustomers(Number(e.target.value))} className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-charcoal-800 px-3 py-2" />
            </label>
            <label className="space-y-1">
              <span className="text-xs text-slate-500">Orders</span>
              <input type="number" value={orders} onChange={(e) => setOrders(Number(e.target.value))} className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-charcoal-800 px-3 py-2" />
            </label>
          </div>
          <div className="flex gap-3 pt-2">
            <button onClick={start} disabled={status?.running} className="flex-1 py-2.5 rounded-xl bg-tomato-500 text-white font-semibold text-sm disabled:opacity-50">
              Start Simulation
            </button>
            <button onClick={stop} disabled={!status?.running} className="px-5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 font-semibold text-sm disabled:opacity-50">
              Stop
            </button>
          </div>
        </div>

        <div className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-6">
          <h2 className="font-bold text-lg mb-4">Live Simulation Results</h2>
          <div className="grid grid-cols-2 gap-3 text-sm">
            <div className="p-3 rounded-xl bg-slate-50 dark:bg-charcoal-800">
              <p className="text-xs text-slate-500">State</p>
              <p className="font-bold">{status?.running ? "RUNNING" : "IDLE"}</p>
            </div>
            <div className="p-3 rounded-xl bg-slate-50 dark:bg-charcoal-800">
              <p className="text-xs text-slate-500">Orders Assigned</p>
              <p className="font-bold text-emerald-500">{status?.orders_assigned ?? 0}</p>
            </div>
            <div className="p-3 rounded-xl bg-slate-50 dark:bg-charcoal-800">
              <p className="text-xs text-slate-500">Orders Pending</p>
              <p className="font-bold text-amber-500">{status?.orders_pending ?? 0}</p>
            </div>
            <div className="p-3 rounded-xl bg-slate-50 dark:bg-charcoal-800">
              <p className="text-xs text-slate-500">Orders Delivered</p>
              <p className="font-bold">{status?.orders_delivered ?? 0}</p>
            </div>
            <div className="p-3 rounded-xl bg-slate-50 dark:bg-charcoal-800">
              <p className="text-xs text-slate-500">Duplicate Assignments</p>
              <p className="font-bold text-emerald-600">{status?.duplicate_assignments ?? 0}</p>
            </div>
            <div className="p-3 rounded-xl bg-slate-50 dark:bg-charcoal-800">
              <p className="text-xs text-slate-500">Capacity Violations</p>
              <p className="font-bold text-emerald-600">{status?.capacity_violations ?? 0}</p>
            </div>
            <div className="p-3 rounded-xl bg-slate-50 dark:bg-charcoal-800 col-span-2">
              <p className="text-xs text-slate-500">Avg Dispatch Latency</p>
              <p className="font-bold">{status?.avg_dispatch_latency_ms ?? 0} ms</p>
            </div>
          </div>
        </div>
      </div>
    </DashboardLayout>
  );
};
