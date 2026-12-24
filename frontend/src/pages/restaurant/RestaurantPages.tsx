import React, { useEffect, useState } from "react";
import { BarChart3, ClipboardList, LayoutDashboard, Utensils } from "lucide-react";
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer } from "recharts";
import { DashboardLayout, NavItem } from "../../layouts/DashboardLayout";
import { api, extractErrorMessage } from "../../services/api";
import { Order, Restaurant } from "../../types";
import { StatusBadge } from "../../components/StatusBadge";
import { useAuth } from "../../context/AuthContext";
import { useToast } from "../../context/ToastContext";

const RESTAURANT_NAV: NavItem[] = [
  { label: "Dashboard", to: "/restaurant/dashboard", icon: LayoutDashboard },
  { label: "Orders", to: "/restaurant/orders", icon: ClipboardList },
  { label: "Menu", to: "/restaurant/menu", icon: Utensils },
  { label: "Analytics", to: "/restaurant/analytics", icon: BarChart3 },
];

export const RestaurantDashboard: React.FC = () => {
  const [orders, setOrders] = useState<Order[]>([]);
  const [stats, setStats] = useState<{ total_orders: number; revenue: number; delivered_orders: number; pending_orders: number } | null>(null);
  const { showToast } = useToast();

  const load = () => {
    api.get<Order[]>("/api/orders").then((r) => setOrders(r.data));
    api.get("/api/restaurants/me/analytics").then((r) => setStats(r.data));
  };

  useEffect(() => {
    load();
    const id = setInterval(load, 5000);
    return () => clearInterval(id);
  }, []);

  const updateStatus = async (orderId: string, status: string) => {
    try {
      await api.post(`/api/orders/${orderId}/status`, { status });
      showToast(`Order marked ${status}`, "success");
      load();
    } catch (err) {
      showToast(extractErrorMessage(err), "error");
    }
  };

  const incoming = orders.filter((o) => ["PLACED", "ACCEPTED", "READY"].includes(o.status));

  return (
    <DashboardLayout title="Restaurant Dashboard" navItems={RESTAURANT_NAV}>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        <div className="bg-white dark:bg-charcoal-900 p-5 rounded-2xl border border-slate-200 dark:border-slate-800">
          <p className="text-xs text-slate-500 font-semibold uppercase">Total Orders</p>
          <p className="text-3xl font-bold mt-1">{stats?.total_orders ?? 0}</p>
        </div>
        <div className="bg-white dark:bg-charcoal-900 p-5 rounded-2xl border border-slate-200 dark:border-slate-800">
          <p className="text-xs text-slate-500 font-semibold uppercase">Pending Queue</p>
          <p className="text-3xl font-bold mt-1 text-tomato-500">{stats?.pending_orders ?? 0}</p>
        </div>
        <div className="bg-white dark:bg-charcoal-900 p-5 rounded-2xl border border-slate-200 dark:border-slate-800">
          <p className="text-xs text-slate-500 font-semibold uppercase">Delivered</p>
          <p className="text-3xl font-bold mt-1 text-emerald-500">{stats?.delivered_orders ?? 0}</p>
        </div>
        <div className="bg-white dark:bg-charcoal-900 p-5 rounded-2xl border border-slate-200 dark:border-slate-800">
          <p className="text-xs text-slate-500 font-semibold uppercase">Revenue</p>
          <p className="text-3xl font-bold mt-1">₹{stats?.revenue ?? 0}</p>
        </div>
      </div>

      <div className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5">
        <h2 className="font-bold mb-4">Incoming & Active Kitchen Orders</h2>
        {incoming.length === 0 ? (
          <p className="text-sm text-slate-500 py-6 text-center">No incoming orders.</p>
        ) : (
          <div className="space-y-3">
            {incoming.map((o) => (
              <div
                key={o.id}
                className="p-4 rounded-xl border border-slate-100 dark:border-slate-800 flex flex-wrap items-center justify-between gap-4"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-bold">#{o.id.slice(0, 8)}</span>
                    <StatusBadge status={o.status} />
                    <span className="text-xs px-2 py-0.5 rounded bg-slate-100 dark:bg-charcoal-800">
                      Pay: {o.payment_status}
                    </span>
                  </div>
                  <p className="text-xs text-slate-500 mt-1">
                    {o.items.map((i) => `${i.quantity}x ${i.name_snapshot}`).join(", ")} • ₹{o.total}
                  </p>
                  {o.assigned_rider_id && (
                    <p className="text-xs text-emerald-600 mt-0.5">
                      Rider Assigned: {o.assigned_rider_id.slice(0, 8)}
                    </p>
                  )}
                </div>
                <div className="flex gap-2">
                  {o.status === "PLACED" && (
                    <button
                      disabled={o.payment_status !== "SUCCEEDED"}
                      onClick={() => updateStatus(o.id, "ACCEPTED")}
                      className="px-3.5 py-2 rounded-xl bg-blue-600 text-white text-xs font-semibold disabled:opacity-40"
                    >
                      Accept Paid Order
                    </button>
                  )}
                  {o.status === "ACCEPTED" && (
                    <button
                      onClick={() => updateStatus(o.id, "READY")}
                      className="px-3.5 py-2 rounded-xl bg-tomato-500 text-white text-xs font-semibold"
                    >
                      Mark READY (Dispatch)
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </DashboardLayout>
  );
};

export const RestaurantOrders: React.FC = () => {
  const [orders, setOrders] = useState<Order[]>([]);
  useEffect(() => {
    api.get<Order[]>("/api/orders").then((r) => setOrders(r.data));
  }, []);

  return (
    <DashboardLayout title="Restaurant Order History" navItems={RESTAURANT_NAV}>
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
                <td className="p-4 font-semibold">#{o.id.slice(0, 8)}</td>
                <td className="p-4"><StatusBadge status={o.status} /></td>
                <td className="p-4">{o.payment_status}</td>
                <td className="p-4">₹{o.total}</td>
                <td className="p-4">{o.assigned_rider_id ? o.assigned_rider_id.slice(0, 8) : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </DashboardLayout>
  );
};

export const RestaurantMenu: React.FC = () => {
  const { user } = useAuth();
  const { showToast } = useToast();
  const [restaurant, setRestaurant] = useState<Restaurant | null>(null);
  const [name, setName] = useState("");
  const [price, setPrice] = useState("250");

  const load = () => {
    if (user?.restaurant_id) {
      api.get<Restaurant>(`/api/restaurants/${user.restaurant_id}`).then((r) => setRestaurant(r.data));
    }
  };
  useEffect(load, [user?.restaurant_id]);

  const addItem = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.post("/api/restaurants/menu", {
        name,
        price_cents: Math.round(Number(price) * 100),
      });
      setName("");
      showToast("Menu item added", "success");
      load();
    } catch (err) {
      showToast(extractErrorMessage(err), "error");
    }
  };

  const toggleItem = async (itemId: string, current: boolean) => {
    await api.patch(`/api/restaurants/menu/${itemId}`, { is_available: !current });
    load();
  };

  return (
    <DashboardLayout title="Menu Management" navItems={RESTAURANT_NAV}>
      <div className="grid lg:grid-cols-3 gap-6">
        <form
          onSubmit={addItem}
          className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5 space-y-3 h-fit"
        >
          <h2 className="font-bold">Add Dish</h2>
          <input
            required
            placeholder="Dish Name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-charcoal-800 px-3 py-2 text-sm"
          />
          <input
            required
            type="number"
            min="1"
            placeholder="Price (₹)"
            value={price}
            onChange={(e) => setPrice(e.target.value)}
            className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-charcoal-800 px-3 py-2 text-sm"
          />
          <button className="w-full py-2.5 rounded-xl bg-tomato-500 text-white font-semibold text-sm">
            Add Menu Item
          </button>
        </form>

        <div className="lg:col-span-2 bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5 space-y-3">
          <h2 className="font-bold">Current Menu</h2>
          {(restaurant?.menu_items || []).map((item) => (
            <div key={item.id} className="flex items-center justify-between p-3 rounded-xl border border-slate-100 dark:border-slate-800">
              <div>
                <p className="font-semibold text-sm">{item.name}</p>
                <p className="text-xs text-slate-500">₹{(item.price_cents / 100).toFixed(0)}</p>
              </div>
              <button
                onClick={() => toggleItem(item.id, item.is_available)}
                className={`px-3 py-1.5 rounded-lg text-xs font-semibold ${
                  item.is_available ? "bg-emerald-100 text-emerald-700" : "bg-slate-200 text-slate-600"
                }`}
              >
                {item.is_available ? "Available" : "Unavailable"}
              </button>
            </div>
          ))}
        </div>
      </div>
    </DashboardLayout>
  );
};

export const RestaurantAnalytics: React.FC = () => {
  const [orders, setOrders] = useState<Order[]>([]);
  useEffect(() => {
    api.get<Order[]>("/api/orders").then((r) => setOrders(r.data));
  }, []);

  const counts = Object.entries(
    orders.reduce<Record<string, number>>((acc, o) => {
      acc[o.status] = (acc[o.status] || 0) + 1;
      return acc;
    }, {})
  ).map(([status, count]) => ({ status, count }));

  return (
    <DashboardLayout title="Restaurant Analytics" navItems={RESTAURANT_NAV}>
      <div className="bg-white dark:bg-charcoal-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-6">
        <h2 className="font-bold mb-4">Orders by Status</h2>
        <div className="h-72">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={counts}>
              <XAxis dataKey="status" />
              <YAxis allowDecimals={false} />
              <Tooltip />
              <Bar dataKey="count" fill="#E23744" radius={[8, 8, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
    </DashboardLayout>
  );
};
